"""Shared building blocks for services: actors, locking, ledger posting, events and audit."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import NotFound
from app.core.logging import request_id_var
from app.finance import EntryType, LedgerSummary, summarize
from app.finance.ledger import PREMIUM_TYPES, check_sign
from app.models import AuditLog, LedgerEntry, Payment, Policy, PolicyEvent, Refund


@dataclass(frozen=True)
class Actor:
    user_id: uuid.UUID | None
    label: str  # e-mail for people, "system:<source>" for webhooks
    role: str  # broker | policyholder | system
    customer_id: uuid.UUID | None = None
    full_name: str | None = None

    @property
    def is_broker(self) -> bool:
        return self.role == "broker"


def system_actor(source: str) -> Actor:
    return Actor(user_id=None, label=f"system:{source}", role="system")


# ------------------------------------------------------------------------------ locking


def lock_policy(db: Session, policy_id: uuid.UUID) -> Policy:
    """SELECT ... FOR UPDATE on the policy row.

    Every operation that changes a policy's money takes this lock first (and always in the
    order policy -> payment/refund), which serialises concurrent corrections, payments,
    cancellations and refunds on the same policy and avoids deadlocks.
    """
    policy = db.execute(select(Policy).where(Policy.id == policy_id).with_for_update()).scalar_one_or_none()
    if policy is None:
        raise NotFound("Policy not found")
    return policy


def lock_payment(db: Session, payment_id: uuid.UUID) -> Payment:
    payment = db.execute(select(Payment).where(Payment.id == payment_id).with_for_update()).scalar_one_or_none()
    if payment is None:
        raise NotFound("Payment not found")
    return payment


def lock_refund(db: Session, refund_id: uuid.UUID) -> Refund:
    refund = db.execute(select(Refund).where(Refund.id == refund_id).with_for_update()).scalar_one_or_none()
    if refund is None:
        raise NotFound("Refund not found")
    return refund


def bump_version(policy: Policy) -> None:
    policy.lock_version += 1


# ------------------------------------------------------------------------------ ledger


def policy_summary(db: Session, policy_id: uuid.UUID) -> LedgerSummary:
    rows = db.execute(
        select(LedgerEntry.entry_type, LedgerEntry.amount_cents).where(LedgerEntry.policy_id == policy_id)
    ).all()
    return summarize(rows)


def coverage_position(db: Session, coverage_id: uuid.UUID) -> int:
    """Premium currently recognised for a coverage: charge + adjustments + cancellation credits."""
    total = db.execute(
        select(func.coalesce(func.sum(LedgerEntry.amount_cents), 0)).where(
            LedgerEntry.coverage_id == coverage_id,
            LedgerEntry.entry_type.in_([t.value for t in PREMIUM_TYPES]),
        )
    ).scalar_one()
    return int(total)


def original_charge(db: Session, coverage_id: uuid.UUID) -> LedgerEntry | None:
    return db.execute(
        select(LedgerEntry)
        .where(LedgerEntry.coverage_id == coverage_id, LedgerEntry.entry_type == EntryType.CHARGE.value)
        .order_by(LedgerEntry.recorded_at, LedgerEntry.seq)
        .limit(1)
    ).scalar_one_or_none()


def post_entry(
    db: Session,
    *,
    policy: Policy,
    entry_type: EntryType,
    amount_cents: int,
    effective_date: date,
    description: str,
    customer_explanation: str,
    actor: Actor,
    calculation: dict | None = None,
    coverage_id: uuid.UUID | None = None,
    coverage_revision_id: uuid.UUID | None = None,
    related_entry_id: uuid.UUID | None = None,
    payment_id: uuid.UUID | None = None,
    refund_id: uuid.UUID | None = None,
    policy_event_id: uuid.UUID | None = None,
    recorded_at: datetime | None = None,
) -> LedgerEntry:
    check_sign(entry_type, amount_cents)
    entry = LedgerEntry(
        policy_id=policy.id,
        customer_id=policy.customer_id,
        entry_type=entry_type.value,
        amount_cents=amount_cents,
        effective_date=effective_date,
        description=description,
        customer_explanation=customer_explanation,
        calculation=calculation or {},
        coverage_id=coverage_id,
        coverage_revision_id=coverage_revision_id,
        related_entry_id=related_entry_id,
        payment_id=payment_id,
        refund_id=refund_id,
        policy_event_id=policy_event_id,
        created_by=actor.user_id,
        recorded_at=recorded_at or utcnow(),
    )
    db.add(entry)
    db.flush()
    return entry


# ------------------------------------------------------------------------------ events & audit


def find_event_by_key(db: Session, key: str | None) -> PolicyEvent | None:
    if not key:
        return None
    return db.execute(select(PolicyEvent).where(PolicyEvent.idempotency_key == key)).scalar_one_or_none()


def add_event(
    db: Session,
    *,
    policy: Policy,
    event_type: str,
    summary: str,
    customer_summary: str,
    actor: Actor,
    effective_date: date | None = None,
    details: dict | None = None,
    idempotency_key: str | None = None,
    occurred_at: datetime | None = None,
) -> PolicyEvent:
    event = PolicyEvent(
        policy_id=policy.id,
        event_type=event_type,
        summary=summary,
        customer_summary=customer_summary,
        actor_user_id=actor.user_id,
        effective_date=effective_date,
        details=details or {},
        idempotency_key=idempotency_key,
        occurred_at=occurred_at or utcnow(),
    )
    db.add(event)
    db.flush()
    return event


def audit(
    db: Session,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | str,
    policy_id: uuid.UUID | None = None,
    details: dict | None = None,
    at: datetime | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor.user_id,
            actor_label=actor.label,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            policy_id=policy_id,
            details=details or {},
            request_id=request_id_var.get() if request_id_var.get() != "-" else None,
            created_at=at or utcnow(),
        )
    )
