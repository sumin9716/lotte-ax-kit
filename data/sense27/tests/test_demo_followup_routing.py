"""시연 뒤 질문의 발주시차·판단 이유·재생 범위와 비교 전망의 근거를 확인한다."""
import json
from pathlib import Path

import pytest

from sense27 import agent_views, tools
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


def test_comparison_forecast_and_reason_panel(japan_app):
    snapshot = json.loads((Path(__file__).resolve().parents[1] / "data/models/production_ensemble_2027.json").read_text())
    app = japan_app
    panel, = [e for e in app.expander if "선구매·반동을 따로 가정하지 않은 비교 전망" == e.label]
    text = " ".join(node.value for node in [*panel.markdown, *panel.caption])
    scenario = tools.compare_scenarios()["scenarios"][0]
    assert all(x in text for x in (f"{snapshot['evaluation_months']}개월", f"{snapshot['test_months_under']}개월",
               f"{snapshot['test_bias_pct']:.2f}%", f"{snapshot['q1_mean_index']:.2f}", f"{sum(scenario['index'][:3])/3:.2f}", "발주 판정"))
    app.chat_input[0].set_value(ORDER).run()
    reasons = next(e for e in app.chat_message[-1].expander if e.label == "판정 근거와 출처")
    expected = agent_views.judgment_reason(tools.judge_now(lead_months=2))
    assert any(expected == m.value.replace(r"\~", "~") for m in reasons.markdown)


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
    for card in call["result"]["cards"]:
        if not card.get("error"):
            assert card["claim_ko"] in reply["answer"] and card["url"] in reply["answer"]
    if "kg" in question:
        assert "기본값이 없습니다" in reply["answer"] and chat.context.kg is None
