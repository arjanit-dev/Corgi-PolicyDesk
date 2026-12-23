"""Financial edge cases A–J, run through the real API and PostgreSQL.

Every scenario ends with a full reconciliation (levels 1 and 2), so each one also proves the
ledger, the coverage revisions and the payment records still agree with each other.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.finance import period_premium


def _correct(world, pid: str, cov_id: str, effective: str, *, ack: bool = True, reason: str = "Corrected date"):
    version = world.broker_policy(pid)["lock_version"]
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cov_id}/corrections", world.broker,
                   {"effective_date": effective, "reason": reason, "expected_version": version,
                    "acknowledged_no_known_losses": ack})
    assert r.status_code == 201, r.text
    return r.json()


def _reconciled(world, pid: str) -> dict:
    r = world.get(f"/api/broker/policies/{pid}/reconciliation", world.broker)
    assert r.status_code == 200, r.text
    rec = r.json()
    bad = [c for lvl in rec["levels"][:2] for c in lvl["checks"] if c["status"] != "reconciled"]
    assert not bad, bad
    return rec


def _cyber_policy(world, *, pay_cyber: int | None = 20_000):
    """Base $3,650 (paid) + Cyber $730/yr from Sep 23 = $200, optionally paid."""
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    cyber = world.coverage(world.add_cyber(pid), "cyber_liability")
    if pay_cyber:
        world.pay_simulated(pid, amount=pay_cyber)
    return pid, cyber["id"]


def _balance(world, pid: str) -> int:
    return world.broker_policy(pid)["financials"]["balance_cents"]


def _adjustments(world, pid: str) -> list[tuple[str, int]]:
    return [(e["entry_type"], e["amount_cents"]) for e in world.broker_policy(pid)["ledger"]
            if e["entry_type"] in ("debit_adjustment", "credit_adjustment")]


def test_scenario_a_interview_correction(world):
    pid, cov = _cyber_policy(world)
    _correct(world, pid, cov, "2026-09-16")
    assert _adjustments(world, pid) == [("debit_adjustment", 1_400)]
    assert _balance(world, pid) == 1_400
    _reconciled(world, pid)


def test_scenario_b_second_correction_is_measured_against_the_latest_position(world):
    pid, cov = _cyber_policy(world)
    _correct(world, pid, cov, "2026-09-16")            # 107 days: $214, +$14
    _correct(world, pid, cov, "2026-09-18")            # 105 days: $210, -$4
    assert _adjustments(world, pid) == [("debit_adjustment", 1_400), ("credit_adjustment", -400)]
    assert world.coverage(world.broker_policy(pid), "cyber_liability")["premium_cents"] == 21_000
    assert _balance(world, pid) == 1_000  # only $200 was paid for the cyber coverage
    _reconciled(world, pid)


def test_scenario_c_correction_after_full_payment_leaves_a_credit(world):
    pid, cov = _cyber_policy(world)
    _correct(world, pid, cov, "2026-09-16")
    world.pay_simulated(pid)                           # customer pays the $14: $214 paid in total
    _correct(world, pid, cov, "2026-09-28")            # 95 days: $190, -$24
    assert _adjustments(world, pid)[-1] == ("credit_adjustment", -2_400)
    assert _balance(world, pid) == -2_400
    assert world.portal_policy(pid)["credit_cents"] == 2_400
    _reconciled(world, pid)


def test_scenario_d_partial_payment_then_correction(world):
    pid, cov = _cyber_policy(world, pay_cyber=15_000)  # paid $150 of $200
    assert _balance(world, pid) == 5_000
    _correct(world, pid, cov, "2026-09-16")
    assert _balance(world, pid) == 6_400               # $50 unpaid + $14 adjustment
    _reconciled(world, pid)


def test_scenario_e_fractional_cents_use_rounded_positions_not_rounded_daily_rate(world):
    # $350/yr is $0.9589.../day. 335 days -> $321.2329 -> $321.23; 342 days -> $327.9452 -> $327.95.
    assert period_premium(35_000, date(2026, 1, 31), date(2027, 1, 1)).premium_cents == 32_123
    assert period_premium(35_000, date(2026, 1, 24), date(2027, 1, 1)).premium_cents == 32_795
    pid = world.issue_interview_policy()["id"]
    r = world.post(f"/api/broker/policies/{pid}/coverages", world.broker, {
        "coverage": {"code": "equipment_breakdown", "annual_premium_cents": 35_000},
        "effective_date": "2026-01-31", "reason": "Added equipment breakdown",
    })
    assert r.status_code == 201, r.text
    cov = world.coverage(r.json(), "equipment_breakdown")
    assert (cov["covered_days"], cov["premium_cents"]) == (335, 32_123)
    _correct(world, pid, cov["id"], "2026-01-24")
    assert _adjustments(world, pid) == [("debit_adjustment", 672)]  # 32_795 - 32_123
    _reconciled(world, pid)


def test_scenario_f_cancellation_offsets_outstanding_debt_before_refunding(world):
    # 100-day policy at $3,650/yr ($10/day): $1,000 premium. $600 paid, cancelled after 30 days.
    r = world.post("/api/broker/policies", world.broker, {
        "customer_id": str(world.customer_a.id), "product_code": "BOP",
        "start_date": "2026-01-01", "end_date": "2026-04-11",
        "base_coverage": {"code": "general_liability", "annual_premium_cents": 365_000},
    })
    pid = r.json()["id"]
    assert r.json()["financials"]["balance_cents"] == 100_000
    world.pay_simulated(pid, amount=60_000)
    r = world.client.post(f"/api/broker/policies/{pid}/cancellation/preview",
                          json={"cancellation_date": "2026-01-31"}, headers=world.broker)
    preview = r.json()
    assert preview["total_unearned_cents"] == 70_000
    assert preview["balance_before_cents"] == 40_000
    assert preview["balance_after_cents"] == -30_000
    assert preview["refund"]["refundable_cents"] == 30_000
    r = world.post(f"/api/broker/policies/{pid}/cancellation", world.broker,
                   {"cancellation_date": "2026-01-31", "reason": "Insured closed the location",
                    "expected_version": preview["expected_version"], "issue_refund": True})
    assert r.status_code == 201, r.text
    assert _balance(world, pid) == 0
    refunds = world.broker_policy(pid)["refunds"]
    assert [x["amount_cents"] for x in refunds] == [30_000]
    _reconciled(world, pid)


def test_scenario_g_refund_is_split_newest_payment_first_and_capped(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid, amount=100_000)           # payment A
    world.pay_simulated(pid, amount=20_000)            # payment B (newer)
    r = world.client.post(f"/api/broker/policies/{pid}/cancellation/preview",
                          json={"cancellation_date": "2026-01-01"}, headers=world.broker)
    preview = r.json()
    # Cancelled on day one: the whole $3,650 is credited, which cancels the $2,450 still unpaid;
    # only the $1,200 actually paid is refundable, newest payment first.
    assert preview["refund"]["refundable_cents"] == 120_000
    assert [(a["amount_cents"], a["payment_amount_cents"]) for a in preview["refund_allocation"]] == [
        (20_000, 20_000), (100_000, 100_000)]
    world.post(f"/api/broker/policies/{pid}/cancellation", world.broker,
               {"cancellation_date": "2026-01-01", "reason": "Flat cancellation",
                "expected_version": preview["expected_version"], "issue_refund": False})
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"amount_cents": 35_000, "reason": "Part 1"})
    assert r.status_code == 201, r.text
    refunds = sorted(world.broker_policy(pid)["refunds"], key=lambda x: x["amount_cents"])
    assert [x["amount_cents"] for x in refunds] == [15_000, 20_000]  # B fully ($200), then A ($150)
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"amount_cents": 85_001, "reason": "Too much"})
    assert r.status_code == 422
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"amount_cents": 85_000, "reason": "Rest"})
    assert r.status_code == 201, r.text
    assert _balance(world, pid) == 0  # the whole $1,200 paid has gone back; nothing more is owed either way
    r = world.get(f"/api/broker/policies/{pid}/refunds/preview", world.broker)
    assert r.json()["refundable_cents"] == 0
    _reconciled(world, pid)


def test_scenario_h_pending_payment_during_correction(world):
    pid, cov = _cyber_policy(world, pay_cyber=None)    # $200 owed
    r = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "simulated"})
    pending = r.json()
    assert pending["amount_cents"] == 20_000
    _correct(world, pid, cov, "2026-09-16")            # balance $214 while the $200 is in flight
    assert _balance(world, pid) == 21_400
    r = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "simulated"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "payment_in_progress"
    r = world.client.post(f"/api/portal/payments/{pending['id']}/simulate", json={"outcome": "succeeded"},
                          headers=world.maya)
    assert r.status_code == 200
    assert _balance(world, pid) == 1_400               # only the new $14 is still due
    rec = _reconciled(world, pid)
    assert rec["totals"]["pending_payments"] == 0


def test_scenario_i_payment_completing_after_cancellation_becomes_refundable_credit(world):
    pid = world.issue_interview_policy()["id"]
    r = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "simulated"})
    pending = r.json()
    r = world.client.post(f"/api/broker/policies/{pid}/cancellation/preview",
                          json={"cancellation_date": "2026-04-11"}, headers=world.broker)
    preview = r.json()
    assert preview["pending_payments"] == 1 and preview["warnings"]
    world.post(f"/api/broker/policies/{pid}/cancellation", world.broker,
               {"cancellation_date": "2026-04-11", "reason": "Closed", "expected_version": preview["expected_version"],
                "issue_refund": False})
    assert _balance(world, pid) == 100_000             # 100 days earned, nothing paid yet
    world.client.post(f"/api/portal/payments/{pending['id']}/simulate", json={"outcome": "succeeded"},
                      headers=world.maya)
    assert _balance(world, pid) == 100_000 - 365_000   # paid the full $3,650 after cancelling
    r = world.get(f"/api/broker/policies/{pid}/refunds/preview", world.broker)
    assert r.json()["refundable_cents"] == 265_000
    _reconciled(world, pid)


def test_scenario_j_zero_value_correction_keeps_the_revision_but_posts_nothing(world):
    # Dates and rate both corrected: 100 days at $730/yr and 50 days at $1,460/yr are both $200.
    pid, cov = _cyber_policy(world)
    entries_before = len(world.broker_policy(pid)["ledger"])
    version = world.broker_policy(pid)["lock_version"]
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cov}/corrections", world.broker,
                   {"effective_date": "2026-11-12", "annual_premium_cents": 146_000, "reason": "Rate and date corrected",
                    "expected_version": version})
    assert r.status_code == 201, r.text
    policy = r.json()
    cyber = world.coverage(policy, "cyber_liability")
    assert cyber["covered_days"] == 50 and cyber["premium_cents"] == 20_000
    assert len(policy["ledger"]) == entries_before     # no zero-value adjustment entry
    assert _balance(world, pid) == 0                   # nothing to pay, no payment request
    assert [r["revision_number"] for r in cyber["revisions"]] == [1, 2]
    events = [e["event_type"] for e in policy["timeline"]] if "timeline" in policy else []
    assert not events or "coverage_corrected" in events
    _reconciled(world, pid)


def test_retroactive_correction_requires_known_loss_acknowledgment(world):
    pid, cov = _cyber_policy(world)
    version = world.broker_policy(pid)["lock_version"]
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cov}/corrections", world.broker,
                   {"effective_date": "2026-09-16", "reason": "Earlier", "expected_version": version})
    assert r.status_code == 422 and r.json()["error"]["code"] == "loss_acknowledgment_required"
    assert _balance(world, pid) == 0
    # Moving the date later shortens coverage and needs no acknowledgment.
    _correct(world, pid, cov, "2026-09-30", ack=False)
    revision = world.coverage(world.broker_policy(pid), "cyber_liability")["revisions"][-1]
    assert revision["revision_number"] == 2


def test_stale_preview_from_another_broker_is_rejected(world):
    pid, cov = _cyber_policy(world)
    preview = world.client.post(f"/api/broker/policies/{pid}/coverages/{cov}/corrections/preview",
                                json={"effective_date": "2026-09-16"}, headers=world.broker).json()
    _correct(world, pid, cov, "2026-09-20", reason="Another broker corrected first")
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cov}/corrections", world.broker,
                   {"effective_date": "2026-09-16", "reason": "Outdated preview", "acknowledged_no_known_losses": True,
                    "expected_version": preview["expected_version"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_preview"
    assert _adjustments(world, pid) == [("debit_adjustment", 600)]


def test_correction_still_works_after_the_policy_term_has_ended(world):
    r = world.post("/api/broker/policies", world.broker, {
        "customer_id": str(world.customer_a.id), "product_code": "BOP",
        "start_date": "2025-01-01", "end_date": "2026-01-01",
        "base_coverage": {"code": "general_liability", "annual_premium_cents": 365_000},
    })
    pid = r.json()["id"]
    world.pay_simulated(pid)
    cyber = world.coverage(world.add_cyber(pid, effective="2025-09-23"), "cyber_liability")
    world.pay_simulated(pid)
    _correct(world, pid, cyber["id"], "2025-09-16")
    assert world.broker_policy(pid)["display_status"] == "expired"
    assert _balance(world, pid) == 1_400
    _reconciled(world, pid)


@pytest.mark.parametrize("effective,expected", [("2026-09-16", 1_400), ("2026-09-23", 0), ("2026-09-30", -1_400),
                                                ("2026-09-01", 4_400), ("2026-12-31", -19_800)])
def test_preview_equals_committed_result(world, effective, expected):
    pid, cov = _cyber_policy(world)
    if effective == "2026-09-23":
        r = world.client.post(f"/api/broker/policies/{pid}/coverages/{cov}/corrections/preview",
                              json={"effective_date": effective}, headers=world.broker)
        assert r.status_code == 422  # nothing to correct
        return
    preview = world.client.post(f"/api/broker/policies/{pid}/coverages/{cov}/corrections/preview",
                                json={"effective_date": effective}, headers=world.broker).json()
    assert preview["adjustment_cents"] == expected
    _correct(world, pid, cov, effective)
    assert _balance(world, pid) == preview["balance_after_cents"] == expected
