"""Stripe (test mode) via hosted Checkout Sessions.

Docs checked 2026-12-23 against stripe-python 17.2.0 (StripeClient, ``client.v1.*``):
  * Checkout Session create: mode=payment, line_items[].price_data, success_url, cancel_url,
    client_reference_id, metadata, payment_intent_data.metadata
  * Fulfilment events: checkout.session.completed (payment_status == "paid"),
    checkout.session.async_payment_succeeded / async_payment_failed, checkout.session.expired
  * Webhook signatures: ``client.construct_event(raw_body, Stripe-Signature, whsec_...)``
  * Refunds: refunds.create(payment_intent, amount, metadata) with an idempotency key
"""

from __future__ import annotations

import logging

import stripe

from .base import (
    CheckoutRequest,
    CheckoutSession,
    InvalidWebhook,
    ProviderPaymentState,
    ProviderRefundState,
    ProviderUnavailable,
    RefundRequest,
    WebhookNotification,
)

log = logging.getLogger("policydesk.stripe")

_REFUND_STATUS = {
    "succeeded": "succeeded",
    "pending": "pending",
    "requires_action": "pending",
    "failed": "failed",
    "canceled": "failed",
}


def _get(obj, key, default=None):
    try:
        value = obj[key]
    except (KeyError, TypeError):
        return default
    return default if value is None else value


def session_to_state(session) -> ProviderPaymentState:
    status = _get(session, "status")
    payment_status = _get(session, "payment_status")
    if payment_status == "paid":
        state = "succeeded"
    elif status == "expired":
        state = "canceled"
    else:
        state = "pending"
    pi = _get(session, "payment_intent")
    if pi is not None and not isinstance(pi, str):
        pi = _get(pi, "id")
    metadata = _get(session, "metadata", {}) or {}
    return ProviderPaymentState(
        status=state,
        payment_ref=_get(metadata, "payment_id") or _get(session, "client_reference_id"),
        provider_order_id=_get(session, "id"),
        provider_payment_id=pi,
        amount_cents=_get(session, "amount_total"),
        currency=(_get(session, "currency") or "").upper() or None,
    )


def refund_to_state(refund) -> ProviderRefundState:
    metadata = _get(refund, "metadata", {}) or {}
    return ProviderRefundState(
        status=_REFUND_STATUS.get(_get(refund, "status"), "pending"),
        provider_refund_id=_get(refund, "id"),
        refund_ref=_get(metadata, "refund_id"),
        amount_cents=_get(refund, "amount"),
        currency=(_get(refund, "currency") or "").upper() or None,
        failure_reason=_get(refund, "failure_reason"),
    )


class StripeProvider:
    name = "stripe"
    is_simulated = False

    def __init__(self, secret_key: str, webhook_secret: str):
        if not secret_key.startswith(("sk_test_", "rk_test_")):
            raise ValueError("Stripe provider only accepts test-mode keys")
        self._client = stripe.StripeClient(secret_key, max_network_retries=2)
        self._webhook_secret = webhook_secret

    # -------------------------------------------------------------- payments
    def create_checkout(self, req: CheckoutRequest) -> CheckoutSession:
        params = {
            "mode": "payment",
            "line_items": [
                {
                    "quantity": 1,
                    "price_data": {
                        "currency": req.currency.lower(),
                        "unit_amount": req.amount_cents,
                        "product_data": {"name": req.description},
                    },
                }
            ],
            "success_url": req.success_url + "&session_id={CHECKOUT_SESSION_ID}",
            "cancel_url": req.cancel_url,
            "client_reference_id": req.payment_id,
            "metadata": {"payment_id": req.payment_id},
            "payment_intent_data": {"metadata": {"payment_id": req.payment_id}},
            # USD only: Adaptive Pricing would let the customer pay in a local currency,
            # which our server-side amount/currency verification would (rightly) reject.
            "adaptive_pricing": {"enabled": False},
            # Cards settle synchronously in test mode; delayed methods (Klarna, bank
            # redirects) are out of scope for this MVP.
            "allowed_payment_method_types": ["card"],
        }
        if req.customer_email:
            params["customer_email"] = req.customer_email
        try:
            session = self._client.v1.checkout.sessions.create(
                params, options={"idempotency_key": f"checkout-{req.payment_id}"}
            )
        except stripe.StripeError as exc:
            log.warning("stripe checkout create failed", extra={"payment_id": req.payment_id})
            raise ProviderUnavailable(getattr(exc, "user_message", None) or "Stripe request failed") from exc
        return CheckoutSession(provider_order_id=session.id, checkout_url=session.url)

    def fetch_payment_state(self, provider_order_id: str, payment_id: str) -> ProviderPaymentState:
        try:
            session = self._client.v1.checkout.sessions.retrieve(provider_order_id)
        except stripe.StripeError as exc:
            raise ProviderUnavailable("Could not retrieve Stripe Checkout Session") from exc
        return session_to_state(session)

    def lookup_payment(self, provider_order_id: str, provider_payment_id: str | None) -> ProviderPaymentState:
        return self.fetch_payment_state(provider_order_id, "")  # retrieving a session is read-only

    def lookup_refund(self, provider_refund_id: str) -> ProviderRefundState:
        try:
            refund = self._client.v1.refunds.retrieve(provider_refund_id)
        except stripe.StripeError as exc:
            raise ProviderUnavailable("Could not retrieve Stripe refund") from exc
        return refund_to_state(refund)

    def cancel_checkout(self, provider_order_id: str) -> bool:
        try:
            session = self._client.v1.checkout.sessions.retrieve(provider_order_id)
            if _get(session, "status") == "open":
                self._client.v1.checkout.sessions.expire(provider_order_id)
                return True
            return _get(session, "payment_status") != "paid"
        except stripe.StripeError as exc:
            raise ProviderUnavailable("Could not expire Stripe Checkout Session") from exc

    def refund(self, req: RefundRequest) -> ProviderRefundState:
        if not req.provider_payment_id:
            raise ProviderUnavailable("Payment has no Stripe PaymentIntent reference")
        try:
            refund = self._client.v1.refunds.create(
                {
                    "payment_intent": req.provider_payment_id,
                    "amount": req.amount_cents,
                    "reason": "requested_by_customer",
                    "metadata": {"refund_id": req.refund_id, "payment_id": req.payment_id},
                },
                options={"idempotency_key": f"refund-{req.refund_id}"},
            )
        except stripe.InvalidRequestError as exc:
            # Permanent rejection (e.g. amount exceeds what is refundable on Stripe's side).
            return ProviderRefundState(status="failed", refund_ref=req.refund_id, failure_reason=str(exc.user_message or exc))
        except stripe.StripeError as exc:
            raise ProviderUnavailable("Stripe refund request failed") from exc
        return refund_to_state(refund)

    # -------------------------------------------------------------- webhooks
    def parse_webhook(self, headers: dict[str, str], body: bytes) -> WebhookNotification:
        if not self._webhook_secret:
            raise InvalidWebhook("Stripe webhook secret is not configured")
        signature = headers.get("stripe-signature")
        if not signature:
            raise InvalidWebhook("Missing Stripe-Signature header")
        try:
            event = self._client.construct_event(body, signature, self._webhook_secret)
        except (stripe.SignatureVerificationError, ValueError) as exc:
            raise InvalidWebhook("Invalid Stripe webhook signature") from exc
        return notification_from_event(event.to_dict() if hasattr(event, "to_dict") else dict(event))


def notification_from_event(event: dict) -> WebhookNotification:
    """Map a verified Stripe event to a provider-neutral notification (pure; unit-tested)."""
    etype = event["type"]
    obj = event["data"]["object"]
    payment = refund = None
    if etype in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        payment = session_to_state(obj)
    elif etype == "checkout.session.async_payment_failed":
        s = session_to_state(obj)
        payment = ProviderPaymentState(**{**s.__dict__, "status": "failed", "failure_reason": "Payment failed"})
    elif etype == "checkout.session.expired":
        s = session_to_state(obj)
        payment = ProviderPaymentState(**{**s.__dict__, "status": "canceled"})
    elif etype == "payment_intent.payment_failed":
        # An attempt was declined. The Checkout Session stays open (customer may retry), so we
        # only record the reason; the payment becomes "failed" when the checkout closes.
        err = _get(obj, "last_payment_error", {}) or {}
        payment = ProviderPaymentState(
            status="pending",
            payment_ref=_get(_get(obj, "metadata", {}) or {}, "payment_id"),
            provider_payment_id=_get(obj, "id"),
            amount_cents=_get(obj, "amount"),
            currency=(_get(obj, "currency") or "").upper() or None,
            failure_reason=_get(err, "message") or "Card declined",
        )
    elif etype in ("refund.created", "refund.updated", "refund.failed"):
        refund = refund_to_state(obj)
    return WebhookNotification(event_id=event["id"], event_type=etype, payload=event, payment=payment, refund=refund)
