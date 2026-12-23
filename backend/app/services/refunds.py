"""Refunds of credit balances back to the original payment method.

Flow
  1. ``request_refund`` — under the policy lock: compute what is refundable, allocate it to
     the original payments (newest first) and insert ``pending`` refund rows. Commit.
     Pending refunds immediately reduce what can be refunded again, so a double click or a
     concurrent request can never refund the same credit twice.
  2. ``execute_refund`` — call the provider with idempotency key ``refund-<refund id>``
     (safe to retry). A ``succeeded`` result posts the REFUND ledger entry (once, enforced by
     ``uq_ledger_refund``). Provider outages leave the refund ``pending`` for a retry.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import BusinessRuleError, NotFound
from app.finance import EntryType, allocate_refund, format_usd, refund_availability
from app.integrations import get_provider
from app.integrations.base import ProviderRefundState, ProviderUnavailable, RefundRequest
from app.models import Payment, Refund

from .common import Actor, add_event, audit, bump_version, lock_policy, lock_refund, policy_summary, post_entry
from .policies import refundable_payments

log = logging.getLogger("policydesk.refunds")


def refund_preview(db: Session, policy_id: uuid.UUID) -> dict:
    payments, pending = refundable_payments(db, policy_id)
    availability = refund_availability(policy_summary(db, policy_id).balance, pending, payments)
    return {
        **availability.as_dict(),
        "payments": [
            {"payment_id": p.payment_id, "provider": p.provider, "amount_cents": p.amount_cents,
             "already_refunded_cents": p.refunded_cents, "remaining_cents": p.remaining_cents}
            for p in payments
        ],
    }


def request_refund(
    db: Session,
    actor: Actor,
    *,
    policy_id: uuid.UUID,
    amount_cents: int | None,
    reason: str,
    idempotency_key: str,
    now: datetime | None = None,
) -> list[Refund]:
    existing = db.execute(
        select(Refund).where(Refund.idempotency_key.like(f"{idempotency_key}:%")).order_by(Refund.created_at)
    ).scalars().all()
    if existing:
        return list(existing)
    if not reason or not reason.strip():
        raise BusinessRuleError("A refund reason is required")
    now = now or utcnow()
    policy = lock_policy(db, policy_id)
    payments, pending = refundable_payments(db, policy.id)
    availability = refund_availability(policy_summary(db, policy.id).balance, pending, payments)
    amount = availability.refundable_cents if amount_cents is None else amount_cents
    if amount <= 0 or availability.refundable_cents == 0:
        raise BusinessRuleError("There is no refundable credit on this policy", code="nothing_refundable")
    if amount > availability.refundable_cents:
        raise BusinessRuleError(
            f"At most {format_usd(availability.refundable_cents)} can be refunded", code="refund_exceeds_available"
        )
    refunds: list[Refund] = []
    for n, allocation in enumerate(allocate_refund(amount, payments)):
        refund = Refund(
            payment_id=uuid.UUID(allocation.payment_id), policy_id=policy.id, provider=allocation.provider,
            status="pending", amount_cents=allocation.amount_cents, currency="USD", reason=reason.strip(),
            idempotency_key=f"{idempotency_key}:{n}", is_simulated=allocation.provider == "simulated",
            created_by=actor.user_id, created_at=now,
        )
        db.add(refund)
        refunds.append(refund)
    db.flush()
    add_event(
        db, policy=policy, event_type="refund_requested", actor=actor, effective_date=now.date(),
        summary=f"Refund of {format_usd(amount)} requested ({len(refunds)} payment(s))",
        customer_summary=f"A refund of {format_usd(amount)} to your original payment method has been started.",
        details={"refund_ids": [str(r.id) for r in refunds], "reason": reason.strip()}, occurred_at=now,
    )
    bump_version(policy)
    audit(db, actor=actor, action="refund.requested", entity_type="policy", entity_id=policy.id,
          policy_id=policy.id, details={"amount_cents": amount, "refund_ids": [str(r.id) for r in refunds],
                                        "reason": reason.strip()}, at=now)
    db.commit()
    for refund in refunds:
        execute_refund(db, refund.id, actor=actor, now=now)
    return [db.get(Refund, r.id) for r in refunds]


def execute_refund(db: Session, refund_id: uuid.UUID, *, actor: Actor, now: datetime | None = None) -> Refund:
    refund = db.get(Refund, refund_id)
    if refund is None:
        raise NotFound("Refund not found")
    if refund.status != "pending":
        return refund
    payment = db.get(Payment, refund.payment_id)
    request = RefundRequest(
        refund_id=str(refund.id), payment_id=str(payment.id), amount_cents=refund.amount_cents, currency="USD",
        provider_order_id=payment.provider_order_id, provider_payment_id=payment.provider_payment_id,
        reason=refund.reason,
    )
    try:
        state = get_provider(refund.provider).refund(request)
    except ProviderUnavailable as exc:
        log.warning("refund provider unavailable", extra={"refund_id": str(refund.id), "provider": refund.provider})
        locked = lock_refund(db, refund.id)
        locked.failure_reason = f"Provider unavailable, will retry: {exc}"
        db.commit()
        return locked
    apply_refund_state(db, refund.id, state, actor=actor, source="refund_api", now=now)
    db.commit()
    return db.get(Refund, refund.id)


def find_refund_for_state(db: Session, provider: str, state: ProviderRefundState) -> Refund | None:
    if state.refund_ref:
        try:
            refund = db.get(Refund, uuid.UUID(state.refund_ref))
        except ValueError:
            refund = None
        if refund is not None:
            return refund
    if state.provider_refund_id:
        return db.execute(
            select(Refund).where(Refund.provider == provider, Refund.provider_refund_id == state.provider_refund_id)
        ).scalar_one_or_none()
    return None


def apply_refund_state(
    db: Session, refund_id: uuid.UUID, state: ProviderRefundState, *, actor: Actor, source: str,
    now: datetime | None = None,
) -> str:
    """Does not commit. Lock order policy -> refund."""
    now = now or utcnow()
    unlocked = db.get(Refund, refund_id)
    if unlocked is None:
        raise NotFound("Refund not found")
    policy = lock_policy(db, unlocked.policy_id)
    refund = lock_refund(db, refund_id)
    if state.provider_refund_id and not refund.provider_refund_id:
        refund.provider_refund_id = state.provider_refund_id
    if refund.status == "succeeded":
        return "duplicate" if state.status == "succeeded" else "ignored_stale"
    if state.status == "pending":
        db.flush()
        return "pending"
    if state.status == "failed":
        if refund.status == "failed":
            return "duplicate"
        refund.status = "failed"
        refund.failure_reason = state.failure_reason or "Refund failed at provider"
        add_event(
            db, policy=policy, event_type="refund_failed", actor=actor, effective_date=now.date(),
            summary=f"Refund of {format_usd(refund.amount_cents)} failed: {refund.failure_reason}",
            customer_summary=(f"Your refund of {format_usd(refund.amount_cents)} could not be completed yet. "
                              f"Your credit is still on your account and our team will follow up."),
            details={"refund_id": str(refund.id), "source": source}, occurred_at=now,
        )
        audit(db, actor=actor, action="refund.failed", entity_type="refund", entity_id=refund.id,
              policy_id=policy.id, details={"source": source, "reason": refund.failure_reason}, at=now)
        db.flush()
        return "failed"
    # succeeded
    if state.amount_cents is not None and state.amount_cents != refund.amount_cents:
        audit(db, actor=actor, action="refund.mismatch", entity_type="refund", entity_id=refund.id,
              policy_id=policy.id, details={"reported_amount": state.amount_cents}, at=now)
        raise BusinessRuleError("Refund amount reported by provider does not match", code="refund_mismatch")
    refund.status = "succeeded"
    refund.succeeded_at = now
    refund.failure_reason = None
    payment = db.get(Payment, refund.payment_id)
    label = {"stripe": "card (Stripe)", "paypal": "PayPal", "simulated": "simulated payment"}[refund.provider]
    event = add_event(
        db, policy=policy, event_type="refund_succeeded", actor=actor, effective_date=now.date(),
        summary=f"Refund of {format_usd(refund.amount_cents)} completed via {label}",
        customer_summary=f"{format_usd(refund.amount_cents)} was refunded to your original payment method ({label}).",
        details={"refund_id": str(refund.id), "payment_id": str(payment.id), "source": source}, occurred_at=now,
    )
    post_entry(
        db, policy=policy, entry_type=EntryType.REFUND, amount_cents=refund.amount_cents,
        effective_date=now.date(), actor=actor, recorded_at=now,
        description=f"Refund issued — {label}",
        customer_explanation=f"Refund of {format_usd(refund.amount_cents)} to your {label} payment. Reason: {refund.reason}",
        calculation={"provider_refund_id": refund.provider_refund_id, "original_payment_id": str(payment.id),
                     "simulated": refund.is_simulated},
        refund_id=refund.id, policy_event_id=event.id,
    )
    bump_version(policy)
    audit(db, actor=actor, action="refund.succeeded", entity_type="refund", entity_id=refund.id,
          policy_id=policy.id, details={"source": source, "amount_cents": refund.amount_cents,
                                        "provider_refund_id": refund.provider_refund_id}, at=now)
    db.flush()
    log.info("refund succeeded", extra={"refund_id": str(refund.id), "payment_id": str(payment.id),
                                        "policy_id": str(policy.id), "provider": refund.provider,
                                        "amount_cents": refund.amount_cents,
                                        "provider_refund_id": refund.provider_refund_id, "source": source})
    return "succeeded"
