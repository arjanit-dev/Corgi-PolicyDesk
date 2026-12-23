"""Payments: one state machine for Stripe, PayPal and the simulated provider.

States: pending -> succeeded | failed | canceled
  * ``succeeded`` is terminal. A late "failed"/"expired" event after success is ignored.
  * failed/canceled -> succeeded is allowed: if the provider later reports that money
    really moved, we must record it (it simply becomes a credit if nothing is owed).
  * Only the transition INTO ``succeeded`` writes a ledger entry, and the unique index
    ``uq_ledger_payment`` guarantees that happens at most once per payment.

Nothing is ever marked paid from a browser redirect: after a redirect the backend asks
the provider for the real state (``confirm_payment``), or waits for a verified webhook.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import get_settings
from app.core.errors import BusinessRuleError, Conflict, Forbidden, NotFound, ProviderError
from app.finance import EntryType, format_usd
from app.integrations import get_provider
from app.integrations.base import CheckoutRequest, ProviderPaymentState, ProviderUnavailable
from app.models import Customer, Payment, Policy

from .common import Actor, add_event, audit, bump_version, lock_payment, lock_policy, policy_summary, post_entry

log = logging.getLogger("policydesk.payments")

STRIPE_MINIMUM_CENTS = 50


class PaymentMismatch(Exception):
    """Provider reported an amount / currency / reference that does not match our record."""


def _owned_policy(db: Session, actor: Actor, policy_id: uuid.UUID) -> Policy:
    policy = db.get(Policy, policy_id)
    if policy is None or (not actor.is_broker and policy.customer_id != actor.customer_id):
        raise NotFound("Policy not found")  # 404, not 403: do not reveal other customers' policies
    return policy


def get_owned_payment(db: Session, actor: Actor, payment_id: uuid.UUID) -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None or (not actor.is_broker and payment.customer_id != actor.customer_id):
        raise NotFound("Payment not found")
    return payment


# ------------------------------------------------------------------------------ create


def create_payment(
    db: Session,
    actor: Actor,
    *,
    policy_id: uuid.UUID,
    provider_name: str,
    amount_cents: int | None,
    idempotency_key: str,
) -> Payment:
    if actor.role != "policyholder":
        raise Forbidden("Only the policyholder can pay for a policy")
    existing = db.execute(select(Payment).where(Payment.idempotency_key == idempotency_key)).scalar_one_or_none()
    if existing is not None:
        if existing.customer_id != actor.customer_id:
            raise Conflict("Idempotency key already used")
        return existing
    provider = get_provider(provider_name)
    _owned_policy(db, actor, policy_id)

    # --- step 1: reserve the payment under the policy lock --------------------------------
    policy = lock_policy(db, policy_id)
    outstanding = policy_summary(db, policy.id).outstanding
    if outstanding <= 0:
        raise BusinessRuleError("There is nothing to pay on this policy", code="nothing_due")
    amount = outstanding if amount_cents is None else amount_cents
    if amount <= 0 or amount > outstanding:
        raise BusinessRuleError(
            f"Payment amount must be between $0.01 and the outstanding balance of {format_usd(outstanding)}",
            code="invalid_amount",
        )
    if provider_name == "stripe" and amount < STRIPE_MINIMUM_CENTS:
        raise BusinessRuleError("Card payments must be at least $0.50", code="invalid_amount")
    in_flight = db.execute(
        select(Payment).where(Payment.policy_id == policy.id, Payment.status == "pending")
    ).scalar_one_or_none()
    if in_flight is not None:
        raise Conflict(
            "A payment for this policy is already in progress. Resume or cancel it first.",
            code="payment_in_progress", details={"payment_id": str(in_flight.id)},
        )
    payment = Payment(
        policy_id=policy.id, customer_id=policy.customer_id, provider=provider_name, status="pending",
        amount_cents=amount, currency="USD", idempotency_key=idempotency_key,
        is_simulated=provider.is_simulated, created_by=actor.user_id,
    )
    db.add(payment)
    try:
        db.flush()
        audit(db, actor=actor, action="payment.created", entity_type="payment", entity_id=payment.id,
              policy_id=policy.id, details={"provider": provider_name, "amount_cents": amount})
        db.commit()
        log.info("payment created", extra={"payment_id": str(payment.id), "policy_id": str(policy.id),
                                           "provider": provider_name, "amount_cents": amount})
    except IntegrityError:
        # A concurrent request won the race for the single pending-payment slot.
        db.rollback()
        raise Conflict("A payment for this policy is already in progress.", code="payment_in_progress") from None

    # --- step 2: create the hosted checkout (network call, outside the DB lock) ----------
    customer = db.get(Customer, policy.customer_id)
    base = get_settings().frontend_url.rstrip("/")
    request = CheckoutRequest(
        payment_id=str(payment.id), amount_cents=amount, currency="USD",
        description=f"PolicyDesk premium — policy {policy.policy_number}",
        customer_email=customer.email if customer else None,
        success_url=f"{base}/portal/payments/return?payment_id={payment.id}&provider={provider_name}",
        cancel_url=f"{base}/portal/payments/return?payment_id={payment.id}&provider={provider_name}&canceled=1",
    )
    try:
        session = provider.create_checkout(request)
    except ProviderUnavailable as exc:
        payment = lock_payment(db, payment.id)
        payment.status = "failed"
        payment.failure_reason = f"Could not start checkout: {exc}"
        db.commit()
        raise ProviderError("The payment provider is unavailable. No money was taken; please try again.") from exc
    payment = lock_payment(db, payment.id)
    payment.provider_order_id = session.provider_order_id
    payment.checkout_url = session.checkout_url
    db.commit()
    return payment


# ------------------------------------------------------------------------------ state machine


def _find_payment_for_state(db: Session, provider: str, state: ProviderPaymentState) -> Payment | None:
    if state.payment_ref:
        try:
            payment = db.get(Payment, uuid.UUID(state.payment_ref))
        except ValueError:
            payment = None
        if payment is not None:
            return payment
    for column, value in ((Payment.provider_order_id, state.provider_order_id),
                          (Payment.provider_payment_id, state.provider_payment_id)):
        if value:
            payment = db.execute(
                select(Payment).where(Payment.provider == provider, column == value)
            ).scalar_one_or_none()
            if payment is not None:
                return payment
    return None


def apply_payment_state(
    db: Session,
    payment_id: uuid.UUID,
    state: ProviderPaymentState,
    *,
    actor: Actor,
    source: str,
    now: datetime | None = None,
) -> str:
    """Apply a provider-reported state. Does not commit. Returns an outcome label.

    Lock order: policy first, then payment (same as every other money operation).
    """
    now = now or utcnow()
    unlocked = db.get(Payment, payment_id)
    if unlocked is None:
        raise NotFound("Payment not found")
    policy = lock_policy(db, unlocked.policy_id)
    payment = lock_payment(db, payment_id)

    # Ownership / reference checks: the provider object must be *this* payment.
    if state.payment_ref and state.payment_ref != str(payment.id):
        raise PaymentMismatch("provider reference does not match this payment")
    if state.provider_order_id and payment.provider_order_id and state.provider_order_id != payment.provider_order_id:
        raise PaymentMismatch("provider order id does not match this payment")

    if payment.status == "succeeded":
        return "duplicate" if state.status == "succeeded" else "ignored_stale"

    if state.status == "succeeded":
        if state.amount_cents != payment.amount_cents or (state.currency or "").upper() != payment.currency:
            payment.failure_reason = (
                f"Provider reported {state.amount_cents} {state.currency}, expected "
                f"{payment.amount_cents} {payment.currency}. Manual review required."
            )
            audit(db, actor=actor, action="payment.mismatch", entity_type="payment", entity_id=payment.id,
                  policy_id=policy.id, details={"source": source, "reported_amount": state.amount_cents,
                                                "reported_currency": state.currency}, at=now)
            raise PaymentMismatch("amount or currency mismatch")
        payment.status = "succeeded"
        payment.succeeded_at = now
        payment.failure_reason = None
        if state.provider_payment_id:
            payment.provider_payment_id = state.provider_payment_id
        label = _provider_label(payment)
        event = add_event(
            db, policy=policy, event_type="payment_succeeded", actor=actor, effective_date=now.date(),
            summary=f"Payment of {format_usd(payment.amount_cents)} received via {label}",
            customer_summary=f"We received your payment of {format_usd(payment.amount_cents)} via {label}. Thank you.",
            details={"payment_id": str(payment.id), "provider": payment.provider, "source": source},
            occurred_at=now,
        )
        post_entry(
            db, policy=policy, entry_type=EntryType.PAYMENT, amount_cents=-payment.amount_cents,
            effective_date=now.date(), actor=actor, recorded_at=now,
            description=f"Payment received — {label}",
            customer_explanation=f"Payment of {format_usd(payment.amount_cents)} via {label}.",
            calculation={"provider": payment.provider, "provider_payment_id": payment.provider_payment_id,
                         "simulated": payment.is_simulated},
            payment_id=payment.id, policy_event_id=event.id,
        )
        bump_version(policy)
        audit(db, actor=actor, action="payment.succeeded", entity_type="payment", entity_id=payment.id,
              policy_id=policy.id, details={"source": source, "amount_cents": payment.amount_cents,
                                            "provider_payment_id": payment.provider_payment_id}, at=now)
        db.flush()
        log.info("payment succeeded", extra={"payment_id": str(payment.id), "policy_id": str(policy.id),
                                             "provider": payment.provider, "amount_cents": payment.amount_cents,
                                             "provider_payment_id": payment.provider_payment_id, "source": source})
        return "succeeded"

    if state.status == "pending":
        if state.failure_reason:
            payment.failure_reason = state.failure_reason  # a declined attempt; checkout still open
        if state.provider_payment_id and not payment.provider_payment_id:
            payment.provider_payment_id = state.provider_payment_id
        db.flush()
        return "pending"

    if payment.status != "pending":
        return "ignored_stale"  # already failed/canceled; nothing more to do

    # failed / canceled
    final = "failed" if (state.status == "failed" or payment.failure_reason) else "canceled"
    payment.status = final
    payment.failure_reason = state.failure_reason or payment.failure_reason
    add_event(
        db, policy=policy, event_type=f"payment_{final}", actor=actor, effective_date=now.date(),
        summary=f"Payment of {format_usd(payment.amount_cents)} {final}"
                + (f": {payment.failure_reason}" if payment.failure_reason else ""),
        customer_summary=(
            f"Your payment of {format_usd(payment.amount_cents)} did not go through"
            + (f" ({payment.failure_reason})" if payment.failure_reason else "")
            + ". No money was taken and your balance is unchanged."
            if final == "failed"
            else f"Your payment of {format_usd(payment.amount_cents)} was cancelled. No money was taken."
        ),
        details={"payment_id": str(payment.id), "source": source}, occurred_at=now,
    )
    audit(db, actor=actor, action=f"payment.{final}", entity_type="payment", entity_id=payment.id,
          policy_id=policy.id, details={"source": source, "reason": payment.failure_reason}, at=now)
    db.flush()
    log.info(f"payment {final}", extra={"payment_id": str(payment.id), "policy_id": str(policy.id),
                                        "provider": payment.provider, "amount_cents": payment.amount_cents,
                                        "source": source})
    return final


def _provider_label(payment: Payment) -> str:
    return {"stripe": "card (Stripe)", "paypal": "PayPal", "simulated": "simulated payment"}[payment.provider]


# ------------------------------------------------------------------------------ redirects & actions


def confirm_payment(db: Session, actor: Actor, payment_id: uuid.UUID, *, source: str = "return_verification") -> Payment:
    """Ask the provider (server-side) what happened to a payment.

    Used when the customer returns from checkout, and when the customer or broker presses
    "Check status" on a pending payment. Safe to repeat: a settled payment is returned as is,
    and PayPal capture uses a stable PayPal-Request-Id, so money is never captured twice."""
    payment = get_owned_payment(db, actor, payment_id)
    if payment.status == "succeeded" or not payment.provider_order_id or payment.provider == "simulated":
        return payment
    provider = get_provider(payment.provider)
    try:
        state = provider.fetch_payment_state(payment.provider_order_id, str(payment.id))
    except ProviderUnavailable as exc:
        raise ProviderError("Could not confirm the payment with the provider yet. It will update automatically.") from exc
    try:
        apply_payment_state(db, payment.id, state, actor=actor, source=source)
        db.commit()
    except PaymentMismatch:
        db.commit()  # keep the mismatch note + audit
        raise BusinessRuleError(
            "The payment could not be verified and was flagged for review", code="payment_mismatch"
        ) from None
    db.refresh(payment)
    return payment


def cancel_payment(db: Session, actor: Actor, payment_id: uuid.UUID) -> Payment:
    payment = get_owned_payment(db, actor, payment_id)
    if payment.status != "pending":
        return payment
    if payment.provider_order_id:
        provider = get_provider(payment.provider)
        try:
            closed = provider.cancel_checkout(payment.provider_order_id)
        except ProviderUnavailable as exc:
            raise ProviderError("Could not cancel the checkout with the provider. Try again.") from exc
        if not closed:
            return confirm_payment(db, actor, payment_id)  # it was paid after all
    apply_payment_state(db, payment.id, ProviderPaymentState(status="canceled"), actor=actor, source="customer_cancel")
    db.commit()
    db.refresh(payment)
    return payment


def simulate_payment(db: Session, actor: Actor, payment_id: uuid.UUID, outcome: str) -> Payment:
    payment = get_owned_payment(db, actor, payment_id)
    if payment.provider != "simulated":
        raise BusinessRuleError("Only simulated payments can be completed with this endpoint")
    if outcome == "succeeded":
        state = ProviderPaymentState(status="succeeded", payment_ref=str(payment.id), amount_cents=payment.amount_cents,
                                     currency="USD", provider_payment_id=f"sim_pay_{payment.id.hex[:16]}")
    else:
        state = ProviderPaymentState(status="failed", failure_reason="Simulated card decline")
    apply_payment_state(db, payment.id, state, actor=actor, source="simulated_checkout")
    db.commit()
    db.refresh(payment)
    return payment
