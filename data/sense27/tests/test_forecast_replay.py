"""전망의 과거 재생, 선구매 구간 경계와 입력 오류."""
import pytest

from sense27 import baseline, evidence, forecast, scenarios, series, signals


SCENARIO = "B_fast_from_april"


@pytest.mark.parametrize("month", ["2026-03", "2026-07"])
def test_replay_uses_observed_units_and_only_previously_published_cards(month):
    result = forecast.run(SCENARIO, as_of=month)
    assert result["derived"]["excess_observed"] == signals.observed(month)["excess"]["sales_units"]
    ids = set(result["evidence"])
    for item in result["assumptions"]:
        ids.update(item["anchors"])
    assert all(c["published"] and c["published"][:7] <= month for c in evidence.get_evidence(sorted(ids)))
    assert any(month in note and "https://" in note for note in result["notes"])


def test_replay_before_prebuy_starts_at_baseline_and_excludes_earlier_months():
    doc = scenarios.load()
    first = series.parse_ym(doc["window"]["prebuy_start"])
    end = series.parse_ym(doc["window"]["prebuy_end"])
    as_of = series.ym(series.shift(first, -2))
    full = forecast.path(SCENARIO, as_of=as_of)
    assert full["production"][0] == full["baseline"][0]
    assert full["derived"]["excess_observed"] == 0
    monthly_sales = baseline.monthly("sales")
    amount = sum(monthly_sales[m] for _, m in series.month_range(first, end))
    assert full["derived"]["excess_remaining"] == pytest.approx(amount * full["params"]["remaining_excess_rate"])

    zero = forecast.path(SCENARIO, [{"param": "remaining_excess_rate", "value": 0}], as_of=as_of)
    assert zero["derived"]["prebuy_units"] == 0
    assert zero["derived"]["payback_window"] is None
    assert zero["production"] == zero["baseline"]


def test_future_cutoff_reports_last_available_observation():
    latest = forecast.run(SCENARIO)
    future = series.ym(series.shift(series.parse_ym(latest["as_of"]), 2))
    result = forecast.run(SCENARIO, as_of=future)
    assert result["as_of"] == latest["as_of"]
    assert result["production"] == latest["production"]
    assert any(future in note and latest["as_of"] in note for note in result["notes"])


@pytest.mark.parametrize("month", ["2026-7", "2026-07-01", "2026-13", "2023-01"])
def test_rejects_invalid_or_incomplete_base_period(month):
    with pytest.raises(ValueError):
        forecast.path(SCENARIO, as_of=month)
