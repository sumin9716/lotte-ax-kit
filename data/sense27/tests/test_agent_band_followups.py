"""오프라인 발주 판정에서 짧은 한국어 질문이 보낸 도구 인자와 결론을 확인한다."""
import pytest

from sense27 import scenarios
from sense27.agent_app import Conversation


FIRST = "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
CHANGE = "판정 폭을 15%로 바꾸면 지금 발주는?"


def check_judgment(reply, action, band=None):
    calls = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    args = {"lead_months": 2}
    if band is not None:
        args["changes"] = [{"param": "band_pct", "op": "set", "value": band}]
    assert [call["args"] for call in calls] == [args]
    result = calls[0]["result"]
    assert result["decision"]["now"] == action
    assert {round(row["window_index"], 3) for row in result["scenarios"]} == {112.705}
    assert f"**{action}**" in reply["answer"]


def check_range_source(reply):
    call, = reply["trace"]
    assert call["tool"] == "list_scenarios"
    spec = next(p for p in call["result"]["parameters"] if p["param"] == "band_pct")
    lo, hi = spec["range"]
    assert f"{lo}~{hi}" in reply["answer"]


def test_lead_only_then_short_explicit_band():
    chat = Conversation()
    check_judgment(chat.ask("발주시차 2개월"), "앞당김")
    check_judgment(chat.ask("판정 폭 15%면?"), "유지", 15)


def test_bare_width_after_judgment_explains_and_recalculates():
    chat = Conversation()
    chat.ask(FIRST)
    reply = chat.ask("폭을 15로")
    check_judgment(reply, "유지", 15)
    first_line = reply["answer"].splitlines()[0]
    assert "판정 폭을 15%로" in first_line and "다시 계산" in first_line


def test_bare_width_without_context_waits_for_confirmation_then_lead():
    chat = Conversation()
    reply = chat.ask("폭을 15로")
    assert reply["answer"] == "판정 폭을 15%로 바꾸라는 뜻입니까?"
    assert not reply["trace"] and not chat.context.changes
    reply = chat.ask("네")
    assert "발주시차가 필요" in reply["answer"]
    assert not any(t["tool"] == "judge_now" for t in reply["trace"])
    check_judgment(chat.ask("두 달"), "유지", 15)


def test_bare_width_after_an_intervening_question_does_not_use_old_judgment():
    chat = Conversation()
    chat.ask(FIRST)
    chat.ask("반론을 보여 줘")
    assert "뜻입니까?" in chat.ask("폭을 15로")["answer"]
    assert not chat.ask("아니요")["trace"]
    check_judgment(chat.ask(FIRST), "앞당김")


@pytest.mark.parametrize("question", ["리드타임이 2개월이면 지금 앞당겨야 해?", "발주 리드타임이 2개월이면"])
def test_lead_time_in_decision_question(question):
    check_judgment(Conversation().ask(question), "앞당김")


@pytest.mark.parametrize("question", ["반론을 보여 줘", "이 판단이 틀릴 수 있는 이유는?", "반론은?"])
def test_counter_evidence_wording(question):
    reply = Conversation().ask(question)
    call, = reply["trace"]
    assert call["tool"] == "search_evidence" and call["args"]["stance"] == "counter"
    assert [c["id"] for c in call["result"]["cards"][:2]] == ["E-JP-023", "E-JP-024"]
    assert reply["answer"].index("E-JP-023") < reply["answer"].index("E-JP-024")


def test_explicit_band_first_waits_for_lead_and_keeps_change():
    chat = Conversation()
    reply = chat.ask(CHANGE)
    assert "발주시차가 필요" in reply["answer"]
    assert not any(t["tool"] == "judge_now" for t in reply["trace"])
    check_judgment(chat.ask("두 달"), "유지", 15)


def test_band_from_ten_to_fifteen_uses_destination():
    chat = Conversation()
    chat.ask(FIRST)
    check_judgment(chat.ask("판정 폭을 10%에서 15%로 바꾸면 지금 발주는?"), "유지", 15)


def test_lead_and_band_in_one_question_keep_their_own_units():
    reply = Conversation().ask("발주시차 2개월에 판정 폭을 15%로 바꾸면 지금 발주는?")
    check_judgment(reply, "유지", 15)


@pytest.mark.parametrize("question", [
    "판정 폭을 15,000%로 바꾸면 지금 발주는?",
    "판정 폭을 10%에서 15,000%로 바꾸면 지금 발주는?",
    "폭을 15,000으로",
])
def test_grouped_band_rejects_full_value_and_keeps_previous_change(question):
    chat = Conversation()
    chat.ask(FIRST)
    check_judgment(chat.ask("판정 폭 12%면?"), "앞당김", 12)
    reply = chat.ask(question)
    assert reply["answer"] == "입력한 판정 폭 15000%는 허용 범위 5~25%를 벗어났습니다. 범위 안의 판정 폭을 입력해 주십시오."
    check_range_source(reply)
    check_judgment(chat.ask(FIRST), "앞당김", 12)


def test_invalid_bare_band_is_rejected_before_confirmation_or_lead_and_can_recover():
    chat = Conversation()
    reply = chat.ask("폭을 0.15로")
    assert "0.15" in reply["answer"] and "5~25" in reply["answer"] and "입력해 주십시오" in reply["answer"]
    assert "발주시차" not in reply["answer"]
    check_range_source(reply)
    assert not chat.context.changes and chat.context.pending is None and chat.context.band_to_confirm is None
    assert "발주시차가 필요" not in chat.ask("네")["answer"]
    assert "0.15" not in chat.ask("두 달")["answer"]
    check_judgment(chat.ask("발주시차 2개월로 지금 공급 준비를 앞당겨야 하나요?"), "앞당김")
    check_judgment(chat.ask(CHANGE), "유지", 15)


@pytest.mark.parametrize(("amount", "value", "decision"), [
    ("15.5%", 15.5, "유지"), ("15 %", 15, "유지"), ("5%", 5, "앞당김"), ("25%", 25, "유지"),
])
def test_band_accepts_decimal_point_space_and_inclusive_limits(amount, value, decision):
    chat = Conversation()
    chat.ask(FIRST)
    check_judgment(chat.ask(f"판정 폭 {amount}면?"), decision, value)


@pytest.mark.parametrize("question", ["판정 폭 1,5%면?", "판정 폭 15,5%면?", "폭을 1,5%로"])
def test_invalid_grouping_asks_for_decimal_point_without_changing_band(question):
    chat = Conversation()
    chat.ask(FIRST)
    reply = chat.ask(question)
    assert "쉼표" in reply["answer"] and "소수점" in reply["answer"] and not reply["trace"]
    check_judgment(chat.ask(FIRST), "앞당김")


def test_band_precheck_uses_catalog_range_and_distinguishes_clause_comma(monkeypatch):
    doc = scenarios.load()
    doc["parameters"]["band_pct"]["range"] = [5, 14]
    monkeypatch.setattr(scenarios, "load", lambda: doc)
    chat = Conversation()
    reply = chat.ask("판정 폭 15.5%, 선구매 비율 70%로 바꾸면 지금 발주는?")
    assert "5~14" in reply["answer"] and not chat.context.changes
    check_range_source(reply)
    chat.ask("판정 폭 12%, 선구매 비율 70%로 바꾸면 지금 발주는?")
    assert {c["param"]: c["value"] for c in chat.context.changes} == {"band_pct": 12, "payback_ratio": 0.7}


def test_invalid_multiplier_keeps_valid_band_and_pending_judgment():
    chat = Conversation()
    assert "발주시차가 필요" in chat.ask(CHANGE)["answer"]
    reply = chat.ask("판정 폭을 두 배로")
    assert "30" in reply["answer"] and "5~25" in reply["answer"]
    check_judgment(chat.ask("두 달"), "유지", 15)
