"""Policyholder portal API.

Data isolation: the customer id is always taken from the authenticated user, never from
the request. Accessing another customer's policy or payment returns 404 (not 403), so the
existence of other customers' records is not revealed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import Forbidden, NotFound
from app.integrations import available_providers
from app.models import Payment, Policy, PolicyEvent, Refund, User
from app.schemas import PaymentIn, SimulateIn
from app.services import payments as payment_svc
from app.services.common import Actor
from app.services.policies import load_policy
from app.services.views import event_view, payment_view, policy_detail, policy_list_item, refund_view

from ..deps import idempotency_key, parse_uuid, policyholder

router = APIRouter(prefix="/api/portal", tags=["portal"])


def _own_policy(db: Session, actor: Actor, policy_id: str) -> Policy:
    policy = load_policy(db, parse_uuid(policy_id, "policy"))
    if policy.customer_id != actor.customer_id:
        raise NotFound("Policy not found")
    return policy


def _own_policies(db: Session, actor: Actor) -> list[Policy]:
    return list(db.execute(
        select(Policy).where(Policy.customer_id == actor.customer_id)
        .options(selectinload(Policy.coverages), selectinload(Policy.customer), selectinload(Policy.product))
        .order_by(Policy.start_date.desc())
    ).scalars().all())


@router.get("/overview")
def overview(actor: Actor = Depends(policyholder), db: Session = Depends(get_db)):
    policies = _own_policies(db, actor)
    items = [policy_list_item(db, p) for p in policies]
    ids = [p.id for p in policies]
    events = db.execute(
        select(PolicyEvent).where(PolicyEvent.policy_id.in_(ids)).order_by(PolicyEvent.occurred_at.desc()).limit(6)
    ).scalars().all() if ids else []
    actor_ids = {e.actor_user_id for e in events if e.actor_user_id}
    users = {u.id: u for u in db.execute(select(User).where(User.id.in_(actor_ids))).scalars()} if actor_ids else {}
    pending = db.execute(select(Payment).where(Payment.customer_id == actor.customer_id, Payment.status == "pending")).scalars().all()
    refunds_pending = db.execute(
        select(Refund).where(Refund.policy_id.in_(ids), Refund.status == "pending")
    ).scalars().all() if ids else []
    return {
        "policies": items,
        "total_outstanding_cents": sum(i["outstanding_cents"] for i in items),
        "total_credit_cents": sum(i["credit_cents"] for i in items),
        "pending_payments": [payment_view(p) for p in pending],
        "pending_refunds": [refund_view(r) for r in refunds_pending],
        "recent_activity": [event_view(e, users, for_customer=True) for e in events],
    }


@router.get("/policies")
def list_policies(actor: Actor = Depends(policyholder), db: Session = Depends(get_db)):
    return [policy_list_item(db, p) for p in _own_policies(db, actor)]


@router.get("/policies/{policy_id}")
def get_policy(policy_id: str, actor: Actor = Depends(policyholder), db: Session = Depends(get_db)):
    return policy_detail(db, _own_policy(db, actor, policy_id), for_customer=True)


@router.get("/activity")
def activity(actor: Actor = Depends(policyholder), db: Session = Depends(get_db)):
    policies = {p.id: p.policy_number for p in _own_policies(db, actor)}
    if not policies:
        return []
    events = db.execute(
        select(PolicyEvent).where(PolicyEvent.policy_id.in_(policies.keys())).order_by(PolicyEvent.occurred_at.desc())
    ).scalars().all()
    users = {u.id: u for u in db.execute(select(User).where(User.id.in_({e.actor_user_id for e in events if e.actor_user_id}))).scalars()}
    return [{**event_view(e, users, for_customer=True), "policy_number": policies[e.policy_id]} for e in events]


# ------------------------------------------------------------------------------ payments


@router.get("/payment-providers")
def payment_providers(_: Actor = Depends(policyholder)):
    return available_providers()


@router.get("/payments")
def list_payments(actor: Actor = Depends(policyholder), db: Session = Depends(get_db)):
    numbers = {p.id: p.policy_number for p in _own_policies(db, actor)}
    payments = db.execute(
        select(Payment).where(Payment.customer_id == actor.customer_id).order_by(Payment.created_at.desc())
    ).scalars().all()
    refunds = db.execute(
        select(Refund).where(Refund.policy_id.in_(numbers.keys())).order_by(Refund.created_at.desc())
    ).scalars().all() if numbers else []
    return {
        "payments": [{**payment_view(p), "policy_number": numbers.get(p.policy_id)} for p in payments],
        "refunds": [{**refund_view(r), "policy_number": numbers.get(r.policy_id)} for r in refunds],
    }


@router.post("/payments", status_code=201)
def create_payment(body: PaymentIn, actor: Actor = Depends(policyholder), key: str = Depends(idempotency_key),
                   db: Session = Depends(get_db)):
    policy = _own_policy(db, actor, body.policy_id)
    payment = payment_svc.create_payment(db, actor, policy_id=policy.id, provider_name=body.provider,
                                         amount_cents=body.amount_cents, idempotency_key=f"pay:{actor.customer_id}:{key}")
    return {**payment_view(payment), "checkout_url": payment.checkout_url}


@router.get("/payments/{payment_id}")
def get_payment(payment_id: str, actor: Actor = Depends(policyholder), db: Session = Depends(get_db)):
    return payment_view(payment_svc.get_owned_payment(db, actor, parse_uuid(payment_id, "payment")))


@router.post("/payments/{payment_id}/confirm")
def confirm_payment(payment_id: str, actor: Actor = Depends(policyholder), db: Session = Depends(get_db)):
    """Customer came back from checkout. The backend asks the provider for the real status."""
    return payment_view(payment_svc.confirm_payment(db, actor, parse_uuid(payment_id, "payment")))


@router.post("/payments/{payment_id}/cancel")
def cancel_payment(payment_id: str, actor: Actor = Depends(policyholder), db: Session = Depends(get_db)):
    return payment_view(payment_svc.cancel_payment(db, actor, parse_uuid(payment_id, "payment")))


@router.post("/payments/{payment_id}/simulate")
def simulate_payment(payment_id: str, body: SimulateIn, actor: Actor = Depends(policyholder),
                     db: Session = Depends(get_db)):
    if not get_settings().enable_simulated_payments:
        raise Forbidden("Simulated payments are disabled")
    return payment_view(payment_svc.simulate_payment(db, actor, parse_uuid(payment_id, "payment"), body.outcome))
