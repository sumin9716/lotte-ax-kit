import re
from copy import deepcopy
from decimal import Decimal

import pytest

from sense27 import scenarios, tools
from sense27.agent_app import Conversation
from sense27.judgment_reason import reason_lines
from sense27.report_data import build_report


def judgment(lead=None, as_of=None, **params):
    changes = [{"param": key, "op": "set", "value": value} for key, value in params.items()]
    return tools.dispatch("judge_now", {"lead_months": lead, "as_of": as_of, "changes": changes})


def checked_lines(result):
    """날짜는 연월 전체, 숫자는 결과 필드의 표시형 전체로 확인한다."""
    before = deepcopy(result)
    lines = reason_lines(result)
    assert result == before
    assert reason_lines(before) == lines
    assert lines
    assert all(line.endswith(".") and ". " not in line and len(line) <= 65 for line in lines)

    rows = result["scenarios"]
    dates = {value for row in rows for key in ("window_start", "window_end", "reduce_order_from", "reduce_checked_until")
             if (value := row[key])}
    dates.update(a["distinguishable_from"] for a in result["axes"])
    dates.update(p["data_available"] for p in result["distinguishable_from"])
    numbers = {str(result["lead_months"])}
    lag = result["observed"].get("publication_lag_months", {}).get("production")
    if lag is not None:
        numbers.add(str(lag))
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
    (None, "앞당김", "판정 폭 10%에서 앞당김 기준선 110 이상", "첫 축소 발주월은 2027-03"),
    (15, "유지", "앞당김 기준선 115보다 낮고 축소 기준선 85보다 높아", "2027-11 발주까지 축소 판정이 없"),
])
def test_demo_explains_the_same_window_with_each_band(band, decision, comparison, reduction):
    result = judgment(2) if band is None else judgment(2, band_pct=band)
    lines = checked_lines(result)
    assert result["decision"]["now"] == decision
    assert "발주시차가 2개월" in lines[0] and "2027-01~2027-03" in lines[0]
    assert "모든 시나리오의 석 달 평균지수는 112.7입니다." in lines
    assert any(comparison in line and line.endswith(decision + "입니다.") for line in lines)
    assert any(reduction in line for line in lines)
    assert "선구매 비율·반동 시작월 가정을 대조할 첫 실적의 공표 예상월은 2027-06입니다." in lines
    assert "생산 실적의 공표 시차 2개월을 적용해 공표월을 추정했습니다." in lines
    if band is None:
        assert any("처음 넘는 달의 실적은 2027-08에 공표될 예정입니다." in line for line in lines)
        assert not any("사용자 가정을 반영한 판정 폭" in line for line in lines)
        assert "나머지 시나리오에서 2027-11" in lines[-1]
    else:
        assert any("판정 폭을 넘는 시나리오 쌍이 없습니다" in line for line in lines)


def comparison_for(label, lines):
    """특정 시나리오의 지수와 바로 이어지는 해당 묶음의 판정 문장을 읽는다."""
    idx = next(i for i, line in enumerate(lines) if label in line and "석 달 평균지수" in line)
    return lines[idx], next(line for line in lines[idx+1:] if "판정 폭 " in line)


def test_publication_months_use_returned_dates_even_if_lag_is_missing():
    result = deepcopy(judgment(2))
    lag = result["observed"]["publication_lag_months"]
    lag["production"] = 5
    lines = checked_lines(result)
    assert "생산 실적의 공표 시차 5개월을 적용해 공표월을 추정했습니다." in lines
    del lag["production"]
    without_lag = checked_lines(result)
    assert without_lag == [line for line in lines if "공표 시차" not in line]
    assert any("공표 예상월은 2027-06" in line for line in without_lag)
    assert any("2027-08에 공표될 예정" in line for line in without_lag)


def test_reason_for_changed_prebuy_assumption_matches_the_report_and_screen():
    chat = Conversation(provider="offline")
    for question, decision in [
        ("발주시차 3개월, 판정 폭 8%로 지금 발주는?", "갈림"),
        ("선구매 비율을 0%로 바꾸면 지금 발주는?", "앞당김"),
        ("왜 앞당김인가요?", "앞당김"),
    ]:
        reply = chat.ask(question)
        call, = [t for t in reply["trace"] if t["tool"] == "judge_now"]
        result = call["result"]
        assert result["decision"]["now"] == decision
        lines = checked_lines(result)
        assert any("사용자 가정을 반영한 판정 폭 8%" in line for line in lines)
        changed = "선구매 비율에 사용자가 정한 값을 적용했습니다." in lines
        assert changed == (decision == "앞당김")
        assert not any("0%" in line for line in lines)
        report = build_report(question, reply)
        section, = [s for s in report["sections"] if s["title"] == "판단 이유"]
        assert section["items"] == lines
    assert reply["answer"].startswith("**판단 이유**\n\n" + "\n\n".join(lines))


def test_observed_hint_is_not_rendered_as_a_user_value():
    result = judgment(2, domestic_share_up=0.269)
    observed = next(a for a in result["axes"] if a["param"] == "domestic_share_up")
    assert observed["observed_hint"] != 0.269
    lines = checked_lines(result)
    assert "일본 내 생산 몫에 사용자가 정한 값을 적용했습니다." in lines
    assert not any(str(observed["observed_hint"]) in line or "0.269" in line for line in lines)


def test_split_groups_each_index_under_its_own_action():
    result = judgment(3, band_pct=8)
    lines = checked_lines(result)
    assert result["decision"]["now"] == "갈림"
    assert "2027-02~2027-04" in lines[0]
    for row, shown in zip(result["scenarios"], ["108.9", "106.9", "108.9", "108.02"], strict=True):
        average, conclusion = comparison_for(row["label"], lines)
        assert shown + "입니다." in average and conclusion.endswith(row["action_now"] + "입니다.")
    assert any("2027-07에 공표" in line for line in lines)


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
    comparison = " ".join(line for line in checked_lines(result)
                          if "석 달 평균지수" in line or "판정 폭 " in line or line.startswith("앞당김 기준선"))
    index = Decimal(re.search(r"석 달 평균지수는 ([\d.]+)", comparison)[1])
    high = Decimal(re.search(r"앞당김 기준선 ([\d.]+)", comparison)[1])
    assert high == Decimal(str(result["scenarios"][0]["advance_threshold"]))
    assert result["decision"]["now"] == decision and comparison.endswith(decision + "입니다.")
    assert index != high and (index > high) == (decision == "앞당김")
    assert f"{band}%" in comparison


def test_reduction_under_user_assumptions_uses_the_first_order_month():
    result = judgment(3, band_pct=5, payback_ratio=1, domestic_share_down=0.5,
                      payback_months=6, remaining_excess_rate=0, rebound_start="2027-04")
    lines = checked_lines(result)
    assert result["decision"]["now"] == "축소"
    assert "89.1" in lines[1] and "축소 기준선 95 이하" in lines[2]
    assert "적용한 값과 관측 기준값에 차이가 있습니다." in lines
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
    for row in result["scenarios"]:
        _, conclusion = comparison_for(row["label"], lines)
        assert f"판정 폭 {row['band_pct']}%" in conclusion
        assert conclusion.endswith(row["action_now"] + "입니다.")


def test_three_different_actions_keep_their_own_comparisons():
    result = judgment(3, domestic_share_up=0.1, domestic_share_down=0.5, payback_months=6, band_pct=5)
    lines = checked_lines(result)
    assert {row["action_now"] for row in result["scenarios"]} == {"앞당김", "축소", "유지"}
    for row in result["scenarios"]:
        _, conclusion = comparison_for(row["label"], lines)
        assert conclusion.endswith(row["action_now"] + "입니다.")
    assert any("첫 축소 발주월" in line for line in lines)


def test_exact_equality_is_printed_as_equality():
    original = judgment(2)["scenarios"][0]["window_index"]
    result = judgment(2, band_pct=original - 100)
    assert result["scenarios"][0]["advance_threshold"] == original
    comparison = " ".join(line for line in checked_lines(result)
                          if "석 달 평균지수" in line or "판정 폭 " in line or line.startswith("앞당김 기준선"))
    shown = re.search(r"석 달 평균지수는 ([\d.]+)", comparison)[1]
    bound = re.search(r"앞당김 기준선 ([\d.]+)", comparison)[1]
    assert Decimal(shown) == Decimal(bound) and comparison.endswith("앞당김입니다.")
