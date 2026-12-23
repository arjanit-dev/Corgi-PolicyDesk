"""End-to-end API test of the exact interview scenario, then further corrections and cancellation."""

from __future__ import annotations

import uuid


def _types(ledger):
    return [(e["entry_type"], e["amount_cents"]) for e in ledger]


def test_full_lifecycle_with_14_dollar_correction(world):
    # Broker creates a customer and grants portal access.
    r = world.post("/api/broker/customers", world.broker, {
        "legal_name": "Lakeside Florists LLC", "industry": "Retail", "contact_name": "Ivy Park",
        "email": "ivy@lakeside.example", "state": "WA", "postal_code": "98101",
    })
    assert r.status_code == 201, r.text
    customer_id = r.json()["id"]
    r = world.post(f"/api/broker/customers/{customer_id}/portal-access", world.broker,
                   {"email": "ivy@test.example", "password": "Lakeside-Pass-1", "full_name": "Ivy Park"})
    assert r.status_code == 201, r.text
    login = world.client.post("/api/auth/login", json={"email": "ivy@test.example", "password": "Lakeside-Pass-1"})
    ivy = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Broker issues the policy: Jan 1 2026 -> Jan 1 2027 (exclusive), $3,650.
    r = world.post("/api/broker/policies", world.broker, {
        "customer_id": customer_id, "product_code": "BOP", "start_date": "2026-01-01", "end_date": "2027-01-01",
        "base_coverage": {"code": "general_liability", "annual_premium_cents": 365_000},
    })
    assert r.status_code == 201, r.text
    policy = r.json()
    pid = policy["id"]
    assert policy["financials"]["balance_cents"] == 365_000

    # Customer sees it and pays the premium.
    assert world.portal_policy(pid, ivy)["outstanding_cents"] == 365_000
    world.pay_simulated(pid, ivy)

    # Broker adds Cyber Liability on Sep 23 ($730/yr = $2/day, 100 days = $200); customer pays.
    policy = world.add_cyber(pid)
    cyber = world.coverage(policy, "cyber_liability")
    assert cyber["covered_days"] == 100 and cyber["premium_cents"] == 20_000
    world.pay_simulated(pid, ivy)
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0

    # Three weeks later: the broker previews the correction to Sep 16.
    r = world.client.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections/preview",
                          json={"effective_date": "2026-09-16"}, headers=world.broker)
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["original_effective_date"] == "2026-09-23"
    assert preview["revised_effective_date"] == "2026-09-16"
    assert (preview["original_days"], preview["revised_days"]) == (100, 107)
    assert (preview["original_premium_cents"], preview["revised_premium_cents"]) == (20_000, 21_400)
    assert preview["premium_position_cents"] == 20_000
    assert preview["adjustment_cents"] == 1_400
    assert preview["balance_after_cents"] == 1_400
    assert preview["revised_formula"].startswith("$730.00 × 107 days / 365")
    assert "additional charge of $14.00" in preview["explanation"]

    # The reviewer may try other dates in the preview: nothing is persisted by previews.
    r = world.client.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections/preview",
                          json={"effective_date": "2026-09-01"}, headers=world.broker)
    assert r.json()["adjustment_cents"] == 22 * 200  # 122 days -> $244, +$44
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0

    # Confirm the correction.
    key = uuid.uuid4().hex
    assert preview["requires_loss_acknowledgment"] is True
    body = {"effective_date": "2026-09-16", "reason": "Broker found the coverage began a week earlier",
            "expected_version": preview["expected_version"], "acknowledged_no_known_losses": True}
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker, body, key=key)
    assert r.status_code == 201, r.text
    policy = r.json()

    # Statement preserves every original line and shows the correction separately.
    assert _types(policy["ledger"]) == [
        ("charge", 365_000), ("payment", -365_000), ("charge", 20_000), ("payment", -20_000),
        ("debit_adjustment", 1_400),
    ]
    adj = policy["ledger"][-1]
    assert adj["related_entry_id"] == policy["ledger"][2]["id"]  # references the original $200 charge
    assert adj["created_by"] == "Avery Brooks"
    assert adj["calculation"]["reason"] == "Broker found the coverage began a week earlier"
    assert policy["financials"]["outstanding_cents"] == 1_400
    revisions = world.coverage(policy, "cyber_liability")["revisions"]
    assert [(rv["revision_number"], rv["effective_date"], rv["premium_cents"]) for rv in revisions] == [
        (1, "2026-09-23", 20_000), (2, "2026-09-16", 21_400)]

    # Replaying the same request (same Idempotency-Key) does not charge $14 twice.
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker, body, key=key)
    assert r.status_code == 201
    assert r.json()["financials"]["balance_cents"] == 1_400
    # A *new* request based on the old preview is rejected as stale.
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker, body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_preview"

    # Customer sees the $14 with a plain-language explanation.
    portal = world.portal_policy(pid, ivy)
    assert portal["outstanding_cents"] == 1_400
    assert "audit" not in portal
    explanation = portal["ledger"][-1]["customer_explanation"]
    assert "7 days earlier" in explanation and "At $2.00 per day" in explanation and "$14.00" in explanation
    world.pay_simulated(pid, ivy)
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0

    # A second correction (Sep 16 -> Sep 20) is measured against the latest position ($214): -$8 credit.
    version = world.broker_policy(pid)["lock_version"]
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker,
                   {"effective_date": "2026-09-20", "reason": "Signed application shows Sep 20",
                    "expected_version": version})
    assert r.status_code == 201, r.text
    policy = r.json()
    assert policy["ledger"][-1]["entry_type"] == "credit_adjustment"
    assert policy["ledger"][-1]["amount_cents"] == -800
    assert policy["financials"]["balance_cents"] == -800  # customer credit

    # Cancel on Oct 1 2026 with refund.
    r = world.client.post(f"/api/broker/policies/{pid}/cancellation/preview",
                          json={"cancellation_date": "2026-10-01"}, headers=world.broker)
    assert r.status_code == 200, r.text
    cp = r.json()
    base_line, cyber_line = cp["lines"]
    assert (base_line["used_days"], base_line["earned_premium_cents"], base_line["unearned_premium_cents"]) == (273, 273_000, 92_000)
    assert (cyber_line["used_days"], cyber_line["earned_premium_cents"], cyber_line["unearned_premium_cents"]) == (11, 2_200, 18_400)
    assert cp["balance_before_cents"] == -800
    assert cp["balance_after_cents"] == -800 - 92_000 - 18_400
    assert cp["refund"]["refundable_cents"] == 111_200

    r = world.post(f"/api/broker/policies/{pid}/cancellation", world.broker, {
        "cancellation_date": "2026-10-01", "reason": "Insured closed the business",
        "expected_version": cp["expected_version"], "issue_refund": True,
    })
    assert r.status_code == 201, r.text
    final = r.json()
    assert final["status"] == "cancelled"
    # Allocated newest payment first: the $14, the $200, then $898 of the original $3,650.
    assert [(x["status"], x["amount_cents"]) for x in final["refunds_issued"]] == [
        ("succeeded", 1_400), ("succeeded", 20_000), ("succeeded", 89_800)]
    fin = final["financials"]
    assert fin["balance_cents"] == 0
    # Reconciliation: earned premium == what the customer finally paid net of refunds.
    assert fin["net_premium_cents"] == 273_000 + 2_200
    assert fin["net_paid_cents"] == fin["net_premium_cents"]
    # Nothing left to refund; a second refund request is rejected.
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "Duplicate attempt"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "nothing_refundable"
    # And the policy cannot be cancelled twice or corrected after cancellation.
    r = world.post(f"/api/broker/policies/{pid}/cancellation", world.broker, {
        "cancellation_date": "2026-10-01", "reason": "again", "expected_version": final["lock_version"]})
    assert r.status_code == 409
    r = world.client.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections/preview",
                          json={"effective_date": "2026-09-10"}, headers=world.broker)
    assert r.status_code == 422


def test_seven_day_later_correction_credits_customer(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    cyber = world.coverage(world.add_cyber(pid), "cyber_liability")
    world.pay_simulated(pid)
    version = world.broker_policy(pid)["lock_version"]
    r = world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker,
                   {"effective_date": "2026-09-30", "reason": "Started a week later", "expected_version": version})
    assert r.status_code == 201
    p = r.json()
    assert p["ledger"][-1]["entry_type"] == "credit_adjustment" and p["ledger"][-1]["amount_cents"] == -1_400
    assert p["financials"]["credit_cents"] == 1_400
    # The credit is refundable to the original payment.
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "Refund correction credit"})
    assert r.status_code == 201 and r.json()[0]["amount_cents"] == 1_400
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0


def test_correction_validation(world):
    policy = world.issue_interview_policy()
    pid = policy["id"]
    cyber = world.coverage(world.add_cyber(pid), "cyber_liability")
    url = f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections/preview"
    for bad in ("2025-12-31", "2027-01-01", "2027-02-01"):
        r = world.client.post(url, json={"effective_date": bad}, headers=world.broker)
        assert r.status_code == 422, bad
    # Same date and premium = no change.
    r = world.client.post(url, json={"effective_date": "2026-09-23"}, headers=world.broker)
    assert r.status_code == 422
    # Missing reason / version / idempotency key are rejected.
    r = world.client.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections",
                          json={"effective_date": "2026-09-16", "expected_version": 1}, headers=world.broker)
    assert r.status_code == 422
    r = world.client.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections",
                          json={"effective_date": "2026-09-16", "reason": "valid reason", "expected_version": 2,
                                "acknowledged_no_known_losses": True},
                          headers=world.broker)
    assert r.status_code == 422 and r.json()["error"]["code"] == "idempotency_key_required"
    # Base coverage cannot start after an additional coverage.
    base = world.coverage(world.broker_policy(pid), "general_liability")
    r = world.client.post(f"/api/broker/policies/{pid}/coverages/{base['id']}/corrections/preview",
                          json={"effective_date": "2026-10-01"}, headers=world.broker)
    assert r.status_code == 422


def test_base_coverage_start_date_correction_moves_policy_start(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    base = world.coverage(world.broker_policy(pid), "general_liability")
    r = world.post(f"/api/broker/policies/{pid}/coverages/{base['id']}/corrections", world.broker,
                   {"effective_date": "2026-01-11", "reason": "Policy actually bound on Jan 11",
                    "expected_version": world.broker_policy(pid)["lock_version"]})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["start_date"] == "2026-01-11"
    assert p["ledger"][-1]["amount_cents"] == -10_000  # 10 days × $10
    assert p["financials"]["credit_cents"] == 10_000


def test_add_coverage_rules(world):
    pid = world.issue_interview_policy()["id"]
    world.add_cyber(pid)
    # Same coverage twice is rejected.
    r = world.post(f"/api/broker/policies/{pid}/coverages", world.broker, {
        "coverage": {"code": "cyber_liability"}, "effective_date": "2026-10-01", "reason": "again"})
    assert r.status_code == 422
    # Outside the term.
    r = world.post(f"/api/broker/policies/{pid}/coverages", world.broker, {
        "coverage": {"code": "equipment_breakdown"}, "effective_date": "2027-01-01", "reason": "late"})
    assert r.status_code == 422
    # Base coverage cannot be added as additional; unknown codes rejected.
    for code in ("general_liability", "flood"):
        r = world.post(f"/api/broker/policies/{pid}/coverages", world.broker, {
            "coverage": {"code": code}, "effective_date": "2026-10-01", "reason": "nope"})
        assert r.status_code == 422, code
    # Floats are rejected for money.
    r = world.post(f"/api/broker/policies/{pid}/coverages", world.broker, {
        "coverage": {"code": "equipment_breakdown", "annual_premium_cents": 36500.5},
        "effective_date": "2026-10-01", "reason": "float"})
    assert r.status_code == 422


def test_cancellation_offsets_outstanding_debt_and_handles_future_coverage(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid, amount=100_000)  # partial payment: $1,000 of $3,650
    r = world.post(f"/api/broker/policies/{pid}/coverages", world.broker, {
        "coverage": {"code": "equipment_breakdown", "annual_premium_cents": 36_500},
        "effective_date": "2026-12-01", "reason": "starts later"})
    assert r.status_code == 201
    r = world.client.post(f"/api/broker/policies/{pid}/cancellation/preview",
                          json={"cancellation_date": "2026-04-11"}, headers=world.broker)
    cp = r.json()
    base, equip = cp["lines"]
    assert base["earned_premium_cents"] == 100_000  # 100 days × $10
    assert equip["used_days"] == 0 and equip["unearned_premium_cents"] == 3_100  # 31 days × $1, never started
    # Balance before: 365,000 + 3,100 - 100,000 = 268,100; credits 265,000 + 3,100 -> 0 owed, nothing refundable.
    assert cp["balance_before_cents"] == 268_100
    assert cp["balance_after_cents"] == 0
    assert cp["refund"]["refundable_cents"] == 0


def test_cancellation_date_validation(world):
    policy = world.issue_interview_policy()
    for bad in ("2025-12-31", "2027-01-01"):
        r = world.client.post(f"/api/broker/policies/{policy['id']}/cancellation/preview",
                              json={"cancellation_date": bad}, headers=world.broker)
        assert r.status_code == 422, bad
