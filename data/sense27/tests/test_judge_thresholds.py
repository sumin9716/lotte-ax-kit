import pytest

from sense27 import forecast, judge, scenarios


@pytest.mark.parametrize(("as_of", "override", "band", "advance", "reduce", "action"), [
    ("2026-09", None, 10, 110, 90, "앞당김"),
    ("2026-09", 15, 15, 115, 85, "유지"),
    ("2026-07", None, 10, 110, 90, "유지"),
    ("2026-09", 12.70, 12.70, 112.70, 87.30, "앞당김"),
    ("2026-09", 12.71, 12.71, 112.71, 87.29, "유지"),
])
def test_judgment_uses_reported_thresholds(as_of, override, band, advance, reduce, action):
    changes = None if override is None else [{"param": "band_pct", "op": "set", "value": override}]
    result = judge.now(lead_months=2, as_of=as_of, changes=changes)

    assert result["decision"]["now"] == action
    for row in result["scenarios"]:
        assert row["band_pct"] == band and type(row["band_pct"]) is type(band)
        assert row["advance_threshold"] == pytest.approx(advance)
        assert row["reduce_threshold"] == pytest.approx(reduce)
        index = row["window_index"]
        assert (index >= row["advance_threshold"]) == (row["action_now"] == "앞당김")
        assert (index <= row["reduce_threshold"]) == (row["action_now"] == "축소")
        assert (row["reduce_threshold"] < index < row["advance_threshold"]) == (row["action_now"] == "유지")


@pytest.mark.parametrize(("as_of", "lead"), [("2026-09", None), ("2025-06", 2)])
def test_thresholds_are_available_when_judgment_is_deferred(as_of, lead):
    result = judge.now(lead_months=lead, as_of=as_of, changes=[{"param": "band_pct", "value": 15}])

    assert result["needs"] and result["decision"]["now"] is None
    for row in result["scenarios"]:
        assert (row["band_pct"], row["advance_threshold"], row["reduce_threshold"]) == (15, 115, 85)
        assert row["window_index"] is None and row["action_now"] is None


def test_each_scenario_uses_its_own_inclusive_thresholds(monkeypatch):
    cases = {
        "A_demand_holds": (10, 110, "앞당김"),
        "B_fast_from_april": (15, 85, "축소"),
        "C_late_and_long": (10, 109.96, "유지"),
        "D_small_fast": (15, 85.04, "유지"),
    }
    doc = scenarios.load()
    for scenario in doc["scenarios"]:
        scenario["params"]["band_pct"] = cases[scenario["id"]][0]

    def fixed_path(scenario_id, changes, as_of):
        index = cases[scenario_id][1]
        return {"months": ["2027-01", "2027-02", "2027-03"], "index": [index] * 3,
                "params": scenarios.effective_params(scenario_id, changes, doc)}

    monkeypatch.setattr(scenarios, "load", lambda: doc)
    monkeypatch.setattr(forecast, "path", fixed_path)
    result = judge.now(lead_months=2, as_of="2026-09")

    assert result["decision"]["now"] == "갈림"
    for row in result["scenarios"]:
        band, index, action = cases[row["id"]]
        assert (row["band_pct"], row["advance_threshold"], row["reduce_threshold"]) == (band, 100 + band, 100 - band)
        assert row["window_index"] == pytest.approx(index)
        assert row["action_now"] == action
        assert row["reduce_order_from"] == (result["order_month"] if action == "축소" else None)
