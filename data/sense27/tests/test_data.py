"""지금 통과해야 하는 테스트: 통계·근거·시나리오 정의·조회 도구.

근거 카드에 적은 숫자는 여기서 통계 파일로부터 다시 계산해 대조한다. 카드를 고치면 이 표도 함께 고친다.
"""
import csv

from functools import lru_cache
from pathlib import Path
from runpy import run_path

import pytest

from sense27 import baseline, evidence, scenarios, series, signals, tools

CARDS = {c["id"]: c for c in evidence.load_evidence()}
P, S, R, INV = (series.meti(m) for m in ("production", "sales", "receipts", "inventory"))


def tot(data, keys):
    return sum(data[k] for k in keys)


def yoy(data, keys):
    return tot(data, keys) / tot(data, [(y - 1, m) for y, m in keys]) * 100 - 100


FIRST11 = series.month_range((2025, 9), (2026, 7))
AUG_SEP = [(2026, 8), (2026, 9)]
JAN_SEP = [(2026, m) for m in range(1, 10)]


def _season_share():
    years = range(2021, 2026)
    return sum(sum(P[(y, m)] / tot(P, [(y, k) for k in range(1, 13)]) for y in years) / 5 for m in (3, 4, 5, 6, 7)) * 100


def _shipments_jan_sep():
    rows = {r["period"]: r for r in series.shipments_latest()}
    month = next(r for p, r in rows.items() if "(month)" in p)
    cum = next(r for p, r in rows.items() if "CY cumulative" in p)
    now = cum["units_thousand"] - month["units_thousand"]
    before = cum["units_thousand"] / (cum["yoy_ratio_pct"] / 100) - month["units_thousand"] / (month["yoy_ratio_pct"] / 100)
    return now / before * 100 - 100


def _fy_drop():
    fy = {r["fiscal_year"]: r["units"] for r in series.shipments_fy()}
    return (fy[2023] - fy[2020]) / 1e4


def _kr_japan_late_2025():
    data = series.kr_abs_exports("Japan")
    return yoy(data, [(2025, m) for m in range(9, 13)])


def _kr_japan_share_2025():
    year = [(2025, m) for m in range(1, 13)]
    return tot(series.kr_abs_exports("Japan"), year) / tot(series.kr_abs_exports("World"), year) * 100


def _series_rows(filename):
    with (series.SERIES_DIR / filename).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _monthly_amounts(filename, field):
    rows = _series_rows(filename)
    amounts = {series.parse_ym(row["month"]): int(row[field]) for row in rows}
    assert len(amounts) == len(rows), filename
    return amounts


def _kr_customs_exports():
    return _monthly_amounts("kr_abs_exports_to_japan_monthly_customs_2026.csv", "customs_net_weight_kg")


def _kr_export_growth(months):
    prior = [(year - 1, month) for year, month in months]
    return (tot(_kr_customs_exports(), months) / tot(series.kr_abs_exports("Japan"), prior) - 1) * 100


def _indoor_abs_kg():
    parts = [row for row in _series_rows("jp_ac_materials_public_examples.csv")
             if row["example_id"] == "jp_lca_2007_2_5" and row["scope"] == "indoor_unit" and row["material"] == "ABS"]
    assert len(parts) == 4
    return sum(float(row["mass_kg"]) for row in parts)


def _lead_corr_max():
    exports = series.kr_abs_exports("Japan")
    months = series.month_range((2023, 1), (2025, 12))
    g = lambda data, k: data[k] / data[series.shift(k, -12)] - 1
    best = -1.0
    for lag in range(4):
        ks = [k for k in months if series.shift(k, -lag - 12) in exports]
        a, b = [g(exports, series.shift(k, -lag)) for k in ks], [g(P, k) for k in ks]
        ma, mb = sum(a) / len(a), sum(b) / len(b)
        r = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
        best = max(best, r)
    return best


def _china_increase():
    china = series.imports("China")
    return (tot(china, JAN_SEP) - tot(china, [(2025, m) for m in range(1, 10)])) / 1e4


def _china_share_2025():
    year = series.imports_annual()[2025]
    return year["China"] / year["World"] * 100


def _tax_hike_snapshot():
    path = series.SERIES_DIR / "jp_ac_tax_hike_2019_meti.csv"
    with path.open(encoding="utf-8", newline="") as f:
        return {row["month"]: row for row in csv.DictReader(f)}


def _inventory_change_2019(month):
    row = _tax_hike_snapshot()[month]
    return int(row["closing_inventory"]) - int(row["opening_inventory"])


def _tax_hike_october_change(measure):
    rows = _tax_hike_snapshot()
    return (int(rows["2019-10"][measure]) / int(rows["2019-09"][measure]) - 1) * 100


@lru_cache(maxsize=1)
def _prebuy_validation():
    script = Path(__file__).resolve().parents[1] / "evals" / "backtest_prebuy.py"
    return run_path(str(script))["evaluate"]()["groups"]


OBS = signals.observed()

RECOMPUTE = {  # 근거 id: (다시 계산한 값, 허용 오차)
    "E-JP-001": (lambda: yoy(P, AUG_SEP), 0.05),
    "E-JP-002": (lambda: yoy(P, FIRST11), 0.05),
    "E-JP-003": (lambda: yoy(P, JAN_SEP), 0.05),
    "E-JP-004": (_season_share, 0.05),
    "E-JP-005": (lambda: baseline.backtest(2025)["same_month_mean"], 0.005),
    "E-JP-006": (lambda: OBS["inventory"]["cover_months"], 0.005),
    "E-JP-007": (lambda: baseline.noise("production", 1)["over_10pct"], 0),
    "E-JP-008": (lambda: OBS["excess"]["domestic_share"] * 100, 0.05),
    "E-JP-009": (lambda: OBS["excess"]["sales_excess_rate_last3"] * 100, 0.05),
    "E-JP-010": (_china_increase, 0.05),
    "E-JP-011": (lambda: yoy(series.imports("World"), [(2026, 9)]), 0.05),
    "E-JP-012": (_china_share_2025, 0.05),
    "E-JP-014": (_shipments_jan_sep, 0.05),
    "E-JP-015": (_fy_drop, 0.05),
    "E-JP-017": (_kr_japan_late_2025, 0.05),
    "E-JP-018": (_kr_japan_share_2025, 0.005),
    "E-JP-019": (_lead_corr_max, 0.005),
    "E-JP-221": (lambda: _prebuy_validation()["origin+3"]["metrics"]["conditioned"]["WAPE_pct"], 0.005),
    "E-JP-222": (lambda: _prebuy_validation()["balanced_origin+1..3"]["metrics"]["conditioned"]["WAPE_pct"], 0.005),
    "E-JP-220": (lambda: _tax_hike_october_change("manufacturer_sales"), 0.05),
    "E-JP-303": (lambda: _inventory_change_2019("2019-09"), 0),
    "E-JP-305": (lambda: tot(_kr_customs_exports(), series.month_range((2026, 1), (2026, 10))), 0),
    "E-JP-306": (_indoor_abs_kg, 0.00001),
    "E-JP-307": (lambda: yoy(_monthly_amounts("jp_abs_imports_from_korea_monthly.csv", "import_weight_kg"), JAN_SEP), 0.005),
    "E-JP-308": (lambda: tot(_monthly_amounts("jp_household_ac_shipments_monthly_industry.csv", "shipments_units"),
                             series.month_range((2026, 4), (2026, 9))), 0),
    "E-JP-309": (lambda: _kr_export_growth(JAN_SEP), 0.005),
}


@pytest.mark.parametrize("card_id", sorted(RECOMPUTE))
def test_card_value_reproduces_from_series(card_id):
    fn, tol = RECOMPUTE[card_id]
    assert fn() == pytest.approx(CARDS[card_id]["value"], abs=tol + 1e-9)


def test_kr_japan_ten_month_card_reproduces_growth_as_well_as_weight():
    growth = _kr_export_growth(series.month_range((2026, 1), (2026, 10)))
    assert f"{growth:.2f}%" in CARDS["E-JP-305"]["claim_ko"]


def test_tax_hike_card_reproduces_both_measures_and_the_next_month():
    rows = _tax_hike_snapshot()
    card = CARDS["E-JP-220"]
    assert sorted(rows) == ["2019-09", "2019-10", "2019-11"]
    assert all(row["source_url"] == card["url"] and row["unit"] == "台" for row in rows.values())
    for measure, label in (("manufacturer_sales", "제조사 판매가"), ("production", "일본 내 생산이")):
        change = f"{_tax_hike_october_change(measure):+.1f}%"
        statement = card["claim_ko"].split(label, 1)[1].split("%", 1)[0] + "%"
        assert change in statement
        assert int(rows["2019-11"][measure]) > int(rows["2019-10"][measure])


def test_tax_hike_inventory_reconciles_with_flows_and_previous_month():
    rows = _tax_hike_snapshot()
    assert f"{abs(_inventory_change_2019('2019-10')):,}대" in CARDS["E-JP-303"]["claim_ko"]
    previous_close = 750_934  # METI 연보 표 (13), 2019년 8월 말 재고(대).
    for month in ("2019-09", "2019-10", "2019-11"):
        row = rows[month]
        opening, closing = int(row["opening_inventory"]), int(row["closing_inventory"])
        inflow = int(row["production"]) + int(row["receipts"])
        outflow = int(row["manufacturer_sales"]) + int(row["other_shipments"])
        assert opening == previous_close, month
        assert closing - opening == inflow - outflow, month
        previous_close = closing


@pytest.mark.parametrize("card_id, group_key", [
    ("E-JP-221", "origin+3"),
    ("E-JP-222", "balanced_origin+1..3"),
])
def test_prebuy_validation_cards_reproduce_comparisons(card_id, group_key):
    group = _prebuy_validation()[group_key]
    card = CARDS[card_id]
    for key, label in (("conditioned", "관측 조건부 전망"), ("same_month_mean", "평년 동월 평균"),
                       ("previous_year", "전년 동월 실적")):
        assert f"{label} {group['metrics'][key]['WAPE_pct']:.2f}%" in card["claim_ko"]
    assert "~".join(group["origin_range"]) in card["period"]
    assert "~".join(group["target_range"]) in card["claim_ko"]
    assert f"{group['unique_targets']}개월" in card["claim_ko"]
    if group_key == "balanced_origin+1..3":
        assert f"{group['unique_origins']}개 실적 기준월" in card["claim_ko"]
        assert f"{group['n']}건" in card["claim_ko"]


def test_series_cover_expected_months():
    for data in (P, S, R, INV):
        assert min(data) == (2021, 1) and max(data) == (2026, 9) and len(data) == 69
    world = series.imports("World")
    assert min(world) == (2024, 1) and max(world) == (2026, 9) and len(world) == 33


def test_monthly_imports_add_up_to_annual():
    annual = series.imports_annual()
    for year in (2024, 2025):
        for partner in ("World", "China"):
            monthly = tot(series.imports(partner), [(year, m) for m in range(1, 13)])
            assert monthly == pytest.approx(annual[year][partner], rel=1e-9)


def test_evidence_is_valid_and_has_counter_cards():
    cards = list(CARDS.values())
    assert evidence.validate_evidence(cards) == []
    assert sum(c["stance"] == "counter" for c in cards) >= 5
    assert all(c["url"] for c in cards if c["verification"] != "brief")


def test_baseline_and_noise():
    base = baseline.monthly("production")
    assert sum(base.values()) == pytest.approx(2_870_000, rel=0.001)
    bt = baseline.backtest(2025)
    assert bt["same_month_mean"] == pytest.approx(5.05, abs=0.01) and bt["seasonal_naive"] == pytest.approx(5.69, abs=0.01)
    nz = baseline.noise("production", 3)
    assert (nz["p10"], nz["p90"], nz["abs_p90"]) == (-12.2, 22.0, 22.5)


def test_observed_signals_latest():
    assert OBS["as_of"] == {"production": "2026-09", "imports": "2026-09", "shipments": "2026-10"}
    assert OBS["production"]["index"] == 123.7 and OBS["production"]["reading"] == "평년 범위 위"
    assert OBS["sales"]["index"] == 137.2
    assert OBS["inventory"]["same_month_2023_2025"] == [1.21, 1.12, 1.04] and OBS["inventory"]["reading"] == "평소 범위"
    assert OBS["excess"]["sales_units"] == 1_842_784 and OBS["excess"]["production_units"] == 267_240
    assert OBS["excess"]["domestic_share_last2"] == 0.328 and OBS["excess"]["domestic_share_before_last2"] == 0.091
    assert OBS["imports"]["ytd"]["increase_from_china_units"] == pytest.approx(1_543_000, rel=0.001)


def test_observed_signals_replay_uses_only_past_data():
    past = signals.observed("2026-07")
    assert past["as_of"]["production"] == "2026-07" and past["production"]["months"][-1] == "2026-07"
    assert "shipments_latest" not in past
    assert past["production"]["reading"] == "평년 범위"   # 7월까지는 일본 내 생산이 평년 범위 안이었다
    early = signals.observed("2025-06")
    assert early["excess"]["window"] is None


def test_scenarios_are_valid_and_carry_no_internal_defaults():
    doc = scenarios.load()
    assert scenarios.validate(doc, set(CARDS)) == []
    assert all("default" not in spec or spec["default"] is None for spec in doc["user_inputs"].values())
    assert len(doc["scenarios"]) >= 3
    params = scenarios.effective_params("C_late_and_long")
    assert params["rebound_start"] == "2027-07" and params["payback_months"] == 36 and params["domestic_share_down"] == 0.145
    changed = scenarios.effective_params("C_late_and_long", [{"param": "payback_months", "op": "mult", "value": 0.5},
                                                              {"param": "rebound_start", "op": "set", "value": "2027-10"}])
    assert changed["payback_months"] == 18 and changed["rebound_start"] == "2027-10"
    with pytest.raises(scenarios.ScenarioError):
        scenarios.effective_params("A_demand_holds", [{"param": "payback_ratio", "op": "set", "value": 1.5}])


def test_tools_specs_match_functions_and_never_raise():
    names = [s["name"] for s in tools.TOOL_SPECS]
    assert sorted(names) == sorted(tools._FUNCS) and len(set(names)) == len(names)
    for spec in tools.TOOL_SPECS:
        assert spec["parameters"]["additionalProperties"] is False
    assert "error" in tools.dispatch("no_such_tool")
    assert "error" in tools.dispatch("lookup_series", {"series_name": "nope"})
    assert "error" in tools.dispatch("run_forecast", {"scenario_id": "A_demand_holds", "lead_months": 9})
    look = tools.dispatch("lookup_series", '{"series_name": "jp_imports", "start": "2026-08", "partner": "China"}')
    assert [r["month"] for r in look["rows"]] == ["2026-08", "2026-09"] and look["citations"]
    assert tools.dispatch("observed_signals", {"as_of": "2026-07"})["as_of"]["production"] == "2026-07"
    listing = tools.dispatch("list_scenarios")
    assert {p["param"] for p in listing["parameters"]} >= {"payback_ratio", "rebound_start", "payback_months",
                                                          "domestic_share_up", "domestic_share_down"}
    assert isinstance(tools.dispatch("judge_now", {}), dict)   # 미구현이면 error, 구현되면 결과. 어느 쪽이든 예외는 없다
