"""시연 뒤 질문의 발주시차·판단 이유·재생 범위와 비교 전망의 근거를 확인한다."""
import json
from pathlib import Path

import pytest

from sense27 import agent_views, evidence, tools
from sense27.agent_app import Conversation

ORDER = "발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?"
WIDE = "판정 폭을 15%로 바꾸면 지금 발주는?"


@pytest.mark.parametrize(("question", "months"), [
    ("발주시차를 석 달로 바꾸면요?", 3), ("발주시차를 3개월로 바꾸면?", 3),
    ("발주시차가 3개월이면 어떻게 되나요?", 3), ("시차를 세 달로 늘리면?", 3),
    ("발주시차가 석 달이면요?", 3), ("리드타임이 3개월이면?", 3), ("발주시차를 한 달로 줄이면 지금 발주는?", 1),
])
def test_explicit_lead_followup_keeps_shared_band(question, months):
    chat = Conversation()
    chat.ask(ORDER)
    chat.ask(WIDE)
    call, = [t for t in chat.ask(question)["trace"] if t["tool"] == "judge_now"]
    assert call["args"] == {"lead_months": months, "changes": [{"param": "band_pct", "op": "set", "value": 15}]}


@pytest.mark.parametrize("question", ["왜 유지가 아닌가요?", "왜 앞당김인가요?", "그 판단의 이유는 무엇인가요?",
                                      "어째서요?", "근거가 뭐예요?", "왜 지금 발주를 앞당겨야 하나요?"])
def test_why_uses_last_judgment_conditions(question):
    chat = Conversation()
    chat.ask("2026년 3월 실적 기준, 발주시차 두 달이면 발주 판정은?")
    reply = chat.ask(question)
    call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert call["args"]["lead_months"] == 2
    assert call["result"]["as_of"]["production"] == ("2026-09" if "지금" in question else "2026-03")
    assert reply["answer"].startswith(agent_views.judgment_reason(call["result"]))
    assert "| 시나리오 | 평균지수 |" in reply["answer"]


@pytest.mark.parametrize("question", ["이 판정을 얼마나 믿을 수 있나요?", "이 판정이 과거에도 맞았나요?",
                                      "정확한가요?", "맞았나요?", "검증했나요?", "이 판단의 신뢰도는 어느 정도인가요?"])
def test_confidence_replays_observations_available_at_that_cutoff(question):
    chat = Conversation()
    chat.ask("2026년 3월 실적 기준, 발주시차 두 달, 판정 폭 15%면 발주 판정은?")
    reply = chat.ask(question)
    call, = [t for t in reply["trace"] if t["tool"] == "judge_replay"]
    assert call["args"] == {"start": "2026-01", "end": "2026-03", "lead_months": 2}
    assert all(s["as_of"] in reply["answer"] for s in call["result"]["steps"])
    assert "기본 판정 폭" in reply["answer"] and "적중률" in reply["answer"]


@pytest.mark.parametrize(("question", "ids"), [
    ("대당 ABS는 몇 kg인가요?", ["E-JP-306"]),
    ("한국의 대일 ABS 수출은 올해 어땠나요?", ["E-JP-305", "E-JP-309", "E-JP-307"]),
    ("2026회계연도 상반기 국내 출하는?", ["E-JP-308"]),
])
def test_public_quantity_questions_use_selected_cards(question, ids):
    chat = Conversation()
    reply = chat.ask(question)
    call, = reply["trace"]
    assert (call["tool"], call["args"]) == ("get_evidence", {"ids": ids})
    cards = call["result"]["cards"]
    assert [card["id"] for card in cards] == ids
    catalog = {card["id"]: card for card in evidence.load_evidence()}
    if all(card.get("error") for card in cards):
        assert "자료를 확인할 수 없습니다" in reply["answer"] or "저장 근거가 없습니다" in reply["answer"]
    for card in cards:
        if card["id"] in catalog:
            assert card == catalog[card["id"]]
            assert card["claim_ko"] in reply["answer"] and card["url"] in reply["answer"]
        else:
            assert card.get("error")
    if ids == ["E-JP-308"] and ids[0] in catalog:
        card = catalog[ids[0]]
        assert f"{card['period']}의 국내향 출하는 {card['value']:,}대" in reply["answer"]
    if "kg" in question:
        assert "기본값이 없습니다" in reply["answer"] and chat.context.kg is None
        next_reply = chat.ask("발주시차 두 달이면 몇 톤인가요?")
        assert chat.context.kg is None and "대당 ABS 사용량" in next_reply["answer"]
        assert not any(t["tool"] == "run_forecast" for t in next_reply["trace"])


@pytest.mark.parametrize(("question", "tool"), [
    ("왜 출하가 늘었나요?", "observed_signals"),
    ("재고는 왜 축소됐나요?", "search_evidence"),
    ("왜 수요 유지 시나리오인가요?", "run_forecast"),
    ("수요 유지 시나리오의 전망은 정확한가요?", "get_evidence"),
])
def test_market_and_forecast_questions_after_an_order_keep_their_subject(question, tool):
    chat = Conversation()
    chat.ask(ORDER)
    reply = chat.ask(question)
    names = [call["tool"] for call in reply["trace"]]
    assert tool in names
    assert "judge_now" not in names and "judge_replay" not in names
