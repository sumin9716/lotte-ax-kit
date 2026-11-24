from sense27 import judge


def test_user_override_is_conditional_only_when_it_changes_the_effective_value():
    base = judge.now(lead_months=2)
    observed = base["observed"]["excess"]["domestic_share"]
    override = {"param": "domestic_share_up", "op": "set", "value": 0.4}
    changed = judge.now(lead_months=2, changes=[override])
    assert all(not row["compatible"] for row in changed["scenarios"])
    assert "사용자 가정에 따른 조건부" in changed["decision"]["basis"]
    assert "관측" in changed["decision"]["basis"]

    restored = judge.now(lead_months=2, changes=[override, {**override, "value": observed}])
    assert restored["decision"] == base["decision"]
    assert all(row["compatible"] for row in restored["scenarios"])


def test_before_excess_is_observed_it_leaves_pairwise_dates_and_decision_open():
    early = judge.now(lead_months=2, as_of="2025-06")
    assert set(early["needs"]) == {"remaining_excess_rate", "domestic_share_up"}
    assert early["decision"]["now"] is None
    assert all(row["distance"] is None for row in early["scenarios"])
    assert all(pair["data_available"] is None for pair in early["distinguishable_from"])


def test_replay_labels_the_order_month_separately_from_the_observation():
    july, august = judge.replay("2026-07", "2026-08", lead_months=2)["steps"]
    assert (july["as_of"], july["order_month"]) == ("2026-07", "2026-09")
    assert (august["as_of"], august["order_month"]) == ("2026-08", "2026-10")
