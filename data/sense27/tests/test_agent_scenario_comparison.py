"""시나리오별 사용자 가정과 전체 경로에 적용하는 발주 조건을 대조한다."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from sense27 import tools
from sense27.agent_app import Conversation


B = "B_fast_from_april"
CHANGE = "빠른 반동 시나리오의 반동이 4월에서 7월로 늦어지면?"
COMPARE = "시나리오별 2027년 생산 전망을 비교해 주세요"
TABLE = "변경 전후 월별 생산지수를 표로 보여 주세요."


def projections(reply):
    return {t["args"]["scenario_id"]: t for t in reply["trace"] if t["tool"] == "run_forecast"}


def test_change_only_reaches_named_scenario_and_survives_switching():
    chat = Conversation()
    changed, = [t for t in chat.ask(CHANGE)["trace"] if t["tool"] == "what_if"]
    reply = chat.ask(COMPARE)
    calls = projections(reply)
    catalog = tools.list_scenarios()["scenarios"]
    assert set(calls) == {s["id"] for s in catalog}
    for scenario in catalog:
        sid = scenario["id"]
        call = calls[sid]
        if sid == B:
            assert call["args"]["changes"] == changed["args"]["changes"]
            expected = changed["result"]["after"]
        else:
            assert "changes" not in call["args"]
            expected = tools.run_forecast(sid)
        assert call["result"]["year_total"] == expected["year_total"]
        assert call["result"]["index"] == expected["index"]
        row, = [line for line in reply["answer"].splitlines() if line.startswith(f"| {scenario['label']} |")]
        assert f"| {expected['year_total']['production']:,.0f} | {expected['year_total']['index']:.2f} |" in row
        if sid == B:
            assert "2027-07 (사용자 가정 · 시나리오 기본값 2027-04)" in row
        else:
            assert row.endswith("| 시나리오 기본값 |")
    timing = chat.ask("그럼 반동은 언제 시작되나요?")["answer"]
    assert "작은 선구매, 빠른 반동 · 2027-04" in timing and "4월부터 빠른 반동 · 2027-07" in timing
    assert "작은 선구매, 빠른 반동 · 2027-04" in chat.ask("D의 반동 시작월은?")["answer"]
    assert "2027-07 (사용자 가정 · 시나리오 기본값 2027-04)" in chat.ask("B 시나리오의 반동은 언제 시작되나요?")["answer"]


def test_chained_changes_stay_in_their_own_scenarios():
    chat = Conversation()
    chat.ask(CHANGE)
    chat.ask("거기에 반납 기간을 18개월로 줄이면?")
    changed, = [t for t in chat.ask("선구매 비율을 90%로 바꾸면?")["trace"] if t["tool"] == "what_if"]
    compared = projections(chat.ask(COMPARE))
    for sid, call in compared.items():
        total = call["result"]["year_total"]
        if sid == B:
            assert total == changed["result"]["after"]["year_total"]
        else:
            assert total == tools.run_forecast(sid)["year_total"]
    chat.ask("여름 뒤 긴 반동 시나리오의 반납 기간을 24개월로 바꾸면?")
    calls = projections(chat.ask(COMPARE))
    for sid, call in calls.items():
        values = {c["param"]: c["value"] for c in call["args"].get("changes", [])}
        if sid == B:
            assert values == {"rebound_start": "2027-07", "payback_months": 18, "payback_ratio": 0.9}
        elif sid == "C_late_and_long":
            assert values == {"payback_months": 24}
        else:
            assert not values and call["result"]["year_total"] == tools.run_forecast(sid)["year_total"]


def test_common_judgment_changes_reach_every_scenario():
    chat = Conversation()
    chat.ask(CHANGE)
    reply = chat.ask("발주시차 두 달, 판정 폭 15%, 늘어나는 물량 중 일본 내 생산 몫을 0.269로 바꾸면 지금 발주는?")
    judge, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    common = judge["args"]["changes"]
    assert {c["param"]: c["value"] for c in common} == {"band_pct": 15, "domestic_share_up": 0.269}
    assert all(s in reply["answer"].splitlines()[0] for s in ("발주시차 2개월", "0.269"))
    calls = projections(chat.ask(COMPARE))
    assert len(calls) == 4
    for sid, call in calls.items():
        assert all(c in call["args"]["changes"] for c in common)
        local = [c for c in call["args"]["changes"] if c not in common]
        assert local == ([{"param": "rebound_start", "op": "set", "value": "2027-07"}] if sid == B else [])


def test_new_conversation_starts_with_default_forecasts():
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "ui" / "app.py")).run()
    app.chat_input[0].set_value(CHANGE).run()
    app.chat_input[0].set_value(COMPARE).run()
    assert "2027-07 (사용자 가정 · 시나리오 기본값 2027-04)" in app.chat_message[-1].markdown[0].value
    next(b for b in app.button if b.label == "새 대화").click().run()
    app.chat_input[0].set_value(COMPARE).run()
    assert not app.exception
    body = app.chat_message[-1].markdown[0].value
    assert "사용자 가정" not in body
    for s in tools.compare_scenarios()["scenarios"]:
        assert f"| {s['label']} | {s['year_total_index']:.2f} |" in body


def test_monthly_table_reuses_exact_previous_what_if():
    chat = Conversation()
    original, = [t for t in chat.ask(CHANGE)["trace"] if t["tool"] == "what_if"]
    reply = chat.ask(TABLE)
    repeated, = reply["trace"]
    assert (repeated["tool"], repeated["args"]) == ("what_if", original["args"])
    result = original["result"]
    rows = [line for line in reply["answer"].splitlines() if line.startswith("| 20")]
    assert len(rows) == len(result["after"]["months"]) == 12
    assert rows == [f"| {month} | {old:.1f} | {new:.1f} |"
                    for month, old, new in zip(result["after"]["months"], result["before"]["index"], result["after"]["index"])]
    assert not any(t["tool"] == "what_if" for t in Conversation().ask(TABLE)["trace"])
