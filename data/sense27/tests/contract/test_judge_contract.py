"""② 판정 도구 합격 기준 (make accept). 구현 전에는 NotImplementedError로 전부 실패한다.

규칙은 docs/03_아키텍처.md 4절. forecast.py가 먼저 구현돼 있어야 한다.
이 테스트는 참조 구현으로 검증하지 않았다. 명세와 어긋난다고 판단되면 테스트를 고치지 말고
docs/DECISIONS.md에 근거와 함께 적어 사람에게 넘긴다.
"""
import pytest

from sense27 import forecast, judge, scenarios, series, signals

pytestmark = pytest.mark.contract

DOC = scenarios.load()
IDS = [s["id"] for s in DOC["scenarios"]]
REBOUND_AXES = {"payback_ratio", "rebound_start", "payback_months", "domestic_share_down"}
OBSERVED_AXES = {"remaining_excess_rate", "domestic_share_up"}


def later(month: str, n: int) -> str:
    return series.ym(series.shift(series.parse_ym(month), n))


def hint_changes(as_of=None) -> list[dict]:
    """관측되는 두 가정은 시나리오 파일의 값이 아니라 그 시점의 관측값으로 둔다(허용 범위로 자름)."""
    excess = signals.observed(as_of)["excess"]

    def clamp(name, value):
        lo, hi = DOC["parameters"][name]["range"]
        return max(lo, min(hi, value))

    return [{"param": "remaining_excess_rate", "op": "set", "value": clamp("remaining_excess_rate", excess["sales_excess_rate_last3"])},
            {"param": "domestic_share_up", "op": "set", "value": clamp("domestic_share_up", excess["domestic_share"])}]


def path(scenario_id, extra=None, as_of=None) -> dict:
    return forecast.path(scenario_id, hint_changes(as_of) + (extra or []), as_of=as_of)


def window_mean(p: dict, first_month: str) -> float:
    i = p["months"].index(first_month)
    return sum(p["index"][i:i + 3]) / 3


def expected_action(window_index: float, band: float) -> str:
    return "앞당김" if window_index >= 100 + band else "축소" if window_index <= 100 - band else "유지"


def test_structure_and_passthrough_of_observed_signals():
    j = judge.now(lead_months=2)
    assert j["observed"] == signals.observed() and j["as_of"] == j["observed"]["as_of"]
    assert j["order_month"] == later(j["as_of"]["production"], 2)     # 생산 최신 달 + 공표 시차 2개월
    assert [s["id"] for s in j["scenarios"]] == IDS
    assert j["lead_months"] == 2 and j["needs"] == []
    assert j["evidence"] and j["notes"]


def test_without_lead_months_it_asks_instead_of_judging():
    j = judge.now()
    assert j["needs"] == ["lead_months"] and j["decision"]["now"] is None
    assert all(s["action_now"] is None and s["window_index"] is None for s in j["scenarios"])
    assert j["indistinguishable"]                          # 판별 상태는 발주시차 없이도 말할 수 있다


@pytest.mark.parametrize("lead", [0, 1, 2, 3])
def test_action_follows_three_month_window_and_band(lead):
    j = judge.now(lead_months=lead)
    first = later(j["order_month"], lead)
    for s in j["scenarios"]:
        band = scenarios.effective_params(s["id"])["band_pct"]
        mean = window_mean(path(s["id"]), first)
        assert s["window_index"] == pytest.approx(mean, rel=1e-6)
        assert s["action_now"] == expected_action(mean, band) and s["action_now"] in judge.ACTIONS


def test_rebound_cannot_be_told_apart_yet():
    j = judge.now(lead_months=2)
    axes = {a["param"]: a for a in j["axes"]}
    assert set(axes) >= REBOUND_AXES | OBSERVED_AXES
    for name in REBOUND_AXES:
        assert axes[name]["status"] == "구분 불가" and axes[name]["observed_hint"] is None
        assert axes[name]["distinguishable_from"] == "2027-06"   # 2027년 4월 생산이 공표되는 달
    excess = j["observed"]["excess"]
    for name, hint in (("remaining_excess_rate", excess["sales_excess_rate_last3"]), ("domestic_share_up", excess["domestic_share"])):
        assert axes[name]["status"] == "관측으로 좁혀짐" and axes[name]["observed_hint"] == hint
    # 정의된 시나리오는 반동 쪽 가정만 서로 다르다 → 지금은 전부 한 묶음이다
    assert len(j["indistinguishable"]) == 1 and sorted(j["indistinguishable"][0]) == sorted(IDS)
    assert all(s["compatible"] for s in j["scenarios"])
    distances = [s["distance"] for s in j["scenarios"]]
    assert distances == pytest.approx([distances[0]] * len(distances))


def test_pairs_become_distinguishable_only_after_april_data():
    j = judge.now(lead_months=2)
    pairs = {tuple(sorted(d["pair"])): d for d in j["distinguishable_from"]}
    assert len(pairs) == len(IDS) * (len(IDS) - 1) // 2
    for d in pairs.values():
        if d["first_diff_month"] is None:                  # 계산 구간 안에서 판정 폭만큼 벌어지지 않는 쌍
            assert d["data_available"] is None
            continue
        assert d["first_diff_month"] >= "2027-04"
        assert d["data_available"] == later(d["first_diff_month"], 2)
        a, b = (path(i) for i in d["pair"])
        i = a["months"].index(d["first_diff_month"])
        band = scenarios.effective_params(d["pair"][0])["band_pct"]
        assert abs(a["index"][i] - b["index"][i]) > band
        assert all(abs(x - y) <= band for x, y in zip(a["index"][:i], b["index"][:i]))


def test_scenarios_agree_now_because_run_up_is_shared():
    j = judge.now(lead_months=2)
    actions = {s["action_now"] for s in j["scenarios"]}
    assert len(actions) == 1                                # 2027년 1~3월 경로는 모든 시나리오가 같다
    assert j["decision"]["now"] == actions.pop() and sorted(j["decision"]["agreed_by"]) == sorted(IDS)
    assert j["decision"]["basis"]


def test_decision_is_split_when_scenarios_disagree():
    j = judge.now(lead_months=3, changes=[{"param": "domestic_share_down", "op": "set", "value": 0.45},
                                          {"param": "band_pct", "op": "set", "value": 5}])
    actions = {s["action_now"] for s in j["scenarios"]}
    if len(actions) > 1:                                    # 발주시차 3개월이면 판정 구간에 2027년 4월이 들어간다
        assert j["decision"]["now"] == "갈림" and j["decision"]["agreed_by"] == []


def test_reduce_order_from_is_first_order_month_whose_window_falls_below_band():
    extra = [{"param": "domestic_share_down", "op": "set", "value": 0.45}]
    lead = 2
    j = judge.now(lead_months=lead, changes=extra)
    by_id = {s["id"]: s for s in j["scenarios"]}
    assert by_id["A_demand_holds"]["reduce_order_from"] is None       # 반동이 없으면 줄일 달도 없다
    p = path("B_fast_from_april", extra)
    band = scenarios.effective_params("B_fast_from_april", extra)["band_pct"]
    expected, order = None, j["order_month"]
    while later(order, lead + 2) <= p["months"][-1]:
        if window_mean(p, later(order, lead)) <= 100 - band:
            expected = order
            break
        order = later(order, 1)
    assert expected is not None
    assert by_id["B_fast_from_april"]["reduce_order_from"] == expected


def test_as_of_replays_a_past_judgement_with_what_was_known_then():
    j = judge.now(lead_months=2, as_of="2026-07")
    assert j["as_of"]["production"] == "2026-07" and j["order_month"] == "2026-09"
    assert j["observed"] == signals.observed("2026-07")
    s = j["scenarios"][0]
    assert s["window_index"] == pytest.approx(window_mean(path(s["id"], as_of="2026-07"), "2026-11"), rel=1e-6)


def test_replay_reports_each_month_and_where_the_call_changed():
    r = judge.replay("2026-05", "2026-09", lead_months=2)
    assert [s["as_of"] for s in r["steps"]] == ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09"]
    for s in r["steps"]:
        obs = signals.observed(s["as_of"])["production"]
        assert s["production_index"] == obs["index"] and s["reading"] == obs["reading"]
        assert s["decision"] == judge.now(lead_months=2, as_of=s["as_of"])["decision"]["now"]
    expected = [{"as_of": b["as_of"], "from": a["decision"], "to": b["decision"]}
                for a, b in zip(r["steps"], r["steps"][1:]) if a["decision"] != b["decision"]]
    assert r["changes"] == expected


def test_deterministic():
    assert judge.now(lead_months=1) == judge.now(lead_months=1)
