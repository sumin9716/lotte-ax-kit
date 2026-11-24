"""같은 기준월·가정의 후속 질문을 실적월별 judge_now 결과와 대조한다."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from sense27 import agent_views, tools
from sense27.agent_app import Conversation


PAST = "2026년 3월 실적 기준, 발주시차 두 달이면 발주 판정은?"
SURGE = "2026년 3월 실적 기준, 발주시차 두 달, 판정 폭 10%, 늘어나는 물량 중 일본 내 생산 몫을 0.269로 바꾸면 발주 판정은?"
WIDEN = "같은 기준월에서 판정 폭 15%면?"
EARLY = "2025년 8월 실적 기준, 발주시차 두 달이면 발주 판정은?"
REBOUND = "그럼 반동은 언제 시작되나요?"


def judgment(reply):
    call, = (t for t in reply["trace"] if t["tool"] == "judge_now")
    return call


@pytest.mark.parametrize("reference", ["그때", "같은 기준월로", "같은 실적 기준월로", "같은 시점으로", "그 시점에서", "당시", "그 달 기준으로"])
def test_same_cutoff_reuses_past_judgment(reference):
    chat = Conversation()
    original = judgment(chat.ask(PAST))
    reply = chat.ask(f"{reference} 다시 발주 판정해 주세요")
    assert judgment(reply)["args"] == {"lead_months": 2, "as_of": original["result"]["as_of"]["production"]}
    assert judgment(reply)["result"]["decision"] == original["result"]["decision"]
    assert "2026-05 발주 판정은 **유지**" in reply["answer"].splitlines()[0]


@pytest.mark.parametrize("reference", ["지금", "최신", "현재"])
def test_latest_ends_historical_cutoff(reference):
    chat = Conversation()
    chat.ask(PAST)
    reply = chat.ask(f"{reference} 발주 판정은?")
    assert judgment(reply)["args"] == {"lead_months": 2}
    assert "2026-11 발주 판정은 **앞당김**" in reply["answer"].splitlines()[0]


def test_inherits_returned_production_month():
    chat = Conversation()
    original = judgment(chat.ask("2026년 10월 실적 기준 발주시차 두 달로 발주 판정해 주세요"))
    actual = original["result"]["as_of"]["production"]
    assert actual != original["args"]["as_of"]
    assert judgment(chat.ask("그 달 기준 발주 판정은?"))["args"]["as_of"] == actual


def test_historical_judgment_with_month_before_metric():
    reply = Conversation().ask("2026년 3월 일본 내 생산을 기준으로 발주시차 두 달이면 발주 판정은?")
    assert judgment(reply)["args"] == {"lead_months": 2, "as_of": "2026-03"}


def test_new_rebound_month_does_not_replace_observation_month():
    chat = Conversation()
    chat.ask(PAST)
    reply = chat.ask("같은 실적 기준월에서 반동 시작을 8월로 바꾸면 발주 판정은?")
    assert judgment(reply)["args"] == {"lead_months": 2, "as_of": "2026-03",
                                       "changes": [{"param": "rebound_start", "op": "set", "value": "2027-08"}]}


def test_past_surge_context_in_answer_and_screen():
    chat = Conversation()
    chat.ask(SURGE)
    reply = chat.ask(WIDEN)
    call = judgment(reply)
    assert call["args"] == {"as_of": "2026-03", "lead_months": 2, "changes": [
        {"param": "domestic_share_up", "op": "set", "value": 0.269},
        {"param": "band_pct", "op": "set", "value": 15},
    ]}
    assert call["result"]["decision"]["now"] == "유지"
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "ui" / "app.py")).run()
    for q in (SURGE, WIDEN):
        app.chat_input[0].set_value(q).run()
    assert not app.exception
    for body in (reply["answer"], app.chat_message[-1].markdown[0].value):
        line = body.splitlines()[0]
        assert "2026-05 발주 판정은 **유지**" in line and "**113.7**" in line
        context = line.split(" (", 1)[1]
        assert all(s in context for s in ["2026-03 생산 실적", "발주시차 2개월", "판정 폭 15%", "일본 내 생산이 맡는 몫 0.269"])


@pytest.mark.parametrize("change", ["4월에서 7월로 늦어지면?", "4월에서 7월로 늦추면?"])
def test_rebound_followup_uses_selected_scenarios_changed_start(change):
    chat = Conversation()
    changed = chat.ask(f"빠른 반동 시나리오의 반동 시작을 {change}")
    what_if, = (t for t in changed["trace"] if t["tool"] == "what_if")
    new = next(c for c in what_if["result"]["changed"] if c["param"] == "rebound_start")
    for historical in (False, True):
        if historical:
            chat.ask(PAST)
        reply = chat.ask("그때 반동은 언제 시작하나요?" if historical else REBOUND)
        call = judgment(reply)
        assert call["args"]["changes"] == what_if["args"]["changes"]
        if historical:
            assert call["args"]["as_of"] == "2026-03" and call["args"]["lead_months"] == 2
            assert {t["tool"] for t in reply["trace"]} == {"judge_now", "lookup_series"}
        assert call["result"]["as_of"]["production"] in reply["answer"].splitlines()[0]
        rows = [line for line in reply["answer"].splitlines() if line.startswith("- ") and "원문" not in line]
        label = what_if["result"]["after"]["scenario"]["label"]
        assert rows == [f"- {label} · {new['after']} (사용자 가정 · 시나리오 기본값 {new['before']})"]
        assert "2027-06" in reply["answer"] and "알 수 없" in reply["answer"]


def test_zero_payback_has_no_rebound_even_with_changed_start():
    chat = Conversation()
    chat.ask("빠른 반동 시나리오에서 반동 시작을 7월로 바꾸면?")
    chat.ask("초과분 중 선구매 비율을 0으로 바꾸면?")
    reply = chat.ask(REBOUND)
    assert "· 반동 없음 (사용자 가정 · 시나리오 기본값 2027-04)" in reply["answer"]


def test_rebound_uses_month_returned_by_past_market_lookup():
    chat = Conversation()
    past = chat.ask("2026년 3월 실적 기준 시장 상태는?")
    observed, = (t["result"] for t in past["trace"] if t["tool"] == "observed_signals")
    assert judgment(chat.ask("그때 반동은 언제 시작되나요?"))["args"] == {"as_of": observed["as_of"]["production"]}


def test_prebuy_observations_missing_with_confirmed_lead():
    reply = Conversation().ask(EARLY)
    r = judgment(reply)["result"]
    assert r["needs"] == ["remaining_excess_rate", "domestic_share_up"] and r["lead_months"] == 2
    text = reply["answer"]
    assert "발주시차가 필요" not in text and "2025-08 생산 실적" in text and "관측값" in text
    assert all(a["label"] in text.splitlines()[0] for a in r["axes"] if a["param"] in r["needs"])
    assert all(f"| {s['label']} | 계산 불가 | 판정 보류 | 계산 불가 |" in text for s in r["scenarios"])
    assert "계산 기간에 없음" not in text
    available = tools.judge_now(as_of="2026-03", lead_months=2)
    assert all(s["window_index"] is not None and not s["reduce_order_from"] for s in available["scenarios"])
    assert agent_views.judge(available).count("| 계산 기간에 없음 |") == len(available["scenarios"])
    no_lead = tools.judge_now(as_of="2025-08")
    missing = agent_views.judge(no_lead)
    assert "발주시차가 필요" in missing and "관측값" in missing
