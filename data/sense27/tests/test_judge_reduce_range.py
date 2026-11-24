import pytest

from sense27 import judge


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


@pytest.mark.parametrize(("order_month", "checked_until"), [("2026-11", "2026-11"), ("2026-12", None)])
def test_range_with_only_one_complete_production_window(order_month, checked_until):
    path = {"months": ["2027-01", "2027-02", "2027-03"], "index": [90, 90, 90]}
    window = judge._order_windows(path, order_month, lead_months=2, band_pct=10)
    assert window["path_end"] == "2027-03"
    assert window["reduce_order_from"] == window["reduce_checked_until"] == checked_until


def test_past_judgment_reports_range_and_replay_decisions():
    replay = judge.replay("2025-10", "2025-11", lead_months=2)
    assert [step["decision"] for step in replay["steps"]] == ["앞당김", "유지"]
    for step in replay["steps"]:
        result = judge.now(lead_months=2, as_of=step["as_of"])
        assert result["decision"]["now"] == step["decision"]
        for row in result["scenarios"]:
            assert (row["path_end"], row["reduce_checked_until"]) == ("2028-03", "2027-11")
