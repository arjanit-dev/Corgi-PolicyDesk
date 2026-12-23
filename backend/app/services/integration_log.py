"""Integration log: what happened between PolicyDesk and the payment providers.

The business Activity Log answers *what a person did*; this log answers *which provider call
or webhook happened, how it went and how long it took*. Rows are written in their own
transaction (see ``record``) so a provider failure is still visible after the business
transaction around it has rolled back.

Only sanitized, non-sensitive fields are stored: provider references, amounts, status, a
short error message. Never credentials, authorization headers, card data or raw payloads.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any, TypeVar

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.logging import request_id_var
from app.integrations.base import ProviderPaymentState, ProviderRefundState, ProviderUnavailable
from app.models import Customer, IntegrationEvent, Payment, Policy, Refund

log = logging.getLogger("policydesk.integrations")
T = TypeVar("T")

_SECRET_PATTERNS = [
    re.compile(r"(sk|rk|pk)_(test|live)_[A-Za-z0-9]+"),
    re.compile(r"whsec_[A-Za-z0-9]+"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"\b\d{13,19}\b"),  # anything that could be a card number
]


def sanitize(message: str | None, limit: int = 300) -> str | None:
    if not message:
        return None
    for pattern in _SECRET_PATTERNS:
        message = pattern.sub("[redacted]", message)
    return message[:limit]


def _uuid(value: Any) -> uuid.UUID | None:
    if value is None or value == "":
        return None
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except ValueError:
        return None


def record(**fields: Any) -> None:
    """Append one integration event in an independent transaction. Never raises: a logging
    failure must not turn a successful payment into an error."""
    try:
        with SessionLocal() as s:
            payment_id = _uuid(fields.get("payment_id"))
            refund_id = _uuid(fields.get("refund_id"))
            policy_id = _uuid(fields.get("policy_id"))
            if policy_id is None and payment_id is not None:
                policy_id = s.execute(select(Payment.policy_id).where(Payment.id == payment_id)).scalar()
            if policy_id is None and refund_id is not None:
                policy_id = s.execute(select(Refund.policy_id).where(Refund.id == refund_id)).scalar()
            operation = fields["operation"]
            attempt = fields.pop("attempt", None)
            if attempt is None and (payment_id or refund_id) and fields.get("direction") == "outbound":
                prior = s.execute(
                    select(func.count()).select_from(IntegrationEvent).where(
                        IntegrationEvent.operation == operation,
                        IntegrationEvent.payment_id == payment_id if refund_id is None
                        else IntegrationEvent.refund_id == refund_id,
                    )
                ).scalar_one()
                attempt = prior + 1
            s.add(IntegrationEvent(
                provider=fields["provider"], operation=operation, direction=fields["direction"],
                status=fields["status"], result=fields.get("result"),
                is_simulated=bool(fields.get("is_simulated", False)),
                policy_id=policy_id, payment_id=payment_id, refund_id=refund_id,
                amount_cents=fields.get("amount_cents"), currency=fields.get("currency"),
                external_reference=fields.get("external_reference"),
                external_event_id=fields.get("external_event_id"),
                correlation_id=request_id_var.get() if request_id_var.get() != "-" else None,
                attempt=attempt or 1, duration_ms=fields.get("duration_ms"),
                error=sanitize(fields.get("error")), details=fields.get("details") or {},
            ))
            s.commit()
    except Exception:  # noqa: BLE001 - observability must never break the money path
        log.exception("could not record integration event", extra={"provider": fields.get("provider")})


def _state_fields(result: Any) -> dict:
    if isinstance(result, ProviderPaymentState):
        return {"result": result.status, "amount_cents": result.amount_cents, "currency": result.currency,
                "external_reference": result.provider_payment_id or result.provider_order_id,
                "status": "pending" if result.status == "pending" else "succeeded"}
    if isinstance(result, ProviderRefundState):
        return {"result": result.status, "amount_cents": result.amount_cents, "currency": result.currency,
                "external_reference": result.provider_refund_id,
                "status": {"pending": "pending", "failed": "failed"}.get(result.status, "succeeded"),
                "error": result.failure_reason}
    return {}


class InstrumentedProvider:
    """Wraps a payment provider and records every outbound call. Behaviour is unchanged:
    results and exceptions pass straight through."""

    def __init__(self, inner: Any):
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    @property
    def inner(self) -> Any:
        return self._inner

    def _call(self, operation: str, fn: Callable[[], T], context: dict) -> T:
        started = time.perf_counter()
        base = {"provider": self._inner.name, "operation": operation, "direction": "outbound",
                "is_simulated": getattr(self._inner, "is_simulated", False), **context}
        try:
            result = fn()
        except ProviderUnavailable as exc:
            record(**base, status="failed", result="unavailable", error=str(exc),
                   duration_ms=int((time.perf_counter() - started) * 1000))
            raise
        except Exception as exc:
            record(**base, status="failed", result="error", error=type(exc).__name__,
                   duration_ms=int((time.perf_counter() - started) * 1000))
            raise
        record(**{**base, "status": "succeeded", **{k: v for k, v in _state_fields(result).items() if v is not None},
                  **({"external_reference": result.provider_order_id, "result": "created"}
                     if operation == "checkout.create" else {})},
               duration_ms=int((time.perf_counter() - started) * 1000))
        return result

    def create_checkout(self, req):
        return self._call("checkout.create", lambda: self._inner.create_checkout(req),
                          {"payment_id": req.payment_id, "amount_cents": req.amount_cents, "currency": req.currency})

    def fetch_payment_state(self, provider_order_id: str, payment_id: str):
        operation = "order.capture" if self._inner.name == "paypal" else "checkout.retrieve"
        return self._call(operation, lambda: self._inner.fetch_payment_state(provider_order_id, payment_id),
                          {"payment_id": payment_id, "external_reference": provider_order_id})

    def cancel_checkout(self, provider_order_id: str):
        return self._call("checkout.cancel", lambda: self._inner.cancel_checkout(provider_order_id),
                          {"external_reference": provider_order_id,
                           "payment_id": _payment_for_order(self._inner.name, provider_order_id)})

    def refund(self, req):
        return self._call("refund.create", lambda: self._inner.refund(req),
                          {"payment_id": req.payment_id, "refund_id": req.refund_id,
                           "amount_cents": req.amount_cents, "currency": req.currency})

    def lookup_payment(self, provider_order_id: str, provider_payment_id: str | None, payment_id: str):
        return self._call("reconcile.payment_lookup",
                          lambda: self._inner.lookup_payment(provider_order_id, provider_payment_id),
                          {"payment_id": payment_id, "external_reference": provider_payment_id or provider_order_id})

    def lookup_refund(self, provider_refund_id: str, refund_id: str):
        return self._call("reconcile.refund_lookup", lambda: self._inner.lookup_refund(provider_refund_id),
                          {"refund_id": refund_id, "external_reference": provider_refund_id})


def _payment_for_order(provider: str, order_id: str) -> uuid.UUID | None:
    try:
        with SessionLocal() as s:
            return s.execute(select(Payment.id).where(Payment.provider == provider,
                                                      Payment.provider_order_id == order_id)).scalar()
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------------------ query


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def list_events(
    db: Session,
    *,
    provider: str | None = None,
    operation: str | None = None,
    status: str | None = None,
    policy: str | None = None,
    customer: str | None = None,
    reference: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 500,
) -> dict:
    q = (
        select(IntegrationEvent, Policy.policy_number, Customer.legal_name, Customer.id)
        .outerjoin(Policy, Policy.id == IntegrationEvent.policy_id)
        .outerjoin(Customer, Customer.id == Policy.customer_id)
    )
    if provider:
        q = q.where(IntegrationEvent.provider == provider)
    if operation:
        q = q.where(IntegrationEvent.operation.ilike(f"%{operation}%"))
    if status:
        q = q.where(IntegrationEvent.status == status)
    if policy:
        q = q.where(Policy.policy_number.ilike(f"%{policy}%"))
    if customer:
        q = q.where(Customer.legal_name.ilike(f"%{customer}%"))
    if reference:
        like = f"%{reference}%"
        q = q.where(or_(IntegrationEvent.external_reference.ilike(like), IntegrationEvent.external_event_id.ilike(like)))
    if date_from:
        q = q.where(IntegrationEvent.occurred_at >= date_from)
    if date_to:
        q = q.where(IntegrationEvent.occurred_at < date_to)
    rows = db.execute(q.order_by(IntegrationEvent.occurred_at.desc()).limit(limit)).all()

    items = [
        {
            "id": str(e.id), "occurred_at": _iso(e.occurred_at), "provider": e.provider, "operation": e.operation,
            "direction": e.direction, "status": e.status, "result": e.result, "is_simulated": e.is_simulated,
            "policy_id": str(e.policy_id) if e.policy_id else None, "policy_number": number,
            "customer_id": str(cid) if cid else None, "customer_name": cname,
            "payment_id": str(e.payment_id) if e.payment_id else None,
            "refund_id": str(e.refund_id) if e.refund_id else None,
            "amount_cents": e.amount_cents, "currency": e.currency,
            "external_reference": e.external_reference, "external_event_id": e.external_event_id,
            "correlation_id": e.correlation_id, "attempt": e.attempt, "duration_ms": e.duration_ms,
            "error": e.error, "reconstructed": bool((e.details or {}).get("reconstructed")),
        }
        for e, number, cname, cid in rows
    ]
    real = [i for i in items if not i["is_simulated"]]
    last_ok = next((i["occurred_at"] for i in real if i["status"] == "succeeded"), None)
    return {
        "items": items,
        "summary": {
            "total": len(items),
            "succeeded": sum(1 for i in items if i["status"] == "succeeded"),
            "failed": sum(1 for i in items if i["status"] == "failed"),
            "pending": sum(1 for i in items if i["status"] == "pending"),
            "last_successful_provider_interaction": last_ok,
        },
    }
