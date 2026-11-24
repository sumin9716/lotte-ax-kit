import re
from copy import deepcopy
from decimal import Decimal

import pytest

from sense27 import scenarios, tools
from sense27.agent_app import Conversation
from sense27.judgment_reason import reason_lines


def judgment(lead=None, as_of=None, **params):
    changes = [{"param": key, "op": "set", "value": value} for key, value in params.items()]
    return tools.dispatch("judge_now", {"lead_months": lead, "as_of": as_of, "changes": changes})


def checked_lines(result):
    """날짜는 연월 전체, 숫자는 결과 필드의 표시형 전체로 확인한다."""
    before = deepcopy(result)
    lines = reason_lines(result)
    assert result == before
    assert reason_lines(before) == lines
    assert 2 <= len(lines) <= 4
    assert all(line.endswith(".") for line in lines)

    rows = result["scenarios"]
    dates = {value for row in rows for key in ("window_start", "window_end", "reduce_order_from", "reduce_checked_until")
             if (value := row[key])}
    dates.update(a["distinguishable_from"] for a in result["axes"])
    dates.update(p["data_available"] for p in result["distinguishable_from"])
    numbers = {str(result["lead_months"])}
    for row in rows:
        numbers.update(re.findall(r"\d+", row["label"]))
        for key in ("window_index", "advance_threshold", "reduce_threshold", "band_pct"):
            value = row[key]
            if value is not None:
                numbers.update((str(value), format(value, ".15g")))
                numbers.update(f"{value:.{p}f}" for p in range(1, 18))
    tokens = re.findall(r"\d{4}-\d{2}|\d+(?:\.\d+)?", " ".join(lines))
    assert set(tokens) <= dates | numbers
    return lines


@pytest.mark.parametrize(("band", "decision", "comparison", "reduction"), [
    (None, "앞당김", "판정 폭 10%의 앞당김 기준선 110 이상", "첫 축소 발주월은 2027-03"),
    (15, "유지", "앞당김 기준선 115보다 낮고 축소 기준선 85보다 높아", "2027-11 발주까지 축소 판정이 없"),
])
def test_demo_explains_the_same_window_with_each_band(band, decision, comparison, reduction):
    result = judgment(2) if band is None else judgment(2, band_pct=band)
    lines = checked_lines(result)
    assert result["decision"]["now"] == decision
    assert all(text in lines[0] for text in ("발주시차 2개월", "2027-01~2027-03", "112.7", comparison, decision))
    assert reduction in lines[-1]
    assert "선구매 비율·반동 시작월" in lines[1] and "2027-06" in lines[1]
    if band is None:
        assert "2027-08" in lines[1] and "나머지 시나리오에서 2027-11" in lines[-1]
    else:
        assert "판정 폭을 넘는 시나리오 쌍이 없습니다" in lines[1]


def test_split_groups_each_index_under_its_own_action():
    result = judgment(3, band_pct=8)
    lines = checked_lines(result)
    assert result["decision"]["now"] == "갈림"
    for row in result["scenarios"]:
        action_line, = [line for line in lines if line.endswith(row["action_now"] + "입니다.")]
        assert row["label"] in action_line
        assert "2027-02~2027-04" in action_line
    assert "108.9" in lines[0] and "108.02" in lines[0]
    assert "106.9" in lines[1] and "2027-07" in lines[2]


@pytest.mark.parametrize(("lead", "as_of", "required", "absent"), [
    (None, None, ["발주시차"], ["시장 초과율"]),
    (2, "2025-08", ["남은 선구매 기간의 시장 초과율", "늘어나는 물량 중 일본 내 생산이 맡는 몫"], ["발주시차"]),
    (None, "2025-08", ["발주시차", "시장 초과율", "일본 내 생산"], []),
])
def test_deferred_judgment_explains_only_the_missing_inputs(lead, as_of, required, absent):
    text = " ".join(checked_lines(judgment(lead, as_of)))
    assert "보류" in text and all(term in text for term in required)
    assert all(term not in text for term in [*absent, "기준선", "축소 판정", "공표"])


@pytest.mark.parametrize(("band", "decision"), [(12.705154, "앞당김"), (12.705155, "유지")])
def test_boundary_display_preserves_unrounded_order(band, decision):
    result = judgment(2, band_pct=band)
    first = checked_lines(result)[0]
    index = Decimal(re.search(r"석 달 평균지수는 ([\d.]+)", first)[1])
    high = Decimal(re.search(r"앞당김 기준선 ([\d.]+)", first)[1])
    assert high == Decimal(str(result["scenarios"][0]["advance_threshold"]))
    assert result["decision"]["now"] == decision and first.endswith(decision + "입니다.")
    assert index != high and (index > high) == (decision == "앞당김")
    assert f"{band}%" in first


def test_reduction_under_user_assumptions_uses_the_first_order_month():
    result = judgment(3, band_pct=5, payback_ratio=1, domestic_share_down=0.5,
                      payback_months=6, remaining_excess_rate=0, rebound_start="2027-04")
    lines = checked_lines(result)
    assert result["decision"]["now"] == "축소"
    assert "89.1" in lines[0] and "축소 기준선 95 이하" in lines[0]
    assert "관측 기준값과 차이" in lines[1]
    assert "첫 축소 발주월은 2026-11" in lines[-1] and "없" not in lines[-1]


def test_assumption_for_one_forecast_does_not_become_a_judgment_reason():
    chat = Conversation(provider="offline")
    first = chat.ask("빠른 반동 시나리오의 반동이 4월에서 7월로 늦어지면?")
    change, = [t for t in first["trace"] if t["tool"] == "what_if"]
    assert change["args"]["scenario_id"] == "B_fast_from_april"
    assert change["args"]["changes"] == [{"param": "rebound_start", "op": "set", "value": "2027-07"}]
    reply = chat.ask("발주시차가 두 달이면 지금 일본향 ABS 공급 준비를 앞당겨야 하나요?")
    call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
    assert call["args"] == {"lead_months": 2}
    lines = checked_lines(call["result"])
    assert lines == reason_lines(judgment(2))
    assert "2027-07" not in " ".join(lines)


def test_one_scenarios_band_is_only_used_for_that_scenario(monkeypatch):
    doc = scenarios.load()
    fast = next(s for s in doc["scenarios"] if s["id"] == "B_fast_from_april")
    fast["params"]["band_pct"] = 15
    monkeypatch.setattr(scenarios, "load", lambda: doc)
    result = judgment(2)
    lines = checked_lines(result)
    assert result["decision"]["now"] == "갈림"
    assert "판정 폭 10%" in lines[0] and fast["label"] not in lines[0]
    assert "판정 폭 15%" in lines[1] and fast["label"] in lines[1]


def test_three_different_actions_fit_in_four_sentences():
    result = judgment(3, domestic_share_up=0.1, domestic_share_down=0.5, payback_months=6, band_pct=5)
    lines = checked_lines(result)
    assert {row["action_now"] for row in result["scenarios"]} == {"앞당김", "축소", "유지"}
    assert len(lines) == 4
    for row in result["scenarios"]:
        assert any(row["label"] in line and row["action_now"] in line for line in lines[:3])
    assert "첫 축소 발주월" in lines[-1]


def test_exact_equality_is_printed_as_equality():
    original = judgment(2)["scenarios"][0]["window_index"]
    result = judgment(2, band_pct=original - 100)
    assert result["scenarios"][0]["advance_threshold"] == original
    first = checked_lines(result)[0]
    shown = re.search(r"석 달 평균지수는 ([\d.]+)", first)[1]
    bound = re.search(r"앞당김 기준선 ([\d.]+)", first)[1]
    assert Decimal(shown) == Decimal(bound) and first.endswith("앞당김입니다.")
