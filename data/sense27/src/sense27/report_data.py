"""Compose a buyer's report from the selected conversation turn and its tool results."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlsplit

from . import agent_views
from .judgment_reason import reason_lines

_SECRET_FIELD = re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|service[_-]?key|secret|authorization|인증키)")
_SECRET_VALUE = re.compile(
    r"(?i)(?:\bsk-(?:ant-|proj-)?[a-z0-9_-]{12,}|\b[0-9a-f]{64}\b|"
    r"\b(?:[a-z_]*(?:api[_-]?key|access[_-]?token|service[_-]?key|secret)|인증키)\s*[:=]\s*['\"]?[^\s\x22\x27&,]+)"
)
_URL = re.compile(r"https?://[^\s<>\]]+")
_CARD_ID = re.compile(r"\bE-[A-Z]+-\d+\b")
_KIND = {"FACT": "사실", "ESTIMATE": "추정", "ASSUMPTION": "가정"}
_DATES = {"production": "생산", "imports": "수입", "shipments": "출하"}


def _public_url(value):
    try:
        parts = urlsplit(value)
        if (parts.scheme.lower() in ("http", "https") and parts.hostname and not parts.username
                and not parts.password and not any(_SECRET_FIELD.search(k) for k, _ in parse_qsl(parts.query))
                and not _SECRET_VALUE.search(value)):
            return value
    except ValueError:
        pass
    return ""


def _plain(value):
    text = str(value or "")
    text = re.sub(r"\[([^\]]+)\]\(<?https?://[^\n]+?>?\)(?=\s|$)", r"\1", text)
    text = _URL.sub(lambda m: "원문" if _public_url(m[0]) else "[주소 생략]", text)
    return _SECRET_VALUE.sub("[인증 정보 생략]", text).replace("**", "").replace("`", "").strip()


def _paragraphs(answer):
    """Exclude markdown tables and citation-only lines from executive prose."""
    lines = []
    for line in str(answer or "").splitlines():
        line = line.strip()
        if not line or line.startswith(("|", "[E-", "http://", "https://")):
            continue
        if " — " in line and "http" in line and _CARD_ID.search(line):
            continue
        line = _plain(line.removeprefix("- ").removeprefix("# "))
        if line and line not in lines:
            lines.append(line)
    return lines


def _section(report, title, items, *, unique=True):
    texts = [_plain(item) for item in items if item]
    if texts:
        report["sections"].append({"title": title, "items": list(dict.fromkeys(texts)) if unique else texts})


def _table(report, title, columns, rows):
    if rows:
        report["tables"].append({"title": title, "columns": columns, "rows": rows})


def _answer_tables(report, answer):
    """Keep answer-specific time series and scenario tables, including their units."""
    lines = str(answer or "").splitlines()
    pos = 0
    while pos < len(lines):
        start = pos
        while pos < len(lines) and lines[pos].strip().startswith("|"):
            pos += 1
        if pos == start:
            pos += 1
            continue
        cells = [[_plain(c.replace("\\|", "|")) for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
                 for line in lines[start:pos]]
        if len(cells) < 3 or not all(re.fullmatch(r":?-+:?", c) for c in cells[1]):
            continue
        cols = cells[0]
        rows = [r for r in cells[2:] if len(r) == len(cols)]
        if not rows or any(t["rows"] == rows for t in report["tables"]):
            continue
        titles = {"축소 시작 발주월": "시나리오별 축소 시작 발주월", "현재 판별 상태": "가정별 판별 상태와 공표월"}
        title = titles.get(cols[1]) if len(cols) > 1 else None
        title = title or next((_plain(line) for line in reversed(lines[:start]) if line.strip()), "")
        if not title or len(title) > 80 or title.startswith("|"):
            title = "질문에서 조회한 상세 표"
        # Wide monthly output repeats the date column, preserving every unit and value.
        for part in range(1, len(cols), 3):
            indices = [0, *range(part, min(len(cols), part + 3))]
            _table(report, title, [cols[i] for i in indices], [[r[i] for i in indices] for r in rows])


def _value(param, value, op="set"):
    if value is None:
        return "미확인"
    if op == "mult":
        return f"{value:g}배" if isinstance(value, (float, int)) else str(value)
    if param == "lead_months":
        return f"{value}개월"
    if param == "kg_per_unit":
        return f"{value:g} kg/대"
    return agent_views._assumption_value(param, value)


def _provenance(report, calls, answer):
    used = set(_CARD_ID.findall(answer))
    cards, sources = {}, {}
    for call in calls:
        result = call["result"]
        selected = call.get("cited_ids")
        for card in result.get("cards", ()):
            cid = card.get("id")
            if not cid or card.get("error"):
                continue
            if selected is not None and cid not in selected:
                continue
            if selected is None and call["tool"] == "search_evidence" and used and cid not in used:
                continue
            cards[cid] = card
        for entry in result.get("series_sources", ()):
            url = _public_url(entry.get("url") or "")
            title = _plain(entry.get("dataset"))
            through = entry.get("through")
            source = {"id": "", "title": title, "publisher": _plain(entry.get("publisher")), "url": url,
                      "period": f"{through} 실적까지" if through else ""}
            sources[(url, title, source["period"])] = source
        # Some data queries expose their evidence card as a citation without a separate card call.
        for citation in result.get("citations", []):
            cid = _CARD_ID.search(citation)
            match = _URL.search(citation)
            if cid and match and (not used or cid[0] in used) and call["tool"] == "lookup_series":
                url = _public_url(match[0])
                if url:
                    source = {"id": cid[0], "title": _plain(result.get("label")) or cid[0],
                              "publisher": "", "url": url, "period": ""}
                    sources[(url, source["title"], "")] = source
    evidence_items = []
    for cid, card in cards.items():
        url = _public_url(card.get("url") or "")
        title = _plain(card.get("source_title")) or cid
        period = _plain(card.get("period"))
        source = {"id": cid, "title": title, "publisher": _plain(card.get("publisher")),
                  "url": url, "period": period}
        sources[(url, title, period, cid)] = source
        kind = _KIND.get(card.get("kind"), "자료")
        if card.get("verification") == "snippet_only":
            kind += " · 원문 재확인 필요"
        elif card.get("verification") == "verified_2pass":
            kind += " · 독립 재검증"
        if card.get("stance") == "counter":
            kind += " · 반대 근거"
        if card.get("claim_ko"):
            evidence_items.append(f"{cid} · {kind} · {card['claim_ko']}")
    # Preserve distinct evidence IDs even when multiple claims cite one publication.
    report["sources"] = [s for s in sources.values() if not s["id"] or s["id"] not in cards]
    report["sources"] += [s for k, s in sources.items() if len(k) == 4]
    return evidence_items


def _judgment_conditions(call):
    r, args = call["result"], call.get("args", {})
    lead = r.get("lead_months")
    applied = []
    if lead is not None:
        applied.append(f"사용자 입력 발주시차 {lead}개월")
    rows = r.get("scenarios", [])
    for band, high, low in dict.fromkeys((s.get("band_pct"), s.get("advance_threshold"), s.get("reduce_threshold")) for s in rows):
        if None not in (band, high, low):
            changed = any(c.get("param") == "band_pct" for c in args.get("changes") or [])
            scope = "사용자 지정" if changed else "시나리오 기준"
            applied.append(f"{scope} 판정 폭 {band:.10g}% · 앞당김 기준 {high:.10g} 이상 · 축소 기준 {low:.10g} 이하")
    labels = {s["param"]: s["label"] for s in r.get("axes", [])}
    for change in args.get("changes") or []:
        param = change["param"]
        if param != "band_pct":
            applied.append(f"사용자 가정 · {labels.get(param, param)} · "
                           f"{_value(param, change['value'], change.get('op', 'set'))}")
    return applied


def _judgment(report, call):
    r = call["result"]
    action = r["decision"].get("now")
    rows = r.get("scenarios", [])
    if action and not r.get("needs"):
        _section(report, "판단 이유", reason_lines(r), unique=False)
    applied = _judgment_conditions(call)
    windows = {}
    for row in rows:
        if "window_start" in row and "window_end" in row:
            window = row["window_start"], row["window_end"]
            windows.setdefault(window, []).append(row["label"])
    missing_windows = []
    for (start, end), labels in windows.items():
        scope = "" if len(labels) == len(rows) else "·".join(labels) + " · "
        if start and end:
            applied.append(f"{scope}대상 생산 기간 {start}~{end} · 세 달 평균 생산지수")
        else:
            missing_windows.append(f"{scope}판정에 필요한 석 달의 생산 구간을 확인할 수 없습니다.")
    _section(report, "적용한 발주 조건", applied)
    if missing_windows:
        _section(report, "생산 구간 확인", missing_windows + (reason_lines(r)[1:] if r.get("needs") else []))
    if any(row.get("window_index") is not None for row in rows):
        _section(report, "지수 표기", ["표의 " + agent_views.INDEX_DISPLAY_NOTE])
    _table(report, "시나리오별 발주 판단", ["시나리오", "평균지수", "준비 판단", "축소 시작 발주월"],
           [[s["label"], f"{s['window_index']:.1f}" if s.get("window_index") is not None else "계산 불가",
             s.get("action_now") or "판정 보류", s.get("reduce_order_from") or
             ("계산 기간에 없음" if s.get("reduce_checked_until") else "계산 불가")] for s in r.get("scenarios", [])])
    axes = r.get("axes", [])
    unavailable = [a for a in axes if a.get("status") == "구분 불가"]
    if unavailable:
        _section(report, "추가 실적으로 확인할 가정",
                 [f"{a['label']} · 첫 비교 가능 공표월 {a['distinguishable_from']}" if a.get("distinguishable_from")
                  else f"{a['label']} · 비교 가능한 공표월 미확인" for a in unavailable])
    if not action or r.get("needs"):
        return
    report["decision"] = _plain(action)
    actions = {
        "앞당김": "구매 담당은 공급사와 납기 단축 가능일 및 가용 생산 슬롯을 확인합니다.",
        "유지": "구매 담당은 기존 발주 일정을 기준으로 미입고 잔량과 계획 재고를 대조합니다.",
        "축소": "구매 담당은 감량 가능 물량과 계약상 변경 기한을 확인합니다.",
        "갈림": "판정이 갈린 조건과 실제 조달 시차를 확인합니다.",
    }
    report["actions"] = [actions.get(action, "구매 담당은 시나리오별 결과를 확인합니다."),
                         "수량 확정 전 대상 기종의 부품명세, 주문 잔량과 실제 조달 시차를 내부 자료로 확인합니다."]


def _projections(report, calls):
    projections, assumptions, changes = [], {}, []
    for call in calls:
        args, result = call.get("args", {}), call["result"]
        if call["tool"] == "compare_scenarios":
            for s in result.get("scenarios", []):
                projections.append([s["label"], f"{sum(s['production']):,.0f}", f"{s['year_total_index']:.2f}"])
            if args.get("lead_months") is not None:
                changes.append(f"사용자 입력 발주시차 {args['lead_months']}개월")
            continue
        detail = result.get("after", result)
        scenario = detail.get("scenario", {}).get("label")
        if not scenario:
            continue
        annual = detail["year_total"]
        projections.append([scenario, f"{annual['production']:,.0f}", f"{annual['index']:.2f}"])
        selected = {c["param"] for c in args.get("changes") or []}
        for a in detail.get("assumptions", []):
            param = a["param"]
            typ = "사용자 가정" if param in selected else ("검증됨" if a.get("verified") else "시나리오 가정 · 미검증")
            key = (a["label"], _value(param, a["value"]), typ)
            assumptions.setdefault(key, []).append(scenario)
        for field, label in (("lead_months", "발주시차"), ("kg_per_unit", "대당 ABS 사용량")):
            if args.get(field) is not None:
                changes.append(f"사용자 입력 {label} {_value(field, args[field])}")
        if call["tool"] == "what_if":
            for ch in result["changed"]:
                key = ch["param"]
                label = next((a["label"] for a in detail["assumptions"] if a["param"] == key), key)
                changes.append(f"{scenario} · {label} · {_value(key, ch['before'])} → {_value(key, ch['after'])}")
    projections = [list(r) for r in dict.fromkeys(tuple(r) for r in projections)]
    _table(report, "조건별 일본 내 생산 전망", ["시나리오", "연간 생산(대)", "평년 대비 지수"], projections)
    _section(report, "적용한 입력과 변경 조건", changes)
    names = {s[0] for s in projections}
    _table(report, "생산 전망에 적용한 가정", ["항목", "적용값", "구분", "적용 경로"],
           [[label, value, typ, "전체 경로" if len(names) > 1 and set(selected) == names else ", ".join(dict.fromkeys(selected))]
            for (label, value, typ), selected in assumptions.items()])


def build_report(question, reply, model=None):
    """Return renderer-ready strings, tables and sources for one completed turn."""
    raw_answer = str(reply.get("answer") or "")
    paragraphs = _paragraphs(raw_answer)
    summary = paragraphs[0] if paragraphs else "선택한 질문에 표시할 분석 결과가 없습니다."
    provider = reply.get("provider")
    provenance = "Claude API" if provider == "anthropic" else ("오프라인" if provider == "offline" else "응답 방식 미확인")
    model = reply.get("model") or model
    if provider == "anthropic" and model:
        provenance += f" · {_plain(model)}"
    report = {"title": "구매 검토 보고서", "question": _plain(question), "as_of": "", "provider": provenance,
              "summary": summary, "decision": "", "actions": [], "sections": [], "tables": [], "sources": []}
    calls = [c for c in reply.get("trace") or [] if isinstance(c, dict) and isinstance(c.get("result"), dict)
             and not c.get("trace_only") and not c["result"].get("error") and not c["result"].get("not_implemented")]
    dates = []
    for call in calls:
        result = call["result"].get("after", call["result"])
        value = result.get("as_of")
        if isinstance(value, dict):
            dates.extend(f"{label} {value[key]}" for key, label in _DATES.items() if value.get(key))
        elif isinstance(value, str):
            dates.append(f"생산 {value}")
        elif call["tool"] == "compare_scenarios" and result.get("months"):
            dates.append(f"전망 대상 {result['months'][0]}~{result['months'][-1]}")
        elif call["tool"] == "lookup_series" and result.get("rows"):
            series_rows = result["rows"]
            dates.append(f"{result['label']} {series_rows[0]['month']}~{series_rows[-1]['month']}")
    report["as_of"] = " · ".join(dict.fromkeys(_plain(v) for v in dates))
    evidence_items = _provenance(report, calls, raw_answer)
    judge = next((c for c in calls if c["tool"] == "judge_now" and "decision" in c["result"]), None)
    runs = [c for c in calls if c["tool"] in ("compare_scenarios", "run_forecast", "what_if")]
    judgment_view = reply.get("judgment_view")
    if judge and "judgment_view" not in reply:
        # 이전 대화 기록은 당시 답변에 실제로 실린 판정표와 대조한다.
        r = judge["result"]
        changes = judge.get("args", {}).get("changes", [])
        if r.get("lead_months") is not None and agent_views.judge_overview(r, changes=changes) in raw_answer:
            judgment_view = "order"
        elif not runs:
            judgment_view = "reduction" if agent_views.reduction_schedule(r) in raw_answer else "detail"
    if judge and judgment_view == "order":
        if summary == "판단 이유":
            result = judge["result"]
            order = f"{result['order_month']} 발주 판정은"
            report["summary"] = next((p for p in paragraphs if order in p), result["decision"]["basis"])
        _judgment(report, judge)
    elif judge and judgment_view:
        # 시작월·판별 상태·축소 검사 범위는 화면에서 설명한 행과 문장을 그대로 보존한다.
        raw_answer = reply.get("preview") or raw_answer.partition("\n\n반대 근거\n\n")[0]
        detail_titles = {"rebound": "시나리오별 반동 시작과 점검 시점", "reduction": "축소 시작 발주월과 검사 범위",
                         "fit": "시나리오 판별 조건"}
        _section(report, detail_titles.get(judgment_view, "질문에 대한 세부 내용"), _paragraphs(raw_answer)[1:])
        if judgment_view == "reduction":
            _section(report, "축소 시점 검사에 적용한 조건", _judgment_conditions(judge))
    elif runs:
        _projections(report, runs)
        if any(c.get("args", {}).get("kg_per_unit") is not None for c in runs):
            _section(report, "소재량 환산 범위", ["톤수는 입력한 대당 ABS 사용량과 일본 내 생산량을 연결한 추정치입니다. "
                                              "고객 발주량과 회사별 공급 점유율은 내부 자료로 확인해야 합니다."])
    else:
        if any(c["tool"] == "observed_signals" for c in calls):
            _section(report, "관측한 시장 신호", paragraphs[1:4])
        elif any(c["tool"] == "judge_replay" for c in calls):
            replay = next(c for c in calls if c["tool"] == "judge_replay")
            steps = replay["result"].get("steps", [])
            _table(report, "과거 시점별 재생", ["실적 기준월", "발주월", "생산지수", "당시 조건의 판정"],
                   [[s['as_of'], s['order_month'], str(s['production_index']), s.get('decision') or '보류'] for s in steps])
            if steps:
                report["as_of"] = f"과거 실적 {steps[0]['as_of']}~{steps[-1]['as_of']}"
        # Preserve a dated or tabulated answer that does not have a dedicated report view.
        if not (report["tables"] or any(c["tool"] == "observed_signals" for c in calls)):
            claims = {c.get("claim_ko") for call in calls for c in call["result"].get("cards", [])}
            _section(report, "질문에 대한 세부 내용",
                     [p for p in paragraphs[1:] if not any(claim and claim in p for claim in claims)])
    if reply.get("note"):
        _section(report, "응답 방식 안내", [reply["note"]])
    _section(report, "확인한 근거와 적용 범위", evidence_items)
    _answer_tables(report, raw_answer)
    return report
