"""SENSE-27 본선 화면. 본선 폴더에서 streamlit run ui/app.py 로 실행한다."""
from __future__ import annotations

import json
import logging
import re
import sys
from html import escape
from inspect import signature
from pathlib import Path
from urllib.parse import quote

import streamlit as st

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from sense27 import agent_views
from sense27.agent_app import Conversation
from sense27.claude_config import claude_settings
from sense27.evidence_panel import counter_panel_cards, show_counter_panel
from sense27.judgment_comparison import judgment_comparison
from sense27.markets import MARKET_CODES, PRODUCT_CODES
from sense27.tools import dispatch


QUESTIONS = {
    "최근 시장 신호": "최근 일본 에어컨 시장은 어떤 상태인가요?",
    "시나리오별 생산 전망": "2027년 일본 내 에어컨 생산은 어떻게 될까요? 시나리오별로 보여 주세요.",
    "ABS 공급 준비 시점": "지금 일본향 ABS 공급 준비를 앞당겨야 하나요?",
    "반대 근거": "이 판단이 틀릴 수 있는 이유를 근거와 함께 말해 주세요.",
}
TOOL_NAMES = {
    "observed_signals": "생산·판매·수입·재고 조회", "lookup_series": "공개 통계 조회",
    "list_scenarios": "시나리오와 가정 조회", "run_forecast": "생산 전망 계산",
    "compare_scenarios": "시나리오 비교", "what_if": "조건 변경 계산",
    "judge_now": "공급 준비 판단", "judge_replay": "과거 판단 재생",
    "search_evidence": "근거 검색", "get_evidence": "근거 원문 정보 조회",
    "calendar_events": "시장 일정 조회",
}
VERIFICATION = {"brief": "대회 브리핑", "snippet_only": "검색 결과 발췌 · 원문 재확인 전",
                "page_fetched": "원문 열람", "verified_2pass": "독립 재검증 완료"}
KIND = {"FACT": "사실", "ESTIMATE": "추정", "ASSUMPTION": "가정"}
COLORS = ["#064975", "#DA291C", "#337765", "#50617B"]
REPORT_FORMAT_VERSION = 2
LEAD_EXAMPLE = "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
BAND_EXAMPLE = "판정 폭을 15%로 바꾸면 지금 발주는?"

# 1.40의 표 width는 픽셀만 받으며, 차트·버튼에는 width 인자가 없다.
STRETCH = {"width": "stretch"}
LEGACY_STRETCH = {"use_container_width": True}
CHART_WIDTH = STRETCH if "width" in signature(st.altair_chart).parameters else LEGACY_STRETCH
BUTTON_WIDTH = STRETCH if "width" in signature(st.button).parameters else LEGACY_STRETCH
TABLE_WIDTH = STRETCH if signature(st.dataframe).parameters["width"].default == "stretch" else LEGACY_STRETCH


def workspace_style():
    st.html("""
    <style>
    :root {
        --sense-ink: #172b40; --sense-muted: #425a70; --sense-blue: #064975;
        --sense-red: #DA291C; --sense-red-hover: #ac2118;
        --sense-line: #cfdae2; --sense-paper: #fff; --sense-sky: #f2f7fb;
    }
    [data-testid="stMainBlockContainer"] {max-width: 74rem; padding-top: 2.25rem;}
    [data-testid="stSidebar"] {border-inline-end: 1px solid var(--sense-line);}
    [data-testid="stSidebar"] h2 {letter-spacing: -.04em; border-left: 4px solid var(--sense-red); padding-left: .65rem;}
    [data-testid="stMain"] :is(h1,h2,h3) {letter-spacing: -.035em; word-break: keep-all;}
    [data-testid="stMain"] p {overflow-wrap: anywhere;}
    .st-key-global-intro, .st-key-japan-intro {
        background: var(--sense-ink); color: white; border-top: 4px solid var(--sense-red);
        border-radius: .75rem; padding: clamp(1.25rem, 3vw, 2.5rem);
    }
    :is(.st-key-global-intro,.st-key-japan-intro) h1 {
        color: white; font-size: clamp(2rem, 4vw, 3.1rem); line-height: 1.14; padding: 0;
    }
    :is(.st-key-global-intro,.st-key-japan-intro) p {color: #edf4f9; line-height: 1.55;}
    :is(.st-key-global-intro,.st-key-japan-intro) [data-testid="stCaptionContainer"] p {
        color: #b9d7ec; font-weight: 650;
    }
    .st-key-market-signals [data-testid="stMetric"], .st-key-first-question, .st-key-next-questions {
        background: var(--sense-sky); color: var(--sense-ink); border: 1px solid var(--sense-line);
        border-radius: .65rem; padding: 1rem 1.15rem;
    }
    :is(.st-key-first-question,.st-key-next-questions) h3 {color: var(--sense-ink); padding: 0;}
    .st-key-market-signals [data-testid="stMetricLabel"] {color: var(--sense-muted);}
    .st-key-market-signals [data-testid="stMetricValue"] {
        color: var(--sense-blue); font-variant-numeric: tabular-nums; font-weight: 700;
    }
    .st-key-judgment-comparison {border-inline-start: 4px solid var(--sense-blue);}
    .st-key-result-actions {border-inline-start: 4px solid var(--sense-red);}
    .sense-changes {display: grid; grid-template-columns: repeat(auto-fit, minmax(min(10rem,100%),1fr)); gap: .6rem; margin: 0;}
    .sense-changes div {padding: .7rem .85rem; background: var(--sense-sky); border-radius: .4rem;}
    .sense-changes dt {font-size: .83rem; color: var(--sense-muted); font-weight: 600;}
    .sense-changes dd {margin: .2rem 0 0; color: var(--sense-blue); font-weight: 750; font-size: 1.14rem;}
    :is([data-testid="stButton"],[data-testid="stDownloadButton"]) button {min-height: 2.75rem;}
    button[kind="primary"]:not(:disabled) {
        background: var(--sense-red); border-color: var(--sense-red); color: white;
    }
    button[kind="primary"]:not(:disabled):hover {background: var(--sense-red-hover); border-color: var(--sense-red-hover);}
    button[kind="primary"]:not(:disabled) p {color: white;}
    :is(.st-key-first-question,.st-key-next-questions) button[kind="secondary"] {
        background: var(--sense-paper); color: var(--sense-blue); border-color: var(--sense-line);
    }
    :is(.st-key-first-question,.st-key-next-questions) button[kind="secondary"]:hover {border-color: var(--sense-blue);}
    :is([data-testid="stButton"],[data-testid="stDownloadButton"]) button:focus-visible {
        outline: 3px solid #3980b4; outline-offset: 2px;
    }
    @media (max-width: 700px) {
        [data-testid="stMainBlockContainer"] {padding: 3.25rem 1rem 4.5rem;}
    }
    </style>
    """)


def plot_monthly(months, lines, unit, key, colors=COLORS):
    """모두 같은 월에 대응하는 도구 출력 열만 그린다."""
    rows = [
        {"월": month, "항목": label, "값": value}
        for label, values in lines.items() if values and len(values) == len(months)
        for month, value in zip(months, values) if value is not None
    ]
    if not rows:
        return
    import altair as alt
    import pandas as pd

    frame = pd.DataFrame(rows)
    labels = list(frame["항목"].unique())
    line = alt.Chart(frame).mark_line(point=True, strokeWidth=2.7).encode(
        x=alt.X("월:O", title=None, axis=alt.Axis(labelAngle=-30)),
        y=alt.Y("값:Q", title=unit, scale=alt.Scale(zero=unit == "대")),
        color=alt.Color("항목:N", title=None, scale=alt.Scale(domain=labels, range=colors),
                        legend=alt.Legend(orient="bottom", columns=2)),
        strokeDash=alt.StrokeDash("항목:N", title=None, scale=alt.Scale(domain=labels,
                                  range=[[1, 0], [7, 3], [2, 3], [8, 3, 2, 3]])),
        tooltip=["월:O", "항목:N", alt.Tooltip("값:Q", title=unit, format=",.1f")],
    )
    if unit == "생산 지수":
        baseline = alt.Chart(pd.DataFrame({"기준": [100]})).mark_rule(
            color="#7b828a", strokeDash=[4, 4]
        ).encode(y="기준:Q")
        line = baseline + line
    chart = (line.properties(height=230, background="white", padding=10)
             .configure_axis(labelColor="#354d61", titleColor="#253d50", labelFontSize=12, gridColor="#dfe6eb")
             .configure_legend(labelColor="#243b50", labelFontSize=12)
             .configure_view(stroke=None))
    st.altair_chart(chart, key=key, theme=None, **CHART_WIDTH)


def market_snapshot():
    signal = dispatch("observed_signals")
    if "error" in signal:
        st.warning("최근 시장 요약을 불러오지 못했습니다. 질문을 입력해 개별 자료를 조회할 수 있습니다.")
        return
    dates = signal["as_of"]
    st.subheader("최근 시장 신호")
    st.caption(f"생산·판매·재고 {dates['production']} 기준  ·  수입 {dates['imports']} 기준")
    production, sales, inventory = st.container(key="market-signals").columns(3)
    production.metric("일본 내 생산 지수", signal["production"]["index"], help="최근 3개월 합계. 평년 동월 기준은 100입니다.")
    sales.metric("제조사 판매 지수", signal["sales"]["index"], help="생산과 같은 기간의 지수입니다. 제조사 판매에는 수입 수취분이 포함됩니다.")
    inventory.metric("제조사 재고 (개월분)", signal["inventory"]["cover_months"], help=signal["inventory"]["basis"])
    with st.expander("최근 1년의 일본 내 생산과 제조사 판매", expanded=True):
        lines = {}
        months = []
        citations = []
        for series, label in (("jp_production", "일본 내 생산"), ("jp_sales", "제조사 판매")):
            data = dispatch("lookup_series", {"series_name": series, "end": dates["production"]})
            if data.get("error"):
                st.caption(f"{label} 시계열을 불러오지 못했습니다.")
                continue
            values = {row["month"]: row["value"] for row in data["rows"][-12:]}
            if not months:
                months = list(values)
            lines[label] = [values.get(month) for month in months]
            citations.extend(series_citations(data))
        plot_monthly(months, lines, "대", "market-history", colors=["#064975", "#377996"])
        for citation in dict.fromkeys(citations):
            st.caption(answer_markdown(citation))


def show_production_ensemble():
    path = PROJECT / "data" / "models" / "production_ensemble_2027.json"
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    with st.expander("2027년 일본 생산량 · 세 모델 혼합 전망"):
        st.caption(f"일본 경제산업성(METI)의 4.0kW 이하 분리형 에어컨 실내기 생산량 · "
                   f"{snapshot['observation_through']} 실적까지 반영 · {snapshot['issue_month']} 전망")
        st.metric("2027년 연간 예상 생산량", f"{snapshot['annual_units']:,.0f}대")
        weights = snapshot["weights_pct"]
        st.write(f"트리 부스팅 {weights['tree']:.2f}% · 계절 평균 {weights['seasonal']:.2f}% · "
                 f"Attention-LSTM {weights['lstm']:.2f}%")
        st.caption(f"각 예측 시점에 알 수 있던 실적으로 가중치를 정해 {snapshot['evaluation_months']}개월을 검증했습니다. "
                   f"물량가중 절대오차율(WAPE)은 혼합 모델 {snapshot['test_wape_pct']:.2f}%, "
                   f"계절 평균 단독 {snapshot['seasonal_test_wape_pct']:.2f}%입니다. 낮을수록 정확합니다.")
        rows = snapshot["months"]
        plot_monthly([r["month"] for r in rows], {"혼합 전망": [r["production_units"] for r in rows]},
                     "대", "production-ensemble-2027")
        st.dataframe([{"월": r["month"], "예상 생산량(대)": round(r["production_units"])} for r in rows],
                     hide_index=True, **TABLE_WIDTH)


def series_citations(result):
    sources = result.get("series_sources", [])
    if not sources:
        return result.get("citations", [])
    citations = []
    for source in sources:
        label = literal(source["dataset"])
        url = source.get("url") or ""
        if url.startswith(("https://", "http://")):
            label = f"[{label}](<{quote(url, safe=':/?=&%+#')}>)"
        citations.append(f"{literal(source['publisher'])} · {label} · {source['through']} 실적까지")
    return citations


def literal(value):
    """자료의 마크다운 기호를 Streamlit에 문자 그대로 표시한다."""
    return re.sub(r"([\\~$`*_\[\]<>|])", r"\\\1", value)


def answer_markdown(text, cards=()):
    """카드 원문과 생성한 문장의 범위를 이스케이프하고 표·강조·원문 링크를 보존한다."""
    replacements = {}
    for card in cards:
        for field in ("claim_ko", "period", "notes", "source_title", "publisher"):
            source = card.get(field)
            if source:
                escaped = literal(source)
                if escaped != source:
                    replacements[source] = escaped
    if not replacements and "~" not in text:
        return text
    tokens = [r"https?://[^\s<>]+", *map(re.escape, sorted(replacements, key=len, reverse=True)),
              r"(?<!\\)(?:\\\\)*~"]

    def escape(match):
        token = match[0]
        if token.startswith(("http://", "https://")):
            return token.replace("~", "%7E")
        if token in replacements:
            return replacements[token]
        return token[:-1] + r"\~"   # 이미 홀수 개의 역슬래시로 이스케이프된 ~는 매치되지 않는다.

    return re.sub("|".join(tokens), escape, text)


def show_source(card):
    if card.get("error"):
        st.caption(f"{card['id']} · 근거를 찾지 못했습니다.")
        return
    title, url = literal(card["source_title"]), card.get("url", "")
    if url.startswith(("https://", "http://")):
        href = quote(url, safe=":/?=&%+#")
        title = f"[{title}](<{href}>)"
    publication = card.get("published") or "게시일 미확인"
    st.caption(answer_markdown(f"{card['id']} · {literal(card['publisher'])} · {publication} · "
                               f"{VERIFICATION.get(card['verification'], card['verification'])}  \n{title}"))


def evidence_for_turn(trace):
    """도구가 직접 반환한 카드와 출처 줄을 보존해 과거 답변에 최신 실적을 섞지 않는다."""
    cards, citations = {}, []
    for call in trace:
        result = call["result"]
        if call["tool"] in ("get_evidence", "search_evidence"):
            cited_ids = call.get("cited_ids")
            for card in result.get("cards", []):
                if cited_ids is None or card["id"] in cited_ids:
                    cards[card["id"]] = card
        else:
            citations.extend(series_citations(result))
            if result.get("observed"):
                citations.extend(series_citations(result["observed"]))
    return list(cards.values()), list(dict.fromkeys(citations))


def display_judgment_basis(text, basis):
    """도구의 판정 설명 문단만 화면용 문체로 표시한다."""
    paragraphs = text.split("\n\n")
    if basis not in paragraphs:
        return text
    wording = {
        "모든 시나리오에서 발주시차를 적용한 세 달의 평균 생산지수가 같은 판정을 가리켜요.":
            "발주시차를 적용한 세 달의 평균 생산지수로 판단하면 모든 시나리오의 발주 판정이 같습니다.",
        "시나리오별 세 달의 평균 생산지수가 서로 다른 공급 준비 판정을 가리켜요.":
            "세 달의 평균 생산지수로 판단하면 시나리오별 공급 준비 판정이 다릅니다.",
        "사용자가 적용한 값이 해당 실적월의 관측을 반영한 기준값과 달라요.":
            "사용자가 적용한 값이 해당 실적월의 관측을 반영한 기준값과 다릅니다.",
        "판정 구간에 필요한 세 달의 생산 전망을 모두 확보할 수 없어요.":
            "판정 구간에 필요한 세 달의 생산 전망을 모두 확보할 수 없습니다.",
    }
    shown = re.sub(r"^사용자 가정에 따른 조건부 분석이에요\((.+?)\)\. ",
                   r"사용자가 지정한 \1을 적용한 결과입니다. ", basis)
    for original, replacement in wording.items():
        shown = shown.replace(original, replacement)
    paragraphs[paragraphs.index(basis)] = shown
    return "\n\n".join(paragraphs)


def result_chart(tool, result, key, forecasts):
    if tool == "compare_scenarios":
        st.markdown("**시나리오별 일본 내 생산 지수** · 평년 동월 = 100")
        plot_monthly(result["months"], {s["label"]: s["index"] for s in result["scenarios"]}, "생산 지수", key)
        catalog = dispatch("list_scenarios")
        if "error" not in catalog:
            with st.expander("시나리오별 가정 비교"):
                by_id = {s["id"]: s for s in catalog["scenarios"]}
                rows = []
                for p in catalog["parameters"]:
                    row = {"가정": p["label"], "검증": "검증됨" if p["verified"] else "미검증"}
                    for scenario in result["scenarios"]:
                        source = by_id.get(scenario["id"])
                        if source:
                            row[scenario["label"]] = str(source["params"][p["param"]])
                    rows.append(row)
                st.dataframe(rows, hide_index=True, **TABLE_WIDTH)
    elif tool == "what_if":
        before, after = result["before"], result["after"]
        st.markdown(f"**{literal(after['scenario']['label'])} · 조건 변경 전후 생산 지수** · 평년 동월 = 100")
        plot_monthly(after["months"], {"변경 전": before["index"], "변경 후": after["index"]}, "생산 지수", key)
    elif tool == "run_forecast":
        if len(forecasts) > 1:
            st.markdown("**시나리오별 일본 내 생산량**")
            plot_monthly(result["months"], {name: path["production"] for name, path in forecasts.items()}, "대", key)
        else:
            st.markdown(f"**{literal(result['scenario']['label'])}** · 평년 동월 = 100")
            plot_monthly(result["months"], {"일본 내 생산": result["index"]}, "생산 지수", key)
    elif tool == "judge_replay":
        st.dataframe([{"실적 기준월": s["as_of"], "발주월": s["order_month"], "생산 지수": s["production_index"],
                       "관측": s["reading"], "당시 판정": s["decision"]} for s in result["steps"]],
                     hide_index=True, **TABLE_WIDTH)


def show_judgment_comparison(comparison, number):
    with st.container(border=True, key="judgment-comparison"):
        st.subheader("직전 판정과 비교")
        st.caption(f"분석 기록 {comparison['previous_number'] + 1} → {number + 1} · "
                   f"{comparison['order_month']} 발주 · {comparison['as_of']} 생산 실적 기준 · {comparison['scope']}")
        summary = []
        for row in comparison["rows"]:
            if row["항목"] not in ("ABS 공급 준비", "판정 폭", "앞당김 기준선", "3개월 평균 생산지수"):
                continue
            before, after = row["직전 판정"], row["이번 판정"]
            value = f"{before} → {after}" if before != after else f"{after} (동일)"
            summary.append(f"<div><dt>{escape(row['항목'])}</dt><dd>{escape(value)}</dd></div>")
        if summary:
            st.html('<dl class="sense-changes">' + "".join(summary) + "</dl>")
        st.dataframe(comparison["rows"], hide_index=True, **TABLE_WIDTH)


def render_turn(session, number, mode, session_key):
    turns = session["turns"]
    turn = turns[number]
    with st.chat_message("user"):
        st.write(turn["question"])
    with st.chat_message("assistant"):
        if "failure" in turn:
            st.error(turn["failure"])
            return
        reply = turn["reply"]
        trace = reply["trace"]
        cards, citations = evidence_for_turn(trace)
        counter_cards = counter_panel_cards(trace, cards)
        answer, detail_text = reply["answer"], ""
        judge_call = next((c for c in trace if c["tool"] == "judge_now" and "error" not in c["result"]), None)
        judgment = judge_call["result"] if judge_call else None
        judgment_changes = judge_call["args"].get("changes", []) if judge_call else []
        overview = agent_views.judge_overview(judgment, changes=judgment_changes) if judgment and judgment["decision"]["now"] else ""
        if reply.get("preview"):
            detail_text = answer.removeprefix(reply["preview"]).strip()
            answer = reply["preview"]
        elif overview and overview in answer:
            prefix, _, detail_text = answer.partition(overview)
            user_band = any(c["param"] == "band_pct" for c in judgment_changes)
            answer = prefix + agent_views.judge_overview(judgment, user_band=user_band, changes=judgment_changes)
            detail_text = detail_text.strip()
        if judgment:
            basis = judgment["decision"]["basis"]
            answer = display_judgment_basis(answer, basis)
            detail_text = display_judgment_basis(detail_text, basis)
        if counter_cards:
            evidence = trace[0]["result"]
            full_list = agent_views.cards(evidence)
            if answer == full_list or answer.startswith(full_list + "\n\n"):
                # Opus가 함께 조회한 시나리오 등은 상세 결과에 두고, 요청한 근거를 먼저 보여 준다.
                detail_text = "\n\n".join(filter(None, (answer[len(full_list):].strip(), detail_text)))
                answer = full_list
                primary = {card["id"] for card in counter_cards[:2]}
                pairs = [(card, cite) for card, cite in zip(
                    (c for c in evidence["cards"] if "error" not in c), evidence["citations"]
                ) if card["id"] in primary]
                if pairs:
                    answer = agent_views.cards({"cards": [c for c, _ in pairs],
                                                "citations": [cite for _, cite in pairs]})
        comparison = judgment_comparison(turns, number)
        if comparison:
            show_judgment_comparison(comparison, number)
        st.markdown(answer_markdown(answer, cards))
        if counter_cards:
            show_counter_panel(counter_cards, f"sense27_counter_{session_key!r}_{number}",
                               literal=literal, show_source=show_source)
        if reply.get("note"):
            st.caption(answer_markdown(reply["note"]))
        if reply.get("provider") == "anthropic":
            served_model = reply.get("model") or turn.get("model")
            status = "Claude API · 도구 조회 완료"
            st.caption(f"{status} · {literal(served_model)}" if served_model else status)
        elif mode == "Claude" and not reply.get("note"):
            st.caption("앱에서 저장된 자료로 답했습니다.")
        if number == len(turns) - 1:
            next_questions(turn, session)
        charts = ("compare_scenarios", "what_if", "run_forecast", "judge_replay")
        changes = {c["result"]["after"]["scenario"]["label"]: c for c in trace
                   if c["tool"] == "what_if" and "after" in c["result"]}
        raw_names = {i: c["result"]["scenario"]["label"] for i, c in enumerate(trace)
                     if c["tool"] == "run_forecast" and "production" in c["result"]}
        labels = list(raw_names.values())
        run_names = {i: name if labels.count(name) == 1 else f"{name} · 계산 {n}"
                     for n, (i, name) in enumerate(raw_names.items(), 1)}
        forecasts = {name: trace[i]["result"] for i, name in run_names.items()}
        selected_change = None
        if len(changes) > 1:
            first_changed = next((i for i, c in enumerate(changes.values()) if any(c["result"]["delta"]["production"])), 0)
            selected = st.selectbox("조건 변경을 비교할 시나리오", list(changes), index=first_changed,
                                    key=f"compare-choice-{number}")
            selected_change = changes[selected]
        for call in reversed(trace):
            if call["tool"] in charts and "error" not in call["result"]:
                if call["tool"] == "what_if" and selected_change:
                    call = selected_change
                result_chart(call["tool"], call["result"], f"reply-chart-{number}", forecasts)
                break
        assumptions, notes = {}, []
        for i, call in enumerate(trace):
            if call["tool"] == "what_if" and selected_change and call is not selected_change:
                continue
            result = call["result"]
            detail = result.get("after", result)
            for row in detail.get("assumptions", []):
                assumption = assumptions.setdefault(row["param"], {
                    "가정": row["label"], "검증": "검증됨" if row["verified"] else "미검증",
                })
                column = run_names[i] if len(forecasts) > 1 and i in run_names else "값"
                assumption[column] = str(row["value"])
            notes.extend(detail.get("notes", []))
        panel_ids = {card["id"] for card in counter_cards}
        detail_cards = [card for card in cards if card["id"] not in panel_ids]
        if judgment or assumptions or notes or detail_cards or citations or detail_text:
            detail_label = "판정 근거와 출처" if judgment else "조회한 근거와 출처"
            if counter_cards and detail_text:
                detail_label = "추가 조회 결과와 출처"
            with st.expander(detail_label):
                if detail_text:
                    st.markdown(answer_markdown(detail_text, cards))
                if judgment:
                    if overview and overview not in reply["answer"]:
                        st.markdown(answer_markdown(overview))
                    st.markdown("**가정별 판별 상태**")
                    st.dataframe([{"가정": a["label"], "판별 상태": a["status"],
                                   "구분 가능 시점": a["distinguishable_from"] or (
                                       "해당 없음" if a["status"] == "관측으로 좁혀짐" else "시점 미정")}
                                  for a in judgment["axes"]], hide_index=True, **TABLE_WIDTH)
                if assumptions:
                    st.dataframe(list(assumptions.values()), hide_index=True, **TABLE_WIDTH)
                for note in dict.fromkeys(notes):
                    st.markdown(literal(note))
                for card in detail_cards:
                    if "error" not in card:
                        st.markdown(f"**{KIND.get(card['kind'], card['kind'])}** · {literal(card['claim_ko'])}")
                        if card.get("period"):
                            st.caption(f"자료 기간  {literal(card['period'])}")
                    show_source(card)
                for citation in citations:
                    st.caption(answer_markdown(citation))
        if trace:
            with st.expander(f"도구 호출 {len(trace)}회"):
                for call in trace:
                    st.markdown(f"**{TOOL_NAMES.get(call['tool'], call['tool'])}**")
                    st.json({"도구": call["tool"], "입력": call["args"], "출력": call["result"]}, expanded=False)


def start_at_question(session_key, number):
    view = (session_key, number)
    previous, revision = st.session_state.get("sense27_displayed_answer", (None, 0))
    if previous == view:
        return
    revision += 1
    st.session_state["sense27_displayed_answer"] = (view, revision)
    inline_script = "unsafe_allow_javascript" in signature(st.html).parameters
    document = "document" if inline_script else "window.parent.document"
    # 같은 위치의 컴포넌트를 재사용해도 답변 전환마다 한 번만 실행한다.
    # 사용자 질문·답변은 스크립트에 삽입하지 않는다.
    script = f"""<script data-answer-view="{revision}">
        requestAnimationFrame(() => {{
            try {{
                const page = {document};
                const main = page.querySelector('[data-testid="stMain"], section.main') || page.scrollingElement;
                if (main) main.scrollTo({{top: 0, behavior: 'instant'}});
            }} catch {{ /* 구버전의 임베드가 상위 문서 접근을 제한할 수 있다. */ }}
        }});
    </script>"""
    if inline_script:
        st.html(script, unsafe_allow_javascript=True)
    else:
        from streamlit.components.v1 import html
        html(script, height=0)


def queue_question(session, question):
    session["pending_question"] = question


def open_analysis_view(session, home):
    session["show_home"] = home


def next_questions(turn, session):
    trace = turn.get("reply", {}).get("trace", [])
    if not trace:
        return
    judgment = next((call["result"] for call in trace if call["tool"] == "judge_now"
                     and "error" not in call["result"]), {})
    band_can_change = (judgment.get("decision", {}).get("now") and
                       any(s.get("band_pct") != 15 for s in judgment.get("scenarios", [])))
    if band_can_change:
        first = ("판정 폭을 15%로 바꾸면?", BAND_EXAMPLE)
    elif judgment.get("decision", {}).get("now"):
        first = ("시나리오별 생산 전망 비교", QUESTIONS["시나리오별 생산 전망"])
    else:
        first = ("발주시차가 2개월이라면?", LEAD_EXAMPLE)
    second = ("판단을 뒤집을 반대 근거는?", QUESTIONS["반대 근거"])
    if trace[0].get("args", {}).get("stance") == "counter":
        second = ("최근 생산과 판매 신호는?", QUESTIONS["최근 시장 신호"])
    with st.container(key="next-questions"):
        st.subheader("이어서 물어보기")
        for column, (label, question) in zip(st.columns(2), (first, second)):
            column.button(label, on_click=queue_question, args=(session, question), **BUTTON_WIDTH)


def japan_home(session):
    with st.container(key="japan-intro"):
        st.caption("일본  /  가정용 에어컨  /  첨단소재 SCM")
        st.title("에어컨 수요와 ABS 공급")
        st.write("최근 생산과 판매를 확인하고, 2027년 수요 반동에 대비해 소재 발주를 언제 조정할지 검토합니다.")
    if session["turns"]:
        st.button("보던 답변으로 돌아가기", on_click=open_analysis_view, args=(session, False))
    workflow = st.radio("분석 업무", ["시장 개요", "시나리오 비교", "공급 준비", "근거 조회"],
                        horizontal=True, key="sense27_japan_workflow")
    if workflow == "시장 개요":
        with st.container(key="first-question"):
            st.subheader("분석 질문")
            supply, market = st.columns(2)
            supply.button("발주시차가 2개월이라면?", type="primary", on_click=queue_question,
                          args=(session, LEAD_EXAMPLE), **BUTTON_WIDTH)
            market.button("시장 신호 해석하기", on_click=queue_question,
                          args=(session, QUESTIONS["최근 시장 신호"]), **BUTTON_WIDTH)
        market_snapshot()
        show_production_ensemble()
    elif workflow == "시나리오 비교":
        st.subheader("2027년 생산 전망 비교")
        st.write("선구매가 얼마나 컸고 반동이 언제 시작되는지에 따라 월별 생산이 달라집니다.")
        catalog = dispatch("list_scenarios")
        if "scenarios" in catalog:
            st.dataframe([{"시나리오": s["label"], "수요 가정": s["story"]} for s in catalog["scenarios"]],
                         hide_index=True, **TABLE_WIDTH)
        st.button("시나리오별 전망 계산", type="primary", on_click=queue_question,
                  args=(session, QUESTIONS["시나리오별 생산 전망"]))
    elif workflow == "공급 준비":
        st.subheader("소재 발주시차로 공급 시점 판단")
        st.write("수지 발주가 완제품 생산보다 몇 개월 앞서는지 입력하면, 해당 기간의 생산 전망으로 발주 시점을 판단합니다.")
        spec = next((s for s in dispatch("list_scenarios").get("user_inputs", []) if s["name"] == "lead_months"), None)
        if spec is None:
            st.warning("발주시차 입력 범위를 불러오지 못했습니다.")
            return
        low, high = spec["range"]
        lead = st.selectbox("소재 발주시차", range(low, high + 1), index=None, key="sense27_lead_months",
                            format_func=lambda months: f"{months}개월", placeholder="현업 발주시차를 선택하세요")
        question = f"발주시차 {lead}개월이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?" if lead is not None else None
        st.button("공급 준비 시점 판단", type="primary", disabled=lead is None, on_click=queue_question,
                  args=(session, question))
    else:
        st.subheader("근거와 원문 조회")
        keyword = st.text_input("근거 검색어", key="sense27_evidence_query", placeholder="예: 재고, 보조금, METI")
        keyword = keyword.strip()
        if keyword:
            found = dispatch("search_evidence", {"query": keyword, "limit": 6})
            if "error" in found:
                st.warning("근거 자료를 불러오지 못했습니다.")
            elif not found["cards"]:
                st.info("검색 결과가 없습니다. 다른 통계명이나 기관명을 입력해 보세요.")
            for card in found.get("cards", []):
                with st.expander(f"{card['id']} · {card['publisher']}"):
                    st.write(literal(card["claim_ko"]))
                    show_source(card)
        else:
            st.caption("통계명이나 기관명을 입력하면 관련 근거와 원문 출처를 확인할 수 있습니다.")
        st.button("반대 근거로 판단 점검", on_click=queue_question, args=(session, QUESTIONS["반대 근거"]))


def result_actions(turn, number, session):
    with st.container(border=True, key="result-actions"):
        st.caption(f"구매 검토  /  분석 기록 {number + 1}")
        download, home = st.columns(2)
        home.button("분석 홈으로", on_click=open_analysis_view, args=(session, True), **BUTTON_WIDTH)
        if "reply" not in turn:
            return
        try:
            if turn.get("report_format_version") != REPORT_FORMAT_VERSION or "report_pdf" not in turn:
                from sense27.report_data import build_report
                from sense27.report_pdf import build_report_pdf

                reply = turn["reply"]
                effective_model = (reply.get("model") or turn.get("model")) if reply.get("provider") == "anthropic" else None
                report = build_report(turn["question"], reply, model=effective_model)
                turn["report_pdf"] = build_report_pdf(report)
                turn["report_actions"] = report.get("actions", [])
                turn["report_format_version"] = REPORT_FORMAT_VERSION
            with download:
                st.download_button("구매 검토 보고서 PDF 다운로드", data=turn["report_pdf"],
                                   file_name=f"SENSE-27_JP_구매검토_{number + 1:02d}.pdf",
                                   key=f"sense27_report_pdf_{number}", mime="application/pdf",
                                   type="primary", **BUTTON_WIDTH)
        except Exception:
            logging.getLogger(__name__).exception("SENSE-27 PDF 생성 실패")
            st.warning("이 답변의 PDF를 생성하지 못했습니다. 화면에서 답변과 근거를 확인할 수 있습니다.")
        if turn.get("report_actions"):
            with st.expander("후속 검토 항목"):
                for action in turn["report_actions"]:
                    st.markdown(f"- {literal(action)}")


def japan_ac_workspace(scope):
    # 다른 국가·품목으로 이동하면 숨겨진 위젯이 정리되므로 대화와 설정은 별도로 보관한다.
    api_key, configured_model = claude_settings()
    default_mode = "Claude" if api_key else "오프라인"
    last_mode, last_model = st.session_state.get("sense27_claude_preferences", (default_mode, ""))
    with st.sidebar:
        st.subheader("질문 선택")
        preset = None
        for label, question in QUESTIONS.items():
            if st.button(label, **BUTTON_WIDTH):
                preset = question
        st.divider()
        st.session_state.setdefault("sense27_response_mode", last_mode)
        mode = st.selectbox("응답 방식", ["Claude", "오프라인"], key="sense27_response_mode",
                            help="오프라인은 저장된 자료와 규칙으로 답합니다.")
        model = None
        if mode == "Claude":
            st.session_state.setdefault("sense27_claude_model", last_model)
            last_model = st.text_input("모델명", key="sense27_claude_model", placeholder=configured_model).strip()
            model = last_model or None
            if api_key:
                st.caption("Claude 호출 시 질문과 대화 맥락, 조회 결과가 Anthropic API로 전송됩니다.")
            else:
                st.warning("Claude를 사용하려면 .env에 ANTHROPIC_API_KEY를 입력하세요.")
        st.session_state["sense27_claude_preferences"] = (mode, last_model)
        reset = st.button("새 대화", **BUTTON_WIDTH)
    sessions = st.session_state.setdefault("sense27_sessions", {})
    session_key = (*scope, mode, model)
    # 국가·품목 선택을 도입하기 전의 세션은 모두 일본 가정용 에어컨 대화다.
    legacy_key = (mode, model)
    if legacy_key in sessions and session_key not in sessions:
        sessions[session_key] = sessions.pop(legacy_key)
    if reset or session_key not in sessions:
        provider = "anthropic" if mode == "Claude" else "offline"
        sessions[session_key] = {"agent": Conversation(provider=provider, model=model), "turns": []}
    session = sessions[session_key]
    # 기본 위치의 chat_input은 본문을 대화 끝으로 자동 스크롤한다.
    # 하단 영역을 직접 지정하면 입력창 위치를 유지하면서 본문을 독립적으로 읽을 수 있다.
    input_bar = st.bottom if hasattr(st, "bottom") else st.container()
    question = input_bar.chat_input("시장 신호, 반동 시나리오, 공급 준비 시점을 질문해 주십시오.")
    pending = session.pop("pending_question", None)
    question = preset or question or pending
    if question:
        turn = {"question": question}
        try:
            with st.spinner("공개 자료와 계산 결과를 확인하고 있습니다."):
                turn["reply"] = session["agent"].ask(question)
            if turn["reply"].get("provider") == "anthropic":
                turn["model"] = turn["reply"].get("model") or model or configured_model
        except Exception:
            logging.getLogger(__name__).exception("SENSE-27 대화 실행 실패")
            turn["failure"] = "이번 질문의 답변을 완료하지 못했습니다. 질문을 다시 보내거나 새 대화를 시작해 주십시오."
        session["turns"].append(turn)
        session["show_home"] = False
    turns = session["turns"]
    if not turns:
        st.session_state.pop("sense27_displayed_answer", None)
        japan_home(session)
        return
    number = len(turns) - 1
    if number:
        history_key = f"sense27_history_{session_key!r}"
        if question:
            st.session_state[history_key] = number
        else:
            st.session_state.setdefault(history_key, session.get("selected_turn", number))
        number = st.sidebar.selectbox("대화 기록", range(number, -1, -1),
                                      format_func=lambda i: f"{i + 1}. {turns[i]['question']}", key=history_key,
                                      on_change=open_analysis_view, args=(session, False),
                                      help="이전 답변을 다시 볼 수 있습니다. 새 질문은 가장 최근 대화의 조건을 이어받습니다.")
    session["selected_turn"] = number
    if session.get("show_home"):
        st.session_state.pop("sense27_displayed_answer", None)
        japan_home(session)
        return
    result_actions(turns[number], number, session)
    with st.container(key=f"answer-turn-{number}"):
        render_turn(session, number, mode, session_key)
    start_at_question(session_key, number)


ANALYSIS_WORKSPACES = {("JP", "residential_ac"): japan_ac_workspace}


def reset_product():
    st.session_state["sense27_product"] = None


def main():
    st.set_page_config(page_title="SENSE-27 · 글로벌 시장 분석", page_icon="📈", layout="wide")
    workspace_style()
    with st.sidebar:
        st.header("SENSE-27")
        st.caption("롯데케미칼 첨단소재 · SCM 의사결정 지원")

    if st.session_state.get("sense27_product") is None:
        with st.container(key="global-intro"):
            st.caption("롯데케미칼 첨단소재  /  공급망 분석")
            st.title("글로벌 시장 분석")
            st.write("국가·지역을 먼저 고른 뒤, 그 시장에서 분석할 품목을 선택하세요.")
    country_column, product_column = st.columns(2)
    market = country_column.selectbox("국가·지역", list(MARKET_CODES), index=None, key="sense27_market",
                                      placeholder="국가·지역을 검색하거나 선택하세요", on_change=reset_product)
    product = product_column.selectbox("분석 품목", list(PRODUCT_CODES), index=None, key="sense27_product",
                                       disabled=market is None,
                                       placeholder="국가·지역을 먼저 선택하세요" if market is None else "분석할 품목을 선택하세요")
    if market is None:
        supported = {country for country, _ in ANALYSIS_WORKSPACES}
        available_markets = [label for label, code in MARKET_CODES.items() if code in supported]
        st.caption(f"현재 분석 가능한 국가·지역 · {', '.join(available_markets)}")
        return
    country_code = MARKET_CODES[market]
    if product is None:
        available = [label for label, code in PRODUCT_CODES.items() if (country_code, code) in ANALYSIS_WORKSPACES]
        if available:
            st.caption(f"{market}에서 현재 분석 가능한 품목 · {', '.join(available)}")
        else:
            st.info(f"{market} 시장은 현재 서비스 준비 중입니다.")
        return
    scope = (country_code, PRODUCT_CODES[product])
    workspace = ANALYSIS_WORKSPACES.get(scope)
    if workspace:
        workspace(scope)
    else:
        st.title(f"{market} · {product}")
        st.info("현재 서비스 준비 중입니다.")


if __name__ == "__main__":
    main()
