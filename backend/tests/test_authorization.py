"""Authentication, role-based access and customer data isolation."""

from __future__ import annotations

import jwt

from app.core.config import get_settings


def test_login_success_and_failure(world):
    r = world.client.post("/api/auth/login", json={"email": "broker@test.example", "password": "wrong-password"})
    assert r.status_code == 401
    r = world.client.post("/api/auth/login", json={"email": "nobody@test.example", "password": "whatever-123"})
    assert r.status_code == 401
    me = world.get("/api/auth/me", world.maya).json()
    assert me["role"] == "policyholder" and me["customer_name"] == "Juniper Lane Bakery LLC"
    assert "password_hash" not in me


def test_unauthenticated_and_tampered_tokens_rejected(world):
    assert world.client.get("/api/broker/overview").status_code == 401
    assert world.client.get("/api/portal/overview").status_code == 401
    forged = jwt.encode({"sub": "00000000-0000-0000-0000-000000000000", "role": "broker", "iss": "policydesk",
                         "exp": 9999999999}, "attacker-guess-not-the-real-signing-secret", algorithm="HS256")
    assert world.client.get("/api/broker/overview", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    # A policyholder cannot upgrade themselves by editing the role claim: the role is read from the DB.
    token = world.maya["Authorization"].split()[1]
    claims = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"], issuer="policydesk")
    escalated = jwt.encode({**claims, "role": "broker"}, get_settings().jwt_secret, algorithm="HS256")
    r = world.client.get("/api/broker/overview", headers={"Authorization": f"Bearer {escalated}"})
    assert r.status_code == 403


def test_broker_permissions(world):
    assert world.get("/api/broker/overview", world.broker).status_code == 200
    assert world.get("/api/broker/customers", world.broker).status_code == 200
    # Brokers cannot use the customer portal or pay on a customer's behalf.
    assert world.get("/api/portal/overview", world.broker).status_code == 403
    pid = world.issue_interview_policy()["id"]
    r = world.post("/api/portal/payments", world.broker, {"policy_id": pid, "provider": "simulated"})
    assert r.status_code == 403


def test_policyholder_cannot_use_broker_api(world):
    pid = world.issue_interview_policy()["id"]
    for method, path, body in [
        ("get", "/api/broker/overview", None),
        ("get", f"/api/broker/policies/{pid}", None),
        ("post", "/api/broker/customers", {"legal_name": "X Co", "industry": "x", "contact_name": "x",
                                           "email": "x@x.example", "state": "OR"}),
        ("post", f"/api/broker/policies/{pid}/cancellation",
         {"cancellation_date": "2026-05-01", "reason": "malicious", "expected_version": 1}),
        ("post", f"/api/broker/policies/{pid}/refunds", {"reason": "give me money"}),
    ]:
        if method == "get":
            r = world.get(path, world.maya)
        else:
            r = world.post(path, world.maya, body)
        assert r.status_code == 403, path


def test_customer_cannot_access_another_customers_data(world):
    maya_policy = world.issue_interview_policy(world.customer_a)["id"]
    dan_policy = world.issue_interview_policy(world.customer_b)["id"]
    payment = world.pay_simulated(dan_policy, world.dan)
    # Maya's lists contain only her policy.
    assert [p["id"] for p in world.get("/api/portal/policies", world.maya).json()] == [maya_policy]
    assert world.get("/api/portal/payments", world.maya).json()["payments"] == []
    # Direct access to Dan's resources returns 404 (existence is not revealed).
    assert world.get(f"/api/portal/policies/{dan_policy}", world.maya).status_code == 404
    assert world.get(f"/api/portal/payments/{payment['id']}", world.maya).status_code == 404
    for action in ("confirm", "cancel"):
        r = world.client.post(f"/api/portal/payments/{payment['id']}/{action}", headers=world.maya)
        assert r.status_code == 404
    r = world.post("/api/portal/payments", world.maya, {"policy_id": dan_policy, "provider": "simulated"})
    assert r.status_code == 404
    assert world.get("/api/portal/policies/not-a-uuid", world.maya).status_code == 404


def test_customer_view_hides_internal_audit(world):
    pid = world.issue_interview_policy()["id"]
    portal = world.portal_policy(pid)
    broker = world.broker_policy(pid)
    assert "audit" not in portal and "audit" in broker
    assert all("details" not in e for e in portal["timeline"])
    assert portal["timeline"][0]["actor"] == "Your broker"


def test_notifications_are_scoped_to_the_signed_in_user(world):
    pid = world.issue_interview_policy()["id"]
    broker_items = world.client.get("/api/auth/notifications", headers=world.broker).json()
    assert any(n["policy_id"] == pid for n in broker_items)
    assert all("details" not in n for n in broker_items)
    mine = world.client.get("/api/auth/notifications", headers=world.maya).json()
    assert mine and all(n["policy_id"] == pid and n["customer_name"] is None for n in mine)
    assert world.client.get("/api/auth/notifications").status_code == 401


def test_password_change_rules(world):
    # A login the broker created with a temporary password can be changed by its owner.
    cust = world.post("/api/broker/customers", world.broker, {
        "legal_name": "Temp Login Test LLC", "contact_name": "Tess Temp", "email": "tess@templogin.example",
        "phone": "555-0100", "address_line1": "1 Main St", "city": "Austin", "state": "TX", "postal_code": "78701",
        "industry": "Retail"}).json()
    assert "id" in cust, cust
    r = world.post(f"/api/broker/customers/{cust['id']}/portal-access", world.broker,
                   {"email": "tess@templogin.example", "full_name": "Tess Temp", "password": "Temp-Pass-2026"})
    assert r.status_code == 201, r.text
    login = world.client.post("/api/auth/login", json={"email": "tess@templogin.example", "password": "Temp-Pass-2026"})
    tess = {"Authorization": f"Bearer {login.json()['access_token']}"}

    wrong = world.client.post("/api/auth/password", headers=tess, json={"current_password": "nope", "new_password": "Brand-New-Pass-1"})
    assert wrong.status_code == 422 and wrong.json()["error"]["code"] == "wrong_password"
    short = world.client.post("/api/auth/password", headers=tess, json={"current_password": "Temp-Pass-2026", "new_password": "short"})
    assert short.status_code == 422
    ok = world.client.post("/api/auth/password", headers=tess,
                           json={"current_password": "Temp-Pass-2026", "new_password": "Brand-New-Pass-1"})
    assert ok.status_code == 200
    assert world.client.post("/api/auth/login", json={"email": "tess@templogin.example", "password": "Temp-Pass-2026"}).status_code == 401
    assert world.client.post("/api/auth/login", json={"email": "tess@templogin.example", "password": "Brand-New-Pass-1"}).status_code == 200


def test_shared_demo_accounts_cannot_change_password():
    from app.api.auth import _is_shared_demo_account

    assert _is_shared_demo_account("Broker@PolicyDesk.example")
    assert _is_shared_demo_account("grace@harborpointmarine.example")
    assert not _is_shared_demo_account("tess@templogin.example")


def test_ping_is_public_and_does_not_need_the_database(client, monkeypatch):
    """Render's health check and uptime monitors call /api/ping; it must never open a DB connection,
    so keeping the API awake does not keep the serverless database awake."""
    from app.core import db as db_module

    def no_db(*_a, **_k):
        raise AssertionError("ping touched the database")

    monkeypatch.setattr(db_module.engine, "connect", no_db)
    r = client.get("/api/ping")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
