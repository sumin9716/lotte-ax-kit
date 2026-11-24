"""오프라인 발주 판정에서 짧은 한국어 질문이 보낸 도구 인자와 결론을 확인한다."""
import pytest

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
    assert reply["answer"] == "판정 폭을 15%로 바꾸라는 뜻인가요?"
    assert not reply["trace"] and not chat.context.changes
    reply = chat.ask("네")
    assert "발주시차가 필요" in reply["answer"]
    assert not any(t["tool"] == "judge_now" for t in reply["trace"])
    check_judgment(chat.ask("두 달"), "유지", 15)


def test_bare_width_after_an_intervening_question_does_not_use_old_judgment():
    chat = Conversation()
    chat.ask(FIRST)
    chat.ask("반론을 보여 줘")
    assert "뜻인가요?" in chat.ask("폭을 15로")["answer"]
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
