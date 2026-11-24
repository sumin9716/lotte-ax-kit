"""SENSE-27 본선 화면. 본선 폴더에서 streamlit run ui/app.py 로 실행한다."""
from __future__ import annotations

import logging
import re
import sys
from inspect import signature
from pathlib import Path
from urllib.parse import quote

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sense27 import agent_views
from sense27.agent_app import Conversation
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
COLORS = ["#235b9b", "#c16b37", "#338776", "#805494"]

# 1.40의 표 width는 픽셀만 받으며, 차트·버튼에는 width 인자가 없다.
STRETCH = {"width": "stretch"}
LEGACY_STRETCH = {"use_container_width": True}
CHART_WIDTH = STRETCH if "width" in signature(st.altair_chart).parameters else LEGACY_STRETCH
BUTTON_WIDTH = STRETCH if "width" in signature(st.button).parameters else LEGACY_STRETCH
TABLE_WIDTH = STRETCH if signature(st.dataframe).parameters["width"].default == "stretch" else LEGACY_STRETCH


def plot_monthly(months, lines, unit, key):
    """모두 같은 월에 대응하는 도구 출력 열만 그린다."""
    rows = [
        {"월": month, "항목": label, "값": value}
        for label, values in lines.items() if values and len(values) == len(months)
        for month, value in zip(months, values) if value is not None
    ]
    if not rows:
        return
    frame = pd.DataFrame(rows)
    line = alt.Chart(frame).mark_line(point=True, strokeWidth=2.5).encode(
        x=alt.X("월:O", title=None, axis=alt.Axis(labelAngle=-30)),
        y=alt.Y("값:Q", title=unit, scale=alt.Scale(zero=unit == "대")),
        color=alt.Color("항목:N", title=None, scale=alt.Scale(range=COLORS),
                        legend=alt.Legend(orient="bottom", columns=2)),
        tooltip=["월:O", "항목:N", alt.Tooltip("값:Q", title=unit, format=",.1f")],
    )
    if unit == "생산 지수":
        baseline = alt.Chart(pd.DataFrame({"기준": [100]})).mark_rule(
            color="#7b828a", strokeDash=[4, 4]
        ).encode(y="기준:Q")
        line = baseline + line
    st.altair_chart(line.properties(height=230), key=key, **CHART_WIDTH)


def market_snapshot():
    signal = dispatch("observed_signals")
    if "error" in signal:
        st.warning("최근 시장 요약을 불러오지 못했습니다. 질문을 입력해 개별 자료를 조회할 수 있습니다.")
        return
    dates = signal["as_of"]
    st.subheader("최근 시장 신호")
    st.caption(f"생산·판매·재고 {dates['production']} 기준  ·  수입 {dates['imports']} 기준")
    production, sales, inventory = st.columns(3)
    production.metric("일본 내 생산 지수", signal["production"]["index"], help="최근 3개월 합계. 평년 동월 기준은 100입니다.")
    sales.metric("제조사 판매 지수", signal["sales"]["index"], help="생산과 같은 기간의 지수입니다. 제조사 판매에는 수입 수취분이 포함됩니다.")
    inventory.metric("제조사 재고", f"{signal['inventory']['cover_months']}개월분", help=signal["inventory"]["basis"])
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
        plot_monthly(months, lines, "대", "market-history")
        for citation in dict.fromkeys(citations):
            st.caption(answer_markdown(citation))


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


def render_turn(turn, number):
    with st.chat_message("user"):
        st.write(turn["question"])
    with st.chat_message("assistant"):
        if "failure" in turn:
            st.error(turn["failure"])
            return
        reply = turn["reply"]
        trace = reply["trace"]
        cards, citations = evidence_for_turn(trace)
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
        if len(trace) == 1 and trace[0]["tool"] == "search_evidence" and trace[0]["args"].get("stance") == "counter":
            evidence = trace[0]["result"]
            if len(cards) > 2 and answer == agent_views.cards(evidence):
                answer = agent_views.cards({"cards": cards[:2], "citations": evidence["citations"][:2]})
        st.markdown(answer_markdown(answer, cards))
        if reply.get("note"):
            st.caption(answer_markdown(reply["note"]))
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
        if judgment or assumptions or notes or cards or citations:
            with st.expander("판정 근거와 출처" if judgment else "조회한 근거와 출처"):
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
                for card in cards:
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


def main():
    st.set_page_config(page_title="SENSE-27 · 일본 에어컨 수요와 ABS 공급", page_icon="📈", layout="centered")
    with st.sidebar:
        st.header("SENSE-27")
        st.caption("롯데케미칼 첨단소재 · 공개 정보 분석")
        st.subheader("질문 선택")
        preset = None
        for label, question in QUESTIONS.items():
            if st.button(label, **BUTTON_WIDTH):
                preset = question
        st.divider()
        mode = st.selectbox("응답 방식", ["오프라인", "OpenAI"], help="오프라인은 저장된 자료와 규칙으로 답합니다.")
        model = None
        if mode == "OpenAI":
            model = st.text_input("모델명", placeholder="서버의 OPENAI_MODEL 사용").strip() or None
            st.caption("질문과 대화 맥락, 조회 결과가 설정된 OpenAI API로 전송됩니다.")
        reset = st.button("새 대화", **BUTTON_WIDTH)
    sessions = st.session_state.setdefault("sense27_sessions", {})
    session_key = (mode, model)
    if reset or session_key not in sessions:
        provider = "openai" if mode == "OpenAI" else "offline"
        sessions[session_key] = {"agent": Conversation(provider=provider, model=model), "turns": []}
    session = sessions[session_key]
    # 기본 위치의 chat_input은 본문을 대화 끝으로 자동 스크롤한다.
    # 하단 영역을 직접 지정하면 입력창 위치를 유지하면서 본문을 독립적으로 읽을 수 있다.
    input_bar = st.bottom if hasattr(st, "bottom") else st.container()
    question = input_bar.chat_input("시장 신호, 반동 시나리오, 공급 준비 시점을 질문해 주십시오.")
    question = preset or question
    if question:
        turn = {"question": question}
        try:
            with st.spinner("공개 자료와 계산 결과를 확인하고 있습니다."):
                turn["reply"] = session["agent"].ask(question)
        except Exception:
            logging.getLogger(__name__).exception("SENSE-27 대화 실행 실패")
            turn["failure"] = "이번 질문의 답변을 완료하지 못했습니다. 질문을 다시 보내거나 새 대화를 시작해 주십시오."
        session["turns"].append(turn)
    turns = session["turns"]
    if not turns:
        st.session_state.pop("sense27_displayed_answer", None)
        st.caption("2027 수요 전망  /  일본 가정용 에어컨")
        st.title("에어컨 수요와 ABS 공급")
        market_snapshot()
        return
    number = len(turns) - 1
    if number:
        history_key = f"sense27_history_{session_key!r}"
        if question:
            st.session_state[history_key] = number
        number = st.sidebar.selectbox("대화 기록", range(number, -1, -1),
                                      format_func=lambda i: f"{i + 1}. {turns[i]['question']}", key=history_key,
                                      help="이전 답변을 다시 볼 수 있습니다. 새 질문은 가장 최근 대화의 조건을 이어받습니다.")
    with st.container(key=f"answer-turn-{number}"):
        render_turn(turns[number], number)
    start_at_question(session_key, number)


if __name__ == "__main__":
    main()
