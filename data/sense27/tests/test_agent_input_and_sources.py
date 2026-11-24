"""발주시차·판정 폭의 재입력, 주제와 수치의 근거 검색, 표의 자릿수를 확인한다."""
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from sense27 import agent_views, evidence, tools
from sense27.agent_app import Conversation
from sense27.agent_conditions import Context, inputs


@pytest.mark.parametrize("prior", [False, True], ids=["fresh", "after_two_months"])
@pytest.mark.parametrize(("word", "months"), [
    ("한", 1), ("두", 2), ("세", 3), ("석", 3), ("네", 4), ("넉", 4), ("다섯", 5), ("여섯", 6),
    ("2", 2), ("3", 3),
])
@pytest.mark.parametrize("unit", ["달", "개월"])
def test_explicit_lead_replaces_previous_value_or_reports_range(prior, word, months, unit):
    chat = Conversation()
    if prior:
        chat.ask("발주시차 두 달")
    space = "" if word.isdigit() and unit == "달" else " "
    question = f"발주시차가 {word}{space}{unit}이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
    reply = chat.ask(question)
    judgments = [call for call in reply["trace"] if call["tool"] == "judge_now"]
    if months <= 3:
        assert [call["args"] for call in judgments] == [{"lead_months": months}]
        if months == 3:
            assert {s["action_now"] for s in judgments[0]["result"]["scenarios"]} == {"유지"}
        assert f"발주시차 {months}개월" in reply["answer"]
    else:
        parsed = Context()
        inputs(question, parsed)
        assert parsed.lead == months and not judgments
        assert "입력 범위" in reply["answer"] and "0~3" in reply["answer"]


@pytest.mark.parametrize("prior", [False, True])
@pytest.mark.parametrize("question", [
    "발주시차가 꽤 길면", "시차를 보름으로 바꾸면 지금 발주는?",
    "발주시차 1.5개월이면 지금 발주는?", "시차가 한 달 반이면 지금 발주는?", "시차 보름, 지금 발주는?",
])
def test_unreadable_lead_asks_then_accepts_replacement(prior, question):
    chat = Conversation()
    if prior:
        chat.ask("발주시차 두 달")
    reply = chat.ask(question)
    assert "읽지 못" in reply["answer"] and "몇 달" in reply["answer"] and not reply["trace"]
    reply = chat.ask("석 달")
    call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert call["args"] == {"lead_months": 3} and call["result"]["decision"]["now"] == "유지"


def test_lead_replacement_and_explicit_reuse():
    chat = Conversation()
    chat.ask("발주시차 두 달")
    reply = chat.ask("시차를 석 달로")
    assert "발주시차 3개월" in reply["answer"]
    reply = chat.ask("같은 시차로 판정 폭을 15%로 바꾸면 지금 발주는?")
    call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert call["args"] == {"lead_months": 3, "changes": [{"param": "band_pct", "op": "set", "value": 15}]}
    reply = chat.ask("시차를 석 달에서 두 달로 바꾸면 지금 발주는?")
    assert "발주시차 2개월" in reply["answer"]


@pytest.mark.parametrize(("question", "months"), [
    ("한 달이라면 발주 판정은?", 1), ("두 개월로 하면 지금 발주는?", 2),
    ("세 달로 바꾸면 발주는?", 3), ("석 달이면 지금 발주는?", 3),
    ("3개월이면 지금 발주는?", 3), ("석 달이면요?", 3), ("그럼, 석 달이면요?", 3),
    ("지금 일본향 ABS 발주는 3달로 바꾸면?", 3),
    ("지금 발주는 0 개월이라면?", 0), ("네 달로 바꾸면요?", 4),
    ("넉 달이면 지금 발주는?", 4), ("다섯 개월이면 지금 발주는?", 5),
    ("여섯 달로 하면 지금 판정은?", 6), ("1,000개월이면 지금 발주는?", 1000),
])
def test_duration_after_judgment_replaces_lead_or_reports_range(question, months):
    chat = Conversation()
    chat.ask("발주시차 두 달")
    reply = chat.ask(question)
    calls = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    if months > 3:
        assert [t["tool"] for t in reply["trace"]] == ["list_scenarios"]
        assert "입력 범위는 0~3" in reply["answer"] and chat.context.lead == 2
    else:
        call, = calls
        assert call["args"] == {"lead_months": months}
        assert f"발주시차 {months}개월" in reply["answer"].splitlines()[0]
        if months == 3:
            assert {s["action_now"] for s in call["result"]["scenarios"]} == {"유지"}


def test_duration_in_separate_clause_with_band_change():
    chat = Conversation()
    chat.ask("발주시차 두 달")
    reply = chat.ask("판정 폭은 15%로 바꾸고, 석 달이면 지금 발주는?")
    call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert call["args"] == {"lead_months": 3, "changes": [{"param": "band_pct", "op": "set", "value": 15}]}


@pytest.mark.parametrize("question", ["석 달이면 지금 발주는?", "석 달이면요?", "넉 달이라면 지금 발주는?"])
def test_duration_without_prior_judgment_asks_for_lead(question):
    chat = Conversation()
    reply = chat.ask(question)
    assert "소재 발주시차가 필요" in reply["answer"]
    assert not reply["trace"] and chat.context.lead is None
    reply = chat.ask("두 달")
    call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert call["args"] == {"lead_months": 2}


@pytest.mark.parametrize(("answer", "lead"), [("네", 3), ("아니요", 2)])
def test_ambiguous_duration_waits_for_confirmation(answer, lead):
    chat = Conversation()
    chat.ask("발주시차 두 달")
    chat.ask("판정 폭 15%면?")
    reply = chat.ask("3개월로 보면?")
    assert reply["answer"] == "발주시차를 3개월로 바꾸시겠습니까?"
    assert not reply["trace"] and chat.context.lead == 2
    reply = chat.ask(answer)
    assert chat.context.lead == lead and chat.context.lead_to_confirm is None
    if answer == "네":
        call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
        assert call["args"] == {"lead_months": 3, "changes": [{"param": "band_pct", "op": "set", "value": 15}]}
    else:
        assert not reply["trace"]


@pytest.mark.parametrize(("question", "months"), [
    ("반납 기간이 36개월이면?", 36), ("반동이 12개월에 걸쳐 나타나면?", 12),
])
def test_payback_duration_uses_its_own_assumption(question, months):
    chat = Conversation()
    chat.ask("발주시차 두 달")
    reply = chat.ask(question)
    forecasts = [t for t in reply["trace"] if t["tool"] == "what_if"]
    assert forecasts and all(t["args"]["lead_months"] == 2 for t in forecasts)
    assert all(t["args"]["changes"] == [{"param": "payback_months", "op": "set", "value": months}] for t in forecasts)
    assert chat.context.lead == 2 and all(t["tool"] != "judge_now" for t in reply["trace"])


@pytest.mark.parametrize("question", [
    "3개월 뒤 생산은?", "최근 3개월 신호는?", "1~3개월 뒤 오차는?",
    "5월부터 7월까지", "5월부터 7월까지 재생해 주세요",
])
def test_horizons_and_replay_ranges_do_not_change_lead(question):
    chat = Conversation()
    chat.ask("발주시차 두 달")
    reply = chat.ask(question)
    assert chat.context.lead == 2 and "바꾸시겠습니까" not in reply["answer"]
    assert all(t["tool"] != "judge_now" for t in reply["trace"])
    if "재생" in question:
        call, = [t for t in reply["trace"] if t["tool"] == "judge_replay"]
        assert call["args"] == {"start": "2026-05", "end": "2026-07", "lead_months": 2}


def test_unreadable_band_asks_for_numeric_width_without_applying_old_width():
    chat = Conversation()
    chat.ask("발주시차 두 달")
    chat.ask("판정 폭 12%면?")
    reply = chat.ask("판정 폭을 넉넉하게 바꾸면")
    assert "판정 폭" in reply["answer"] and "숫자" in reply["answer"] and not reply["trace"]
    assert chat.context.changes[0]["value"] == 12
    reply = chat.ask("15%")
    call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert call["args"] == {"lead_months": 2, "changes": [{"param": "band_pct", "op": "set", "value": 15}]}


@pytest.mark.parametrize(("question", "topic", "card_id"), [
    ("초과분 근거", "초과분", "E-JP-008"),
    ("판매 초과율 근거", "판매 초과율", "E-JP-009"),
    ("일본 내 생산 몫 근거", "일본 내 생산 몫", "E-JP-008"),
    ("14.5%는 어디서 나온 값인가요?", "14.5%", "E-JP-008"),
    ("43%의 근거는?", "43%", "E-JP-009"),
    ("왜 43%인가요?", "43%", "E-JP-009"),
])
def test_topic_and_numeric_evidence(question, topic, card_id):
    reply = Conversation().ask(question)
    call, = reply["trace"]
    assert call["tool"] == "search_evidence" and topic in call["args"]["query"]
    assert call["cited_ids"] == [card_id]
    assert re.findall(r"\[(E-[A-Z]+-\d+)\]", reply["answer"]) == [card_id]
    card, = evidence.get_evidence([card_id])
    assert card["claim_ko"] in reply["answer"]


@pytest.mark.parametrize("percentage", ["114.5%", "-43%", "−43%"])
def test_no_unrelated_card_for_empty_or_unmatched_topic(percentage):
    chat = Conversation()
    assert not chat.ask("근거는?")["trace"]
    reply = chat.ask(f"{percentage}의 근거는?")
    assert "해당하는 저장 근거가 없습니다" in reply["answer"] and not reply["trace"][0]["cited_ids"]


def test_only_matching_sources_appear_in_the_expander():
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "ui" / "app.py")).run()
    app.chat_input[0].set_value("일본 내 생산 몫 근거").run()
    assert not app.exception
    panel = next(e for e in app.chat_message[-1].expander if "출처" in e.label)
    assert [c.value.split()[0] for c in panel.caption if c.value.startswith("E-")] == ["E-JP-008"]


def test_threshold_formats_tool_value_without_recalculating_decision():
    result = tools.judge_now(lead_months=2, changes=[{"param": "band_pct", "op": "set", "value": 12.71}])
    # S2의 기준선 필드를 아직 합치지 않은 S4 작업 폴더에서도 표시 경로를 시험한다.
    for row in result["scenarios"]:
        row.setdefault("band_pct", 12.71)
        row.setdefault("advance_threshold", 112.71000000000001)
    text = agent_views.judge_overview(result)
    assert "판정 폭 12.71%, 112.71 이상" in text and "**유지**" in text
    result["scenarios"][0]["advance_threshold"] = 113.11000000000001
    assert "| 12.71% | 113.11 |" in agent_views.judge_overview(result)


def test_monthly_forecast_formats_each_column_from_raw_values():
    chat = Conversation()
    chat.ask("대당 3kg, 발주시차 두 달로 계산해 주세요")
    reply = chat.ask("수요 유지")
    raw, = [c["result"] for c in reply["trace"] if c["tool"] == "run_forecast"]
    rows = [line for line in reply["answer"].splitlines() if re.match(r"\| \d{4}-\d{2} \|", line)]
    assert len(rows) == len(raw["months"])
    for i, row in enumerate(rows):
        assert [v.strip() for v in row.strip("|").split("|")] == [
            raw["months"][i], f"{raw['production'][i]:,.0f}", f"{raw['index'][i]:,.1f}",
            f"{raw['abs_index'][i]:,.1f}", f"{raw['abs_tonnes'][i]:,.2f}",
        ]
