"""Presentation data for the market dashboard and a saved analysis turn."""
from __future__ import annotations

import json
import re
from itertools import groupby

from markupsafe import Markup, escape

from sense27 import agent_views, report_data, series, tools
from sense27.judgment_comparison import completed_judgment, production_window, judgment_comparison


def _ensemble():
    path = series.ROOT / "data" / "models" / "production_ensemble_2027.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    months = data["months"]
    maximum = max((m["production_units"] for m in months), default=0)
    weights = data["weights_pct"]
    return {
        "annual": f"{data['annual_units']:,}",
        "through": data["observation_through"],
        "weights": (f"트리 부스팅 {weights['tree']:.2f}% · 계절 평균 {weights['seasonal']:.2f}% · "
                    f"Attention-LSTM {weights['lstm']:.2f}%"),
        "ensemble_wape": f"{data['test_wape_pct']:.2f}",
        "seasonal_wape": f"{data['seasonal_test_wape_pct']:.2f}",
        "evaluation_months": data["evaluation_months"],
        "months": [{"label": f"{int(m['month'][-2:])}월", "value": f"{m['production_units']:,}",
                    "percent": round(100 * m["production_units"] / maximum) if maximum else 0}
                   for m in months],
    }


def snapshot_context():
    """Latest available METI observations and published forecast for Japan AC."""
    observed = tools.dispatch("observed_signals")
    paths = tools.dispatch("list_scenarios")
    errors = [r["error"] for r in (observed, paths) if r.get("error")]
    metrics = []
    if not observed.get("error"):
        for key, label in (("production", "일본 내 생산지수"), ("sales", "제조사 판매지수")):
            measure = observed[key]
            window = measure["months"]
            metrics.append({"label": label, "value": f"{measure['index']:.1f}", "unit": "",
                            "description": f"{window[0]} ~ {window[-1]} 합계 · 평년 같은 기간 = 100"})
        inventory = observed["inventory"]
        metrics.append({"label": "제조사 재고", "value": f"{inventory['cover_months']:.2f}", "unit": "개월분",
                        "description": f"{inventory['month']} 월말 재고 ÷ 당월 제조사 판매량"})
    return {"period": observed.get("as_of", {}).get("production", ""), "metrics": metrics,
            "ensemble": _ensemble(), "scenarios": paths.get("scenarios", []), "error": " · ".join(errors)}


_INLINE = re.compile(r"\[(?P<label>[^\]\n]+)\]\((?:<(?P<angled>[^<>\n]+)>|(?P<url>[^()\s]+))\)"
                     r"|\*\*(?P<bold>.+?)\*\*|`(?P<code>[^`\n]+)`")


def _inline(line):
    """Escape prose and allow only the inline elements the agent produces."""
    parts = []
    end = 0
    for match in _INLINE.finditer(line):
        parts.append(escape(line[end:match.start()]))
        if match["label"] is not None:
            url = report_data._public_url(match["angled"] or match["url"])
            parts.append(Markup('<a href="{}" rel="noopener noreferrer">{}</a>').format(url, match["label"])
                         if url else escape(match["label"]))
        elif match["bold"] is not None:
            parts.append(Markup("<strong>{}</strong>").format(match["bold"]))
        else:
            parts.append(Markup("<code>{}</code>").format(match["code"]))
        end = match.end()
    return Markup("").join([*parts, escape(line[end:])])


def _table(lines):
    rows = [[s.strip().replace("\\|", "|") for s in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            for line in lines]
    if len(rows) < 2 or len(rows[0]) != len(rows[1]) or not all(re.fullmatch(r":?-+:?", s) for s in rows[1]):
        return Markup("<p>{}</p>").format(Markup("<br>").join(_inline(s) for s in lines))
    heading = Markup("").join(Markup('<th scope="col">{}</th>').format(_inline(s)) for s in rows[0])
    body = []
    for row in rows[2:]:
        cells = Markup("").join(Markup("<td>{}</td>").format(_inline(s)) for s in row)
        body.append(Markup("<tr>{}</tr>").format(cells))
    return Markup('<div class="table-scroll" tabindex="0" aria-label="분석 결과 표">'
                  '<table><thead><tr>{}</tr></thead><tbody>{}</tbody></table></div>').format(
        heading, Markup("").join(body))


def _answer_html(text):
    """Render the agent's paragraphs, citations, lists and data tables without raw HTML."""
    blocks = []
    for blank, group in groupby(text.splitlines(), key=lambda line: not line.strip()):
        if blank:
            continue
        for is_table, entries in groupby(group, key=lambda line: line.strip().startswith("|")):
            lines = list(entries)
            if is_table:
                blocks.append(_table(lines))
                continue
            items = []
            paragraph = []
            for line in lines:
                if line.startswith(("- ", "* ")):
                    items.append([_inline(line[2:])])
                elif items:
                    items[-1].append(_inline(line.strip()))
                else:
                    paragraph.append(_inline(line.lstrip("#").strip()))
            if paragraph:
                blocks.append(Markup("<p>{}</p>").format(Markup("<br>").join(paragraph)))
            if items:
                bullets = [Markup("<li>{}</li>").format(Markup("<br>").join(lines)) for lines in items]
                blocks.append(Markup("<ul>{}</ul>").format(Markup("").join(bullets)))
    return Markup("\n").join(blocks)


def _counter_cards(trace):
    if not trace or trace[0]["tool"] != "search_evidence" or trace[0].get("args", {}).get("stance") != "counter":
        return []
    verification = {"brief": "대회 브리핑", "snippet_only": "검색 결과 발췌 · 원문 재확인 전",
                    "page_fetched": "원문 열람", "verified_2pass": "독립 재검증 완료"}
    kinds = {"FACT": "사실", "ESTIMATE": "추정", "ASSUMPTION": "가정"}
    cards = {}
    for call in trace:
        if call["tool"] not in {"search_evidence", "get_evidence"}:
            continue
        cited = call.get("cited_ids")
        for card in call["result"].get("cards", []):
            cid = card.get("id")
            if card.get("stance") != "counter" or card.get("error") or not cid or (cited is not None and cid not in cited):
                continue
            cards[cid] = {"id": cid, "claim": card.get("claim_ko", ""), "publisher": card.get("publisher", ""),
                          "period": card.get("period", ""), "date": card.get("published", ""),
                          "notes": card.get("notes", ""), "title": card.get("source_title", ""),
                          "url": report_data._public_url(card.get("url") or ""),
                          "verification": verification.get(card.get("verification"), card.get("verification", "")),
                          "kind": kinds.get(card.get("kind"), card.get("kind", ""))}
    return list(cards.values())


def _answer_parts(reply, trace, counters):
    answer = reply.get("answer", "")
    preview = reply.get("preview")
    if preview and answer.startswith(preview):
        return preview, answer[len(preview):].strip()
    if counters:
        evidence = trace[0]["result"]
        full = agent_views.cards(evidence)
        if answer == full or answer.startswith(full + "\n\n"):
            first_ids = {c["id"] for c in counters[:2]}
            pairs = [(card, cite) for card, cite in zip((c for c in evidence["cards"] if "error" not in c),
                                                        evidence["citations"]) if card["id"] in first_ids]
            if pairs:
                short = agent_views.cards({"cards": [c for c, _ in pairs], "citations": [s for _, s in pairs]})
                return short, answer[len(full):].strip()
    for call in trace:
        judgment = call["result"]
        if call["tool"] == "judge_now" and judgment.get("decision", {}).get("now"):
            changes = call.get("args", {}).get("changes") or []
            overview = agent_views.judge_overview(judgment, changes=changes)
            if overview in answer:
                prefix, _, remainder = answer.partition(overview)
                user_band = any(c["param"] == "band_pct" for c in changes)
                return prefix + agent_views.judge_overview(judgment, changes=changes, user_band=user_band), remainder.strip()
    return answer, ""


def _monthly_table(title, months, paths):
    columns = ["생산월", *(label for label, _ in paths)]
    rows = [[month, *(f"{values[i]:,.0f}" for _, values in paths)] for i, month in enumerate(months)]
    return {"title": title, "columns": columns, "rows": rows}


def _projection_tables(trace):
    tables, runs = [], []
    for call in trace:
        data = call["result"]
        if call["tool"] == "run_forecast" and data.get("production"):
            runs.append(data)
        elif call["tool"] == "compare_scenarios" and data.get("scenarios"):
            tables.append(_monthly_table("시나리오별 월간 일본 내 생산량 (대)", data["months"],
                                         [(s["label"], s["production"]) for s in data["scenarios"]]))
        elif call["tool"] == "what_if" and data.get("after"):
            after = data["after"]
            title = f"{after['scenario']['label']} · 조건 변경 전후 월간 일본 내 생산량 (대)"
            tables.append(_monthly_table(title, after["months"], [("변경 전", data["before"]["production"]),
                                                                  ("변경 후", after["production"])]))
    if not tables and len(runs) > 1 and all(r["months"] == runs[0]["months"] for r in runs):
        labels = [r["scenario"]["label"] for r in runs]
        paths = [(label if labels.count(label) == 1 else f"{label} · 계산 {i + 1}", r["production"])
                 for i, (label, r) in enumerate(zip(labels, runs))]
        tables.append(_monthly_table("시나리오별 월간 일본 내 생산량 (대)", runs[0]["months"], paths))
    return tables


def _sources(trace, answer):
    # Historical judgments nest their dated METI and imports sources inside observed.
    calls = []
    for call in trace:
        result = call["result"]
        if result.get("error") or result.get("not_implemented"):
            continue
        nested = (result.get("observed") or {}).get("series_sources")
        if nested:
            result = dict(result, series_sources=[*result.get("series_sources", []), *nested])
        calls.append(dict(call, result=result))
    report = {}
    report_data._provenance(report, calls, answer)
    return report["sources"]


def _path_values(result, field):
    """Keep scenario IDs with raw values; equal displayed ranges can mask changed paths."""
    return {s["id"]: s.get(field) for s in result["scenarios"]}


def _metric_value(values, fmt):
    if not values or None in values.values():
        return None
    low, high = min(values.values()), max(values.values())
    return format(low, fmt) if low == high else f"{low:{fmt}} ~ {high:{fmt}}"


def _decision_summary(turns, selected, comparison):
    turn = turns[selected]
    call = completed_judgment(turn)
    if not call or turn["reply"].get("preview"):
        return None  # Timing and scenario-fit questions have their own primary answer.
    current = call["result"]
    prior = completed_judgment(turns[comparison["previous_number"]])["result"] if comparison else None
    action = current["decision"]["now"]
    last_action = prior["decision"]["now"] if prior else None
    decisions = {action, last_action} - {None}
    defining_thresholds = []
    if "앞당김" in decisions or "갈림" in decisions or decisions == {"유지"}:
        defining_thresholds.append(("advance_threshold", "앞당김 기준선", "g"))
    if "축소" in decisions or "갈림" in decisions or decisions == {"유지"}:
        defining_thresholds.append(("reduce_threshold", "축소 기준선", "g"))
    metrics = []
    for field, label, fmt in [("window_index", "3개월 평균 생산지수", ".1f"), *defining_thresholds]:
        current_values = _path_values(current, field)
        value = _metric_value(current_values, fmt)
        if value is None:
            continue
        old_values = _path_values(prior, field) if prior else {}
        before = _metric_value(old_values, fmt)
        is_range = len(set(current_values.values())) > 1 or (before is not None and len(set(old_values.values())) > 1)
        state = ""
        if before == value:
            state = ("변동 없음" if old_values == current_values else
                     "시나리오별 값 변동" if is_range else "반올림 전 값 변동")
        metrics.append({"label": label, "value": value, "before": before if before != value else None,
                        "state": state, "is_range": is_range})

    order, lead = current["order_month"], current["lead_months"]
    window = production_window(order, lead)
    window_change = prior is not None and prior["lead_months"] != lead
    conditions = []
    if comparison:
        labels = {a["label"] for a in current.get("axes", [])} | {"판정 폭", "발주시차"}
        conditions = [row for row in comparison["rows"] if row["항목"] in labels and row["직전 판정"] != row["이번 판정"]]
    # Captions compare only the same three production months using unrounded tool outputs.
    caption = ""
    indices = _path_values(current, "window_index")
    if (prior and not window_change and None not in indices.values() and
            indices == _path_values(prior, "window_index") and ("앞당김" in decisions or decisions == {"유지"})):
        high = set(_path_values(current, "advance_threshold").values())
        old_high = set(_path_values(prior, "advance_threshold").values())
        if len(high) == len(old_high) == 1 and None not in high | old_high and high != old_high:
            direction = "높은" if next(iter(high)) > next(iter(old_high)) else "낮은"
            caption = f"같은 생산 기간의 지수에 직전보다 {direction} 앞당김 기준선을 적용했습니다."
    if not caption:
        paths = current["scenarios"]
        if action == "갈림":
            outcomes = list(dict.fromkeys(s["action_now"] for s in paths if s.get("action_now")))
            caption = f"시나리오별 준비 판정은 {' · '.join(outcomes)}로 갈립니다." if len(outcomes) > 1 else ""
        elif all(s.get("action_now") == action and all(s.get(k) is not None for k in
                 ("window_index", "reduce_threshold", "advance_threshold")) for s in paths):
            readings = {"앞당김": "앞당김 기준선 이상입니다.", "축소": "축소 기준선 이하입니다.",
                        "유지": "축소 기준선과 앞당김 기준선 사이에 있습니다."}
            caption = f"모든 시나리오에서 평균 생산지수가 {readings[action]}"
    return {"now": action, "before": last_action, "order_month": order, "observed": current["as_of"]["production"],
            "lead": lead, "scenarios": len(current["scenarios"]), "metrics": metrics, "window": window,
            "old_window": production_window(order, prior["lead_months"]) if window_change else None,
            "conditions": conditions, "caption": caption}


def turn_context(turns, selected):
    """Only the selected, saved tool outputs may support a historical answer."""
    if selected is None or not 0 <= selected < len(turns):
        return None
    turn = turns[selected]
    reply = turn.get("reply", {})
    question = turn.get("question", "")
    trace = reply.get("trace") or []
    counters = _counter_cards(trace)
    main, supplement = _answer_parts(reply, trace, counters)
    counter_ids = {c["id"] for c in counters}
    sources = _sources(trace, reply.get("answer", ""))
    comparison = judgment_comparison(turns, selected)
    return {"question": question, "answer_html": _answer_html(turn.get("failure") or main),
            "supplement_html": _answer_html(supplement), "comparison": comparison,
            "decision": _decision_summary(turns, selected, comparison),
            "counter_cards": counters, "sources": [s for s in sources if s["id"] not in counter_ids],
            "projection_tables": _projection_tables(trace), "provider": reply.get("provider"),
            "model": (reply.get("model") or turn.get("model")) if reply.get("provider") == "anthropic" else None,
            "note": reply.get("note", "")}
