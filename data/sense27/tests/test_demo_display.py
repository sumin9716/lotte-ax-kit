"""오프라인 화면의 대화, 수치 표시와 근거 링크를 검사한다."""
import json
import re
from pathlib import Path
from urllib.parse import unquote

from sense27 import agent_views, evidence, tools
from sense27.agent_app import Conversation
from sense27.judgment_comparison import judgment_comparison


APP = Path(__file__).resolve().parents[1] / "ui" / "app.py"
QUESTIONS = (
    "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?",
    "판정 폭을 15%로 바꾸면 지금 발주는?",
    "반대 근거를 보여 주세요.",
)


def ask(app, question):
    app.chat_input[0].set_value(question).run()
    assert not app.exception and not app.error
    return app.chat_message[-1]


def check_display_ranges(message):
    for element in [*message.markdown, *message.caption]:
        assert not re.search(r"(?<!\\)(?:\\\\)*~", element.value), element.value


def test_sidebar_answers_use_literal_ranges(japan_app):
    app = japan_app
    for label in ("최근 시장 신호", "시나리오별 생산 전망", "ABS 공급 준비 시점", "반대 근거"):
        next(b for b in app.sidebar.button if b.label == label).click().run()
        assert not app.exception and not app.error
        message = app.chat_message[-1]
        check_display_ranges(message)
        if label == "최근 시장 신호":
            for span in (r"2026-07\~2026-09", r"87.8\~122.0", r"2026-01\~2026-09"):
                assert span in message.markdown[0].value


def test_presentation_qa_answers_use_literal_ranges(japan_app):
    doc = (APP.parents[1] / "docs/05_시연_발표.md").read_text(encoding="utf-8")
    section = doc.split("\n## 2. ", 1)[1].split("\n## ", 1)[0]
    rows = [row.split("|")[1:3] for row in section.splitlines() if row.startswith("| ")][1:]
    assert rows
    app = japan_app
    for order, question in rows:
        if order.strip() == "4":
            next(b for b in app.sidebar.button if b.label == "새 대화").click().run()
        for turn in question.strip().split(" → "):
            check_display_ranges(ask(app, turn))


def test_two_generated_ranges_in_one_paragraph_are_escaped_once(monkeypatch, japan_app):
    monkeypatch.setattr(agent_views, "observed", lambda _: r"범위 1~2, 3~4와 이미 표시한 5\~6, 역슬래시 \\~.")
    msg = ask(japan_app, "최근 시장 상태는?")
    assert msg.markdown[0].value.startswith(r"범위 1\~2, 3\~4와 이미 표시한 5\~6, 역슬래시 \\\~.")
    check_display_ranges(msg)


def test_all_evidence_cards_have_literal_ranges_in_answer_and_sources(japan_app):
    cards = evidence.load_evidence()
    app = japan_app
    msg = ask(app, " ".join(card["id"] for card in cards))
    text = msg.markdown[0].value
    panel = next(e for e in msg.expander if "출처" in e.label)
    answer_text = re.sub(r"\\(.)", r"\1", text)
    source_text = re.sub(r"\\(.)", r"\1", "\n".join(m.value for m in panel.markdown))
    for card in cards:
        assert card["id"] in text
        assert any(card["id"] in caption.value for caption in panel.caption)
        assert card["claim_ko"] in answer_text
        assert card["claim_ko"] in source_text
    check_display_ranges(msg)


def test_card_markdown_symbols_are_literal_and_source_link_survives(monkeypatch, japan_app):
    cards = evidence.load_evidence()
    card = next(c for c in cards if c["id"] == "E-JP-304")
    raw = "가격 $10$ *중요* 기준_A ~ B"
    literal = r"가격 \$10\$ \*중요\* 기준\_A \~ B"
    for field, label in (("claim_ko", "주장"), ("period", "기간"), ("notes", "해설"),
                         ("source_title", "제목"), ("publisher", "발행처")):
        card[field] = f"{label} {raw}"
    card["url"] = "https://example.org/~source/a_b?x=1&y=2"
    monkeypatch.setattr(evidence, "load_evidence", lambda: cards)
    msg = ask(japan_app, "다이킨도 2027년 반동을 예상하나요?")
    answer = msg.markdown[0].value
    assert "주장 " + literal in answer and "해설 " + literal in answer
    assert "발행처 " + literal in answer
    panel = next(e for e in msg.expander if "출처" in e.label)
    assert any("주장 " + literal in m.value for m in panel.markdown)
    for label in ("기간", "제목", "발행처"):
        assert any(f"{label} {literal}" in c.value for c in panel.caption)
    targets = re.findall(r"\[원문\]\(<([^>]+)>\)", answer)
    assert card["url"] in [unquote(target) for target in targets]
    assert any(f"(<{card['url'].replace('~', '%7E')}>)" in c.value for c in panel.caption)
    check_display_ranges(msg)


def test_demo_preview_history_sidebar_and_reset(japan_app):
    app = japan_app
    for question, decision, rule in zip(QUESTIONS[:2], ("앞당김", "유지"),
                                        ("판정 폭 10%, 110 이상이면 앞당김", "판정 폭 15%, 115 이상이면 앞당김")):
        msg = ask(app, question)
        text = msg.markdown[0].value
        assert f"**{decision}**" in text.splitlines()[0] and "**112.7**" in text.splitlines()[0]
        assert rule in text.splitlines()[0]
        assert ("사용자 가정" in text) == (question == QUESTIONS[1])
        assert text.count("| 112.7 |") == 4 and "반올림 전" in text
        assert "반대 근거" not in text and all(not e.proto.expanded for e in msg.expander)
        assert not any(widget.label == "확인할 반대 근거" for widget in msg.selectbox)
        panel = next(e for e in msg.expander if "출처" in e.label)
        details = panel.markdown[0].value
        assert "발주시차를 적용한 세 달의 평균 생산지수로 판단하면 모든 시나리오의 발주 판정이 같습니다." in details
        assert "가리켜요." not in details
        assert ("사용자가 지정한 판정 폭(%)을 적용한 결과입니다." in details) == (question == QUESTIONS[1])
        calls = [json.loads(e.value) if isinstance(e.value, str) else e.value for e in msg.json]
        raw = next(c["출력"] for c in calls if c["도구"] == "judge_now")
        assert raw["decision"]["basis"].endswith("같은 판정을 가리켜요.")
        assert raw["notes"][-1] in [m.value for m in panel.markdown]
        for frame in msg.dataframe:
            assert "판정 구간 지수" not in frame.value.columns
            assert not frame.value.isna().any().any()
    next(b for b in app.button if b.label == "반대 근거").click().run()
    assert not app.exception
    msg = app.chat_message[-1]
    assert re.findall(r"E-JP-\d+", msg.markdown[0].value) == ["E-JP-023", "E-JP-024"]
    assert msg.markdown[0].value.count("[원문](") == 2
    assert any(header.value == "반대 근거 살펴보기" for header in msg.subheader)
    picker = next(widget for widget in msg.selectbox if widget.label == "확인할 반대 근거")
    assert picker.value is None
    outputs = [json.loads(element.value) if isinstance(element.value, str) else element.value for element in msg.json]
    returned = next(record["출력"]["cards"] for record in outputs if record["도구"] == "search_evidence")
    assert all(card["stance"] == "counter" for card in returned)
    assert [re.match(r"E-[A-Z]+-\d+", label)[0] for label in picker.options] == [card["id"] for card in returned]
    selected = returned[2]
    picker.set_value(selected["id"]).run()
    assert not app.exception
    msg = app.chat_message[-1]
    assert any(selected["claim_ko"] in re.sub(r"\\(.)", r"\1", m.value) for m in msg.markdown)
    assert any(selected["period"] in re.sub(r"\\(.)", r"\1", c.value) for c in msg.caption)
    sources = [c.value for c in msg.caption if c.value.startswith(selected["id"])]
    assert len(sources) == 1 and selected["publisher"] in sources[0] and selected["url"] in unquote(sources[0])
    assert len(app.chat_message) == 2
    history = next(w for w in app.sidebar.selectbox if w.label == "대화 기록")
    history.set_value(0).run()
    assert "**앞당김**" in app.chat_message[-1].markdown[0].value
    msg = ask(app, "판정 폭 15%면?")
    assert "**유지**" in msg.markdown[0].value
    next(b for b in app.button if b.label == "새 대화").click().run()
    assert not app.chat_message
    msg = ask(app, "지금 공급 준비를 앞당겨야 하나요?")
    assert "발주시차가 필요" in msg.markdown[0].value


def test_index_display_keeps_decision_when_rounding_meets_threshold():
    result = tools.judge_now(lead_months=2)
    for row in result["scenarios"]:
        row.update(window_index=109.96, action_now="유지", reduce_order_from=None)
    result["decision"]["now"] = "유지"
    body = agent_views.judge(result)
    assert body.count("| 110.0 | 유지 | 계산 기간에 없음 |") == len(result["scenarios"])
    assert "반올림 전" in body
    assert result["scenarios"][0]["window_index"] == 109.96


def test_claude_counter_evidence_keeps_additional_tool_output_in_details(japan_app, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    client = Mock()
    request = SimpleNamespace(type="tool_use", name="list_scenarios", input={}, id="extra-scenarios")
    client.messages.create.side_effect = [
        SimpleNamespace(model="served-opus", stop_reason="tool_use", content=[request]),
        SimpleNamespace(model="served-opus", stop_reason="end_turn", content=[]),
    ]
    monkeypatch.setattr("anthropic.Anthropic", Mock(return_value=client))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-only-placeholder")
    app = japan_app
    app.selectbox(key="sense27_response_mode").set_value("Claude").run()
    message = ask(app, QUESTIONS[2])
    calls = [json.loads(node.value) if isinstance(node.value, str) else node.value for node in message.json]
    assert [call["도구"] for call in calls] == ["search_evidence", "list_scenarios"]
    cards, catalog = calls[0]["출력"]["cards"], calls[1]["출력"]
    assert re.findall(r"E-[A-Z]+-\d+", message.markdown[0].value) == [card["id"] for card in cards[:2]]
    assert catalog["scenarios"][0]["label"] not in message.markdown[0].value
    picker = next(widget for widget in message.selectbox if widget.label == "확인할 반대 근거")
    extra = next(panel for panel in message.expander if panel.label == "추가 조회 결과와 출처")
    assert not extra.proto.expanded
    assert list(message).index(picker) < list(message).index(extra)
    assert agent_views.render("list_scenarios", catalog) == extra.markdown[0].value.replace(r"\~", "~")
    assert any("Claude API" in caption.value and "served-opus" in caption.value for caption in message.caption)

    chosen = cards[2]
    picker.set_value(chosen["id"]).run()
    # 규칙이 이미 답한 질문은 Claude 왕복 한 번으로 끝난다. 카드를 골라도 호출 수는 그대로다.
    assert not app.exception and client.messages.create.call_count == 1
    source = next(c.value for c in app.chat_message[-1].caption if c.value.startswith(chosen["id"]))
    assert chosen["publisher"] in source and chosen["url"] in unquote(source)


def test_followup_comparison_matches_both_decisions_and_history(japan_app):
    app = japan_app
    columns = ["항목", "직전 판정", "이번 판정"]

    def comparison_tables(message):
        return [frame.value for frame in message.dataframe if frame.value.columns.tolist() == columns]

    first = ask(app, QUESTIONS[0])
    assert not comparison_tables(first)
    second = ask(app, QUESTIONS[1])
    table, = comparison_tables(second)
    assert any(header.value == "직전 판정과 비교" for header in second.subheader)
    values = table.set_index("항목")
    assert values.loc["판정 폭"].tolist() == ["10%", "15%"]
    assert [float(value) for value in values.loc["앞당김 기준선"]] == [110, 115]
    assert [float(value) for value in values.loc["3개월 평균 생산지수"]] == [112.7, 112.7]
    assert values.loc["ABS 공급 준비"].tolist() == ["앞당김", "유지"]

    assert not comparison_tables(ask(app, QUESTIONS[2]))
    history = next(widget for widget in app.sidebar.selectbox if widget.label == "대화 기록")
    history.set_value(0).run()
    assert not comparison_tables(app.chat_message[-1])
    next(widget for widget in app.sidebar.selectbox if widget.label == "대화 기록").set_value(1).run()
    restored, = comparison_tables(app.chat_message[-1])
    assert restored.equals(table)


def test_comparison_stops_at_an_incompatible_snapshot_and_skips_evidence_turn():
    conversation = Conversation()

    def turn(question):
        return {"question": question, "reply": conversation.ask(question)}

    first = turn(QUESTIONS[0])
    evidence_turn = turn(QUESTIONS[2])
    changed = turn(QUESTIONS[1])
    evidence_turn["reply"]["trace"].append(first["reply"]["trace"][0])
    assert judgment_comparison([first, evidence_turn], 1) is None
    assert judgment_comparison([first, evidence_turn, changed], 2)["previous_number"] == 0
    assert judgment_comparison([first, changed, changed], 2) is None
    historical = turn("2026년 5월 실적 기준으로 발주시차 2개월이면 지금 발주 판정은?")
    historical_ask = next(call for call in historical["reply"]["trace"] if call["tool"] == "judge_now")
    assert historical_ask["result"]["as_of"]["production"] == "2026-05"
    assert judgment_comparison([first, historical, changed], 2) is None


def test_lead_change_compares_matching_scenario_ids_in_different_order():
    complete = [tools.judge_now(lead_months=lead) for lead in (3, 2)]
    previous, current = complete
    current["scenarios"].reverse()
    turns = [{"reply": {"trace": [{"tool": "judge_now", "args": {"lead_months": result["lead_months"]},
                                   "result": result}]}} for result in complete]
    comparison = judgment_comparison(turns, 1)
    rows = {row["항목"]: (row["직전 판정"], row["이번 판정"]) for row in comparison["rows"]}
    assert rows["발주시차"] == ("3개월", "2개월")
    periods = rows["대상 생산 기간"]
    assert "2027-02" in periods[0] and "2027-04" in periods[0]
    assert "2027-01" in periods[1] and "2027-03" in periods[1]
    prior_indices = {s["id"]: s["window_index"] for s in previous["scenarios"]}
    for scenario in current["scenarios"]:
        assert rows[f"3개월 평균 생산지수 · {scenario['label']}"] == (
            f"{prior_indices[scenario['id']]:.1f}", f"{scenario['window_index']:.1f}",
        )
    current["scenarios"].pop()
    assert judgment_comparison(turns, 1) is None


def test_tonnage_questions_show_readable_scenario_ranges_and_month_header(japan_app):
    app = japan_app
    choice = ask(app, "대당 3kg, 발주시차 두 달로 계산해 주세요").markdown[0].value
    assert "A_demand_holds" not in choice and "remaining_excess_rate" not in choice
    assert "기본값" in choice and r"허용 범위 0.0\~1.0" in choice
    assert "허용 범위 2027-04부터 2027-12까지" in choice
    result = ask(app, "수요 유지").markdown[0].value
    assert "| 기준월 | 해당 월 일본 생산(대) | 생산지수 | 발주월 ABS 지수 | 발주월 ABS(톤) |" in result


def test_followups_show_one_table_and_keep_evidence_collapsed(japan_app):
    app = japan_app
    ask(app, QUESTIONS[0])
    for question, first_line, table, row in [
        ("축소는 언제부터?", "2027-03", "| 시나리오 | 축소 시작 발주월 |", "| 4월부터 빠른 반동 | 2027-03 |"),
        ("어느 시나리오가 맞나요?", "구분할 수 없", "| 가정 | 현재 판별 상태 |", "| 반동이 시작되는 달 | 구분 불가 | 2027-06 |"),
    ]:
        msg = ask(app, question)
        body = msg.markdown[0].value
        assert first_line in body.splitlines()[0]
        assert table in body and row in body and body.count("\n|---") == 1
        assert "2027-06" in body and "반대 근거" not in body
        assert len(app.chat_message) == 2 and all(not panel.proto.expanded for panel in msg.expander)
        evidence = next(panel for panel in msg.expander if "출처" in panel.label)
        assert any("E-JP-" in caption.value for caption in evidence.caption)


def test_demo_reduction_after_evidence_and_after_new_chat(japan_app):
    app = japan_app
    for question in QUESTIONS:
        ask(app, question)
    answer = ask(app, "그럼 언제부터 줄여야 하나요?")
    assert "도구 호출 3회" in [panel.label for panel in answer.expander]
    text = answer.markdown[0].value
    assert text.count("| 계산 기간에 없음 |") == 4 and "사용자가 변경한 판정 폭" in text
    assert "2028-03" in text and "2027-11" in text
    next(b for b in app.sidebar.button if b.label == "새 대화").click().run()
    assert "발주시차가 필요" in ask(app, "그럼 언제부터 줄여야 하나요?").markdown[0].value
    text = ask(app, "두 달").markdown[0].value
    assert "| 4월부터 빠른 반동 | 2027-03 |" in text and "사용자가 변경한 판정 폭" not in text


def test_start_at_question_on_input_preset_history_and_reset(japan_app):
    app = japan_app

    def scroll_scripts():
        bodies = [e.proto.body for e in app.get("html")] + [e.proto.srcdoc for e in app.get("iframe")]
        return [body for body in bodies if "data-answer-view" in body]

    mode = app.chat_input[0].proto
    if hasattr(mode, "is_auto_positioned_at_bottom"):
        assert not mode.is_auto_positioned_at_bottom
    assert not scroll_scripts()
    ask(app, "이 전망의 과거 정확도는 어느 정도예요?")
    typed, = scroll_scripts()
    next(b for b in app.button if b.label == "시나리오별 생산 전망").click().run()
    preset, = scroll_scripts()
    history = next(w for w in app.sidebar.selectbox if w.label == "대화 기록")
    history.set_value(0).run()
    previous, = scroll_scripts()
    assert len({typed, preset, previous}) == 3
    assert "과거 정확도" in app.chat_message[0].markdown[0].value
    app.run()
    assert not scroll_scripts()   # 같은 답변에서 다른 위젯이 갱신되어도 읽던 위치를 유지한다.
    next(b for b in app.button if b.label == "새 대화").click().run()
    assert not app.chat_message and not scroll_scripts()
    ask(app, "파나소닉 광저우의 구매 창구는 어디인가요?")
    assert len(scroll_scripts()) == 1


def test_annual_indices_and_signed_change_on_screen_match_raw_tools(japan_app):
    app = japan_app
    msg = ask(app, "2027년 일본 내 생산은 어떻게 될까요?")
    for row in tools.compare_scenarios()["scenarios"]:
        assert f"| {row['label']} | {row['year_total_index']:.2f} |" in msg.markdown[0].value
    msg = ask(app, "빠른 반동 시나리오의 반동이 4월에서 7월로 늦어지면?")
    calls = [json.loads(e.value) if isinstance(e.value, str) else e.value for e in msg.json]
    call = next(c for c in calls if c["도구"] == "what_if")
    raw = tools.what_if(**call["입력"])
    assert call["출력"] == raw
    first = msg.markdown[0].value.split("\n\n")[0]
    assert "4월에서 7월로 늦추면" in first and "미검증 가정" in first
    assert f"{raw['before']['year_total']['index']:.2f}에서 {raw['after']['year_total']['index']:.2f}으로 바뀌고" in first
    assert f"{raw['delta']['year_total_pct']:+.2f}% 늘어납니다" in first


def test_single_and_annual_forecasts_keep_two_decimals_even_for_whole_indices():
    result = tools.run_forecast("B_fast_from_april")
    result["year_total"]["index"] = 100.0
    assert "100.00" in agent_views.forecast(result).splitlines()[0]
    assert "| 100.00 |" in agent_views.annual_units([result])
    cut = tools.what_if("B_fast_from_april", [{"param": "payback_ratio", "op": "set", "value": 1}])
    pct = cut["delta"]["year_total_pct"]
    assert pct < 0 and f"줄어듭니다({pct:+.2f}%)" in agent_views.render("what_if", cut).split("\n\n")[0]


def test_multiple_changed_assumptions_and_unchanged_production():
    changed = tools.what_if("B_fast_from_april", [
        {"param": "rebound_start", "op": "set", "value": "2027-07"},
        {"param": "payback_ratio", "op": "set", "value": 0.9},
    ])
    summary, items = agent_views.what_if(changed).split("\n\n")
    assert "미검증 가정" in summary and f"{changed['delta']['year_total_pct']:+.2f}% 늘어납니다" in summary
    assert items.splitlines() == ["- 반동이 시작되는 달 · 2027년 4월 → 7월", "- 초과분 중 선구매 비율 · 70% → 90%"]
    earlier = tools.what_if("C_late_and_long", [{"param": "rebound_start", "op": "set", "value": "2027-04"}])
    assert "7월에서 4월로 앞당기면" in agent_views.what_if(earlier)
    unchanged = tools.what_if("B_fast_from_april", [{"param": "band_pct", "op": "set", "value": 15}])
    text = agent_views.what_if(unchanged)
    assert "10%에서 15%로 바꾸면" in text and "그대로입니다(변화율 0.00%)" in text


def test_different_scenario_bands_are_shown_in_rows():
    result = tools.judge_now(lead_months=2)
    for row, band, threshold in zip(result["scenarios"], (8, 12, 8, 12), (108, 112, 108, 112)):
        row.update(band_pct=band, advance_threshold=threshold)
    body = agent_views.judge_overview(result)
    assert "판정 폭" not in body.splitlines()[0]
    assert "| 판정 폭 | 앞당김 기준선 |" in body
    for row in result["scenarios"]:
        line = next(line for line in body.splitlines() if line.startswith(f"| {row['label']} |"))
        assert f"| {row['band_pct']}% | {row['advance_threshold']} |" in line


def test_band_change_uses_destination_and_preserves_lead():
    chat = Conversation()
    chat.ask(QUESTIONS[0])
    for question, value, decision in (
        ("판정 폭을 10%에서 15%로 바꾸면 지금 발주는?", 15, "유지"),
        ("판정 폭을 15%에서 10%로 바꾸면?", 10, "앞당김"),
    ):
        reply = chat.ask(question)
        call = next(t for t in reply["trace"] if t["tool"] == "judge_now")
        assert call["args"] == {"lead_months": 2, "changes": [{"param": "band_pct", "op": "set", "value": value}]}
        assert call["result"]["decision"]["now"] == decision
