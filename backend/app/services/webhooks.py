"""Webhook ingestion: verify -> deduplicate -> apply -> record.

* Signature verification happens before anything is stored (invalid -> HTTP 400).
* ``INSERT ... ON CONFLICT DO NOTHING`` on (provider, external_event_id) means a duplicate
  delivery — even a concurrent one — is detected and acknowledged without reprocessing.
* Applying the event goes through the same state machine as redirects, which is itself
  idempotent and ignores stale (out-of-order) transitions.
* Returns an HTTP status: 200 for processed/duplicate/ignored/permanently-rejected events,
  500 for unexpected errors so the provider retries later.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import BusinessRuleError
from app.integrations import get_provider
from app.integrations.base import InvalidWebhook, ProviderUnavailable, WebhookNotification
from app.models import Payment, WebhookEvent

from . import integration_log
from .common import system_actor
from .payments import PaymentMismatch, _find_payment_for_state, apply_payment_state
from .refunds import apply_refund_state, find_refund_for_state

log = logging.getLogger("policydesk.webhooks")


def _claim_event(db: Session, provider: str, n: WebhookNotification) -> WebhookEvent | None:
    """Insert the event row or lock the existing one. Returns None if it was already handled."""
    db.execute(
        insert(WebhookEvent)
        .values(id=uuid.uuid4(), provider=provider, external_event_id=n.event_id, event_type=n.event_type,
                payload=n.payload, status="received", attempts=1)
        .on_conflict_do_nothing(constraint="uq_webhook_events_external")
    )
    event = db.execute(
        select(WebhookEvent)
        .where(WebhookEvent.provider == provider, WebhookEvent.external_event_id == n.event_id)
        .with_for_update()
    ).scalar_one()
    if event.status in ("processed", "ignored"):
        return None
    if event.processed_at is not None or event.status == "failed":
        event.attempts += 1
    return event


def _finish(event: WebhookEvent, status: str, error: str | None = None) -> None:
    event.status = status
    event.error = error
    event.processed_at = utcnow()


def handle_webhook(db: Session, provider_name: str, headers: dict[str, str], body: bytes) -> tuple[int, dict]:
    try:
        provider = get_provider(provider_name)
    except BusinessRuleError:
        return 404, {"status": "provider_not_configured"}
    try:
        notification = provider.parse_webhook({k.lower(): v for k, v in headers.items()}, body)
    except InvalidWebhook as exc:
        log.warning("webhook rejected", extra={"provider": provider_name, "outcome": "invalid_signature"})
        integration_log.record(provider=provider_name, operation="webhook.rejected", direction="inbound",
                               status="failed", result="invalid_signature", error=str(exc))
        return 400, {"status": "invalid", "detail": str(exc)}
    except ProviderUnavailable:
        return 503, {"status": "verification_unavailable"}

    actor = system_actor(f"{provider_name}-webhook")
    log_extra = {"provider": provider_name, "event_type": notification.event_type, "event_id": notification.event_id}

    def _log(status: str, result: str, event: WebhookEvent | None = None, error: str | None = None) -> None:
        state = notification.payment or notification.refund
        integration_log.record(
            provider=provider_name, operation=f"webhook.{notification.event_type}", direction="inbound",
            status=status, result=result, external_event_id=notification.event_id,
            payment_id=(event.payment_id if event else None) or link.get("payment_id"),
            refund_id=(event.refund_id if event else None) or link.get("refund_id"),
            amount_cents=state.amount_cents if state else None, currency=state.currency if state else None,
            external_reference=(getattr(state, "provider_payment_id", None) or getattr(state, "provider_refund_id", None)
                                if state else notification.capture_order_id),
            attempt=event.attempts if event else None, error=error,
        )

    link: dict = {}
    event = _claim_event(db, provider_name, notification)
    if event is None:
        db.commit()
        log.info("webhook duplicate", extra={**log_extra, "outcome": "duplicate"})
        _log("duplicate", "already_processed")
        return 200, {"status": "duplicate"}
    db.commit()  # persist the receipt before doing any work

    try:
        outcome = _process(db, provider_name, provider, notification, actor, link)
        event = _claim_event(db, provider_name, notification)
        if event is None:  # processed concurrently by another delivery
            db.rollback()
            _log("duplicate", "processed_concurrently")
            return 200, {"status": "duplicate"}
        status = "ignored" if outcome.startswith("ignored") or outcome in ("unmatched", "duplicate") else "processed"
        _finish(event, status, None if status == "processed" else outcome)
        event.payment_id = link.get("payment_id")
        event.refund_id = link.get("refund_id")
        db.commit()
        log.info("webhook handled", extra={**log_extra, "outcome": outcome})
        _log("succeeded" if status == "processed" else "ignored", outcome, event)
        return 200, {"status": status, "outcome": outcome}
    except (PaymentMismatch, BusinessRuleError) as exc:
        # Permanent problem (e.g. amount mismatch): keep the audit note, stop provider retries.
        db.commit()
        event = _claim_event(db, provider_name, notification) or event
        _finish(event, "failed", f"rejected: {exc}")
        event.payment_id = link.get("payment_id")
        event.refund_id = link.get("refund_id")
        db.commit()
        log.warning("webhook rejected", extra={**log_extra, "outcome": "rejected"})
        _log("failed", "rejected", event, f"rejected: {exc}")
        return 200, {"status": "rejected"}
    except Exception as exc:  # noqa: BLE001 - recorded and retried by the provider
        db.rollback()
        event = _claim_event(db, provider_name, notification)
        if event is not None:
            _finish(event, "failed", f"error: {type(exc).__name__}")
            db.commit()
        log.exception("webhook processing error", extra=log_extra)
        _log("failed", "error", event, f"error: {type(exc).__name__}")
        return 500, {"status": "error"}


def _process(db: Session, provider_name: str, provider, n: WebhookNotification, actor, link: dict) -> str:
    """Apply the notification. ``link`` receives the matched payment / refund id."""
    if n.capture_order_id:
        # PayPal: buyer approved but never returned to our site -> capture server-side now.
        payment = db.execute(
            select(Payment).where(Payment.provider == provider_name, Payment.provider_order_id == n.capture_order_id)
        ).scalar_one_or_none()
        if payment is None:
            return "unmatched"
        link["payment_id"] = payment.id
        if payment.status == "succeeded":
            return "duplicate"
        state = provider.fetch_payment_state(n.capture_order_id, str(payment.id))
        return apply_payment_state(db, payment.id, state, actor=actor, source=f"webhook:{n.event_type}")
    if n.payment is not None:
        payment = _find_payment_for_state(db, provider_name, n.payment)
        if payment is None:
            return "unmatched"
        link["payment_id"] = payment.id
        return apply_payment_state(db, payment.id, n.payment, actor=actor, source=f"webhook:{n.event_type}")
    if n.refund is not None:
        refund = find_refund_for_state(db, provider_name, n.refund)
        if refund is None:
            return "unmatched"
        link["refund_id"] = refund.id
        return apply_refund_state(db, refund.id, n.refund, actor=actor, source=f"webhook:{n.event_type}")
    return "ignored_event_type"
