"""① 전망 엔진 합격 기준 (make accept). 구현 전에는 NotImplementedError로 전부 실패한다.

계산식(docs/03_아키텍처.md 3절)에서 따라 나오는 성질만 본다. 기대값은 통계와 시나리오 파일에서 다시 계산하므로
가정 값을 바꿔도 테스트는 그대로 쓸 수 있다.
이 테스트는 참조 구현으로 검증하지 않았다. 명세와 어긋난다고 판단되면 테스트를 고치지 말고
docs/DECISIONS.md에 근거와 함께 적어 사람에게 넘긴다.
"""
import pytest

from sense27 import baseline, evidence, forecast, scenarios, series, signals

pytestmark = pytest.mark.contract

MONTHS = [f"2027-{m:02d}" for m in range(1, 13)]
BP, BS = baseline.monthly("production"), baseline.monthly("sales")
DOC = scenarios.load()
IDS = [s["id"] for s in DOC["scenarios"]]
REL = 1e-6


def chg(**kv):
    return [{"param": k, "op": "set", "value": v} for k, v in kv.items()]


def reduction(result, month):
    i = MONTHS.index(month)
    return result["baseline"][i] - result["production"][i]


def remaining_months():
    """마지막 실적 다음 달부터 선구매 종료 달(2027-03)까지."""
    last = max(series.meti("sales"))
    return series.month_range(series.shift(last, 1), series.parse_ym(DOC["window"]["prebuy_end"]))


@pytest.mark.parametrize("sid", IDS)
def test_shape(sid):
    r = forecast.run(sid)
    assert r["months"] == MONTHS and r["scenario"]["id"] == sid
    for key in ("baseline", "production", "index"):
        assert len(r[key]) == 12
    assert r["baseline"] == pytest.approx([BP[m] for m in range(1, 13)], rel=REL)
    assert r["index"] == pytest.approx([p / b * 100 for p, b in zip(r["production"], r["baseline"])], rel=REL)
    assert min(r["production"]) >= 0
    assert r["abs_index"] is None and r["abs_tonnes"] is None and r["lead_months"] is None
    assert r["year_total"]["production"] == pytest.approx(sum(r["production"]), rel=REL)
    assert r["year_total"]["index"] == pytest.approx(sum(r["production"]) / sum(r["baseline"]) * 100, rel=REL)
    assert r["scenario"]["params"] == scenarios.effective_params(sid)
    assert r["band"]["pct"] == r["scenario"]["params"]["band_pct"]
    assert r["as_of"] == "2026-09"


def test_excess_is_observed_part_plus_assumed_part():
    r = forecast.run("B_fast_from_april")
    p, d = r["scenario"]["params"], r["derived"]
    assert d["excess_observed"] == pytest.approx(signals.observed()["excess"]["sales_units"], abs=1)
    assert d["excess_remaining"] == pytest.approx(p["remaining_excess_rate"] * sum(BS[k[1]] for k in remaining_months()), rel=REL)
    assert d["excess_total"] == pytest.approx(d["excess_observed"] + d["excess_remaining"], rel=REL)
    assert d["prebuy_units"] == pytest.approx(p["payback_ratio"] * d["excess_total"], rel=REL)


@pytest.mark.parametrize("sid", IDS)
def test_months_before_april_follow_domestic_share_up(sid):
    r = forecast.run(sid)
    p = r["scenario"]["params"]
    for i, m in enumerate((1, 2, 3)):
        expected = BP[m] + p["domestic_share_up"] * p["remaining_excess_rate"] * BS[m]
        assert r["production"][i] == pytest.approx(expected, rel=REL)


def test_no_rebound_means_baseline_after_april():
    r = forecast.run("B_fast_from_april", chg(payback_ratio=0.0))
    assert r["production"][3:] == pytest.approx(r["baseline"][3:], rel=REL)
    assert r["derived"]["prebuy_units"] == 0 and r["derived"]["payback_window"] is None


def test_payback_is_conserved_and_follows_market_seasonality():
    r = forecast.run("B_fast_from_april", chg(rebound_start="2027-04", payback_months=9))
    p, d = r["scenario"]["params"], r["derived"]
    window = MONTHS[3:]                                   # 2027-04 ~ 2027-12, 아홉 달
    assert d["payback_window"] == ["2027-04", "2027-12"]
    assert min(r["production"]) > 0                       # 바닥에 닿지 않는 조건에서만 보존된다
    assert sum(reduction(r, m) for m in window) == pytest.approx(p["domestic_share_down"] * d["prebuy_units"], rel=REL)
    weight = lambda m: BS[int(m[5:])]
    assert reduction(r, "2027-06") / reduction(r, "2027-10") == pytest.approx(weight("2027-06") / weight("2027-10"), rel=REL)


def test_months_between_april_and_rebound_start_stay_at_baseline():
    r = forecast.run("C_late_and_long")
    assert r["scenario"]["params"]["rebound_start"] == "2027-07"
    assert r["production"][3:6] == pytest.approx(r["baseline"][3:6], rel=REL)
    assert reduction(r, "2027-07") > 0


def test_slower_payback_takes_less_each_month():
    fast = forecast.run("B_fast_from_april", chg(payback_months=12))
    slow = forecast.run("B_fast_from_april", chg(payback_months=36))
    for m in MONTHS[3:]:
        assert reduction(fast, m) > reduction(slow, m) > 0


def test_bigger_prebuy_means_deeper_rebound_but_same_run_up():
    small = forecast.run("B_fast_from_april", chg(payback_ratio=0.3))
    big = forecast.run("B_fast_from_april", chg(payback_ratio=0.7))
    assert small["production"][:3] == pytest.approx(big["production"][:3], rel=REL)
    for m in MONTHS[3:]:
        assert reduction(big, m) == pytest.approx(reduction(small, m) * 0.7 / 0.3, rel=REL)


def test_domestic_share_down_scales_the_rebound():
    a = forecast.run("B_fast_from_april", chg(domestic_share_down=0.1))
    b = forecast.run("B_fast_from_april", chg(domestic_share_down=0.2))
    for m in MONTHS[3:]:
        assert reduction(b, m) == pytest.approx(2 * reduction(a, m), rel=REL)


def test_production_never_goes_below_zero():
    r = forecast.run("B_fast_from_april", chg(payback_ratio=1.0, payback_months=6, domestic_share_down=0.5, rebound_start="2027-08"))
    assert min(r["production"]) == 0                      # 8~9월은 기준선이 낮아 바닥에 닿는다
    assert all(p >= 0 for p in r["production"])


def test_path_covers_until_march_2028_and_run_is_its_2027_slice():
    full = forecast.path("C_late_and_long")
    assert full["months"][0] == "2026-10" and full["months"][-1] == "2028-03" and len(full["months"]) == 18
    r = forecast.run("C_late_and_long")
    start = full["months"].index("2027-01")
    assert full["production"][start:start + 12] == pytest.approx(r["production"], rel=REL)
    oct_2026 = full["production"][0]
    p = r["scenario"]["params"]
    assert oct_2026 == pytest.approx(BP[10] + p["domestic_share_up"] * p["remaining_excess_rate"] * BS[10], rel=REL)


def test_path_as_of_uses_only_past_data():
    past = forecast.path("B_fast_from_april", as_of="2026-07")
    assert past["months"][0] == "2026-08"
    assert past["derived"]["excess_observed"] == pytest.approx(signals.observed("2026-07")["excess"]["sales_units"], abs=1)


@pytest.mark.parametrize("lead", [0, 1, 2, 3])
def test_abs_index_is_production_index_moved_earlier_by_lead(lead):
    r = forecast.run("B_fast_from_april", lead_months=lead)
    full = forecast.path("B_fast_from_april")
    start = full["months"].index("2027-01")
    assert r["lead_months"] == lead
    assert r["abs_index"] == pytest.approx(full["index"][start + lead:start + lead + 12], rel=REL)


def test_tonnes_only_when_user_gives_kg_per_unit():
    assert forecast.run("B_fast_from_april", lead_months=1)["abs_tonnes"] is None
    assert forecast.run("B_fast_from_april", kg_per_unit=3.0)["abs_tonnes"] is None
    r = forecast.run("B_fast_from_april", lead_months=0, kg_per_unit=3.0)
    assert r["abs_tonnes"] == pytest.approx([p * 3.0 / 1000 for p in r["production"]], rel=REL)


def test_what_if_is_two_runs_and_their_difference():
    changes = chg(rebound_start="2027-07")
    w = forecast.what_if("B_fast_from_april", changes, lead_months=2)
    before, after = forecast.run("B_fast_from_april", lead_months=2), forecast.run("B_fast_from_april", changes, lead_months=2)
    assert w["before"]["production"] == pytest.approx(before["production"], rel=REL)
    assert w["after"]["production"] == pytest.approx(after["production"], rel=REL)
    assert w["delta"]["production"] == pytest.approx([a - b for a, b in zip(after["production"], before["production"])], abs=1e-6)
    assert w["delta"]["year_total_pct"] == pytest.approx(sum(after["production"]) / sum(before["production"]) * 100 - 100, abs=1e-6)
    assert w["changed"] == [{"param": "rebound_start", "before": "2027-04", "after": "2027-07"}]


def test_compare_covers_every_scenario():
    c = forecast.compare()
    assert [s["id"] for s in c["scenarios"]] == IDS and c["months"] == MONTHS
    for i in range(12):
        values = [s["index"][i] for s in c["scenarios"]]
        assert c["spread"][i] == pytest.approx([min(values), max(values)], rel=REL)
    for s in c["scenarios"]:
        band = scenarios.effective_params(s["id"])["band_pct"]
        below = [m for m, v in zip(MONTHS, s["index"]) if v < 100 - band]
        assert s["first_month_below_band"] == (below[0] if below else None)


def test_assumptions_and_evidence_are_reported():
    r = forecast.run("C_late_and_long")
    listed = {a["param"]: a for a in r["assumptions"]}
    assert set(listed) == set(DOC["parameters"])
    for name, spec in DOC["parameters"].items():
        assert listed[name]["kind"] == spec["kind"] and listed[name]["verified"] == spec.get("verified")
        assert listed[name]["value"] == r["scenario"]["params"][name]
    known = {c["id"] for c in evidence.load_evidence()}
    assert r["evidence"] and set(r["evidence"]) <= known
    assert r["notes"]


def test_deterministic_and_rejects_out_of_range_changes():
    assert forecast.run("D_small_fast", lead_months=2) == forecast.run("D_small_fast", lead_months=2)
    with pytest.raises(ValueError):
        forecast.run("D_small_fast", chg(payback_months=100))
    with pytest.raises(ValueError):
        forecast.run("no_such_scenario")
