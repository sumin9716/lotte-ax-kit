import pytest

from sense27 import forecast, judge, signals


@pytest.mark.parametrize(("as_of", "lead", "start", "end"), [
    ("2026-09", 0, "2026-11", "2027-01"),
    ("2026-09", 1, "2026-12", "2027-02"),
    ("2026-09", 2, "2027-01", "2027-03"),
    ("2026-09", 3, "2027-02", "2027-04"),
    ("2026-03", 2, "2026-07", "2026-09"),
])
def test_judgment_window_matches_three_months_of_forecast(as_of, lead, start, end):
    excess = signals.observed(as_of)["excess"]
    observed_changes = [
        {"param": "remaining_excess_rate", "value": excess["sales_excess_rate_last3"]},
        {"param": "domestic_share_up", "value": excess["domestic_share"]},
    ]
    for row in judge.now(lead_months=lead, as_of=as_of)["scenarios"]:
        assert (row["window_start"], row["window_end"]) == (start, end)
        path = forecast.path(row["id"], observed_changes, as_of=as_of)
        indices = [index for month, index in zip(path["months"], path["index"]) if start <= month <= end]
        assert len(indices) == 3
        assert row["window_index"] == pytest.approx(sum(indices) / len(indices))


@pytest.mark.parametrize(("lead", "last_order"), [
    (0, "2028-01"), (1, "2027-12"), (2, "2027-11"), (3, "2027-10"),
])
def test_reduction_checked_through_last_complete_window(lead, last_order):
    result = judge.now(lead_months=lead, as_of="2026-09")
    for row in result["scenarios"]:
        assert row["path_end"] == "2028-03"
        assert row["reduce_checked_until"] == last_order
        if row["reduce_order_from"] is not None:
            assert row["reduce_order_from"] <= row["reduce_checked_until"]

    fast = next(row for row in result["scenarios"] if row["id"] == "B_fast_from_april")
    assert fast["reduce_order_from"] < last_order


@pytest.mark.parametrize(("as_of", "lead", "path_end"), [
    ("2026-09", None, "2028-03"),   # 생산 경로만 확인할 수 있다.
    ("2025-08", 2, None),           # 관측값이 부족해 생산 경로도 없다.
])
def test_no_checked_order_without_lead_or_path(as_of, lead, path_end):
    for row in judge.now(lead_months=lead, as_of=as_of)["scenarios"]:
        assert row["path_end"] == path_end
        assert row["reduce_checked_until"] is None
        assert row["window_start"] is row["window_end"] is row["window_index"] is None


@pytest.mark.parametrize(("order_month", "checked_until"), [("2026-11", "2026-11"), ("2026-12", None)])
def test_range_with_only_one_complete_production_window(order_month, checked_until):
    path = {"months": ["2027-01", "2027-02", "2027-03"], "index": [90, 90, 90]}
    window = judge._order_windows(path, order_month, lead_months=2, band_pct=10)
    assert window["path_end"] == "2027-03"
    assert window["reduce_order_from"] == window["reduce_checked_until"] == checked_until
    if checked_until is None:  # 이번 발주의 생산 구간에는 두 달만 남아 있다.
        assert window["window_start"] is window["window_end"] is window["window_index"] is None
    else:
        assert (window["window_start"], window["window_end"], window["window_index"]) == ("2027-01", "2027-03", 90)


def test_past_judgment_reports_range_and_replay_decisions():
    replay = judge.replay("2025-10", "2025-11", lead_months=2)
    assert [step["decision"] for step in replay["steps"]] == ["앞당김", "유지"]
    for step in replay["steps"]:
        assert "window_start" not in step and "window_end" not in step
        result = judge.now(lead_months=2, as_of=step["as_of"])
        assert result["decision"]["now"] == step["decision"]
        for row in result["scenarios"]:
            assert (row["path_end"], row["reduce_checked_until"]) == ("2028-03", "2027-11")
