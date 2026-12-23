"""PayPal sandbox via the Orders v2 / Payments v2 REST APIs (httpx, no SDK).

Docs checked 2026-12-23:
  * OAuth: POST /v1/oauth2/token (client_credentials, HTTP Basic)
  * Create order: POST /v2/checkout/orders  intent=CAPTURE, purchase_units[].custom_id,
    payment_source.paypal.experience_context.{return_url,cancel_url}; approval link rel
    "payer-action" (or "approve" for legacy flows)
  * Capture: POST /v2/checkout/orders/{id}/capture  (PayPal-Request-Id = idempotency key)
  * Refund: POST /v2/payments/captures/{capture_id}/refund
  * Webhook verification: POST /v1/notifications/verify-webhook-signature -> verification_status
  * Events (Payments v2): PAYMENT.CAPTURE.COMPLETED / DECLINED / PENDING / REFUNDED / REVERSED,
    PAYMENT.REFUND.PENDING / FAILED, CHECKOUT.ORDER.APPROVED
"""

from __future__ import annotations

import json
import logging
import threading
import time
from decimal import Decimal

import httpx

from app.finance.money import dollars_to_cents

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

log = logging.getLogger("policydesk.paypal")

_CAPTURE_STATUS = {
    "COMPLETED": "succeeded",
    # A refunded capture was still collected; the refunds are tracked as their own records.
    "PARTIALLY_REFUNDED": "succeeded",
    "REFUNDED": "succeeded",
    "PENDING": "pending",
    "DECLINED": "failed",
    "FAILED": "failed",
}
_REFUND_STATUS = {"COMPLETED": "succeeded", "PENDING": "pending", "FAILED": "failed", "CANCELLED": "failed"}


def cents_to_value(cents: int) -> str:
    return str((Decimal(cents) / 100).quantize(Decimal("0.01")))


def _amount(obj: dict | None) -> tuple[int | None, str | None]:
    if not obj:
        return None, None
    return dollars_to_cents(obj["value"]), obj.get("currency_code")


def capture_to_state(capture: dict, order_id: str | None = None) -> ProviderPaymentState:
    amount, currency = _amount(capture.get("amount"))
    related = (capture.get("supplementary_data") or {}).get("related_ids") or {}
    status = _CAPTURE_STATUS.get(capture.get("status", ""), "pending")
    reason = None
    if status == "failed":
        reason = (capture.get("status_details") or {}).get("reason") or "Payment declined by PayPal"
    return ProviderPaymentState(
        status=status,
        payment_ref=capture.get("custom_id"),
        provider_order_id=order_id or related.get("order_id"),
        provider_payment_id=capture.get("id"),
        amount_cents=amount,
        currency=currency,
        failure_reason=reason,
    )


def order_to_state(order: dict) -> ProviderPaymentState:
    unit = (order.get("purchase_units") or [{}])[0]
    captures = ((unit.get("payments") or {}).get("captures")) or []
    if captures:
        return capture_to_state({**captures[0], "custom_id": captures[0].get("custom_id") or unit.get("custom_id")},
                                order.get("id"))
    amount, currency = _amount(unit.get("amount"))
    status = {"VOIDED": "canceled"}.get(order.get("status", ""), "pending")
    return ProviderPaymentState(
        status=status, payment_ref=unit.get("custom_id"), provider_order_id=order.get("id"),
        amount_cents=amount, currency=currency,
    )


def refund_to_state(refund: dict) -> ProviderRefundState:
    amount, currency = _amount(refund.get("amount"))
    status = _REFUND_STATUS.get(refund.get("status", ""), "pending")
    return ProviderRefundState(
        status=status,
        provider_refund_id=refund.get("id"),
        refund_ref=refund.get("custom_id"),
        amount_cents=amount,
        currency=currency,
        failure_reason=(refund.get("status_details") or {}).get("reason") if status == "failed" else None,
    )


def notification_from_event(event: dict) -> WebhookNotification:
    """Map a verified PayPal webhook event to a provider-neutral notification (pure; unit-tested)."""
    etype = event.get("event_type", "")
    resource = event.get("resource") or {}
    payment = refund = None
    capture_order_id = None
    if etype in ("PAYMENT.CAPTURE.COMPLETED", "PAYMENT.CAPTURE.DECLINED", "PAYMENT.CAPTURE.PENDING"):
        payment = capture_to_state(resource)
    elif etype in ("PAYMENT.CAPTURE.REFUNDED", "PAYMENT.REFUND.PENDING", "PAYMENT.REFUND.FAILED"):
        # For these events the resource is the refund object.
        refund = refund_to_state(resource)
        if etype == "PAYMENT.REFUND.FAILED":
            refund = ProviderRefundState(**{**refund.__dict__, "status": "failed"})
    elif etype == "CHECKOUT.ORDER.APPROVED":
        capture_order_id = resource.get("id")
    return WebhookNotification(
        event_id=event["id"], event_type=etype, payload=event, payment=payment, refund=refund,
        capture_order_id=capture_order_id,
    )


class PayPalProvider:
    name = "paypal"
    is_simulated = False

    def __init__(self, client_id: str, client_secret: str, webhook_id: str, base_url: str,
                 http: httpx.Client | None = None):
        if "sandbox" not in base_url:
            raise ValueError("PayPal provider only accepts the sandbox API")
        self._client_id = client_id
        self._client_secret = client_secret
        self._webhook_id = webhook_id
        self._base = base_url.rstrip("/")
        self._http = http or httpx.Client(timeout=20)
        self._token: tuple[str, float] | None = None
        self._lock = threading.Lock()

    # -------------------------------------------------------------- plumbing
    def _access_token(self) -> str:
        with self._lock:
            if self._token and self._token[1] > time.time() + 60:
                return self._token[0]
            try:
                resp = self._http.post(
                    f"{self._base}/v1/oauth2/token",
                    data={"grant_type": "client_credentials"},
                    auth=(self._client_id, self._client_secret),
                )
            except httpx.HTTPError as exc:
                raise ProviderUnavailable("PayPal authentication request failed") from exc
            if resp.status_code != 200:
                raise ProviderUnavailable(f"PayPal authentication failed ({resp.status_code})")
            data = resp.json()
            self._token = (data["access_token"], time.time() + int(data.get("expires_in", 300)))
            return self._token[0]

    def _request(self, method: str, path: str, *, json_body: dict | None = None,
                 request_id: str | None = None) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self._access_token()}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        if request_id:
            headers["PayPal-Request-Id"] = request_id
        try:
            resp = self._http.request(method, f"{self._base}{path}", json=json_body, headers=headers)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"PayPal request failed: {method} {path}") from exc
        if resp.status_code >= 500:
            raise ProviderUnavailable(f"PayPal returned {resp.status_code}")
        return resp

    @staticmethod
    def _issue(resp: httpx.Response) -> str | None:
        try:
            details = resp.json().get("details") or []
        except ValueError:
            return None
        return details[0].get("issue") if details else None

    # -------------------------------------------------------------- payments
    def create_checkout(self, req: CheckoutRequest) -> CheckoutSession:
        body = {
            "intent": "CAPTURE",
            "purchase_units": [
                {
                    "reference_id": req.payment_id,
                    "custom_id": req.payment_id,
                    "invoice_id": req.payment_id,
                    "description": req.description[:127],
                    "amount": {"currency_code": req.currency, "value": cents_to_value(req.amount_cents)},
                }
            ],
            "payment_source": {
                "paypal": {
                    "experience_context": {
                        "brand_name": "PolicyDesk (Sandbox)",
                        "user_action": "PAY_NOW",
                        "shipping_preference": "NO_SHIPPING",
                        "return_url": req.success_url,
                        "cancel_url": req.cancel_url,
                    }
                }
            },
        }
        resp = self._request("POST", "/v2/checkout/orders", json_body=body, request_id=f"order-{req.payment_id}")
        if resp.status_code not in (200, 201):
            raise ProviderUnavailable(f"PayPal order creation failed ({resp.status_code}: {self._issue(resp)})")
        order = resp.json()
        link = next((ln["href"] for ln in order.get("links", []) if ln.get("rel") in ("payer-action", "approve")), None)
        if not link:
            raise ProviderUnavailable("PayPal order has no approval link")
        return CheckoutSession(provider_order_id=order["id"], checkout_url=link)

    def fetch_payment_state(self, provider_order_id: str, payment_id: str) -> ProviderPaymentState:
        """Capture the approved order server-side (idempotent), or report its current state."""
        resp = self._request(
            "POST", f"/v2/checkout/orders/{provider_order_id}/capture", json_body={},
            request_id=f"capture-{payment_id}",
        )
        if resp.status_code in (200, 201):
            return order_to_state(resp.json())
        issue = self._issue(resp)
        if issue == "ORDER_ALREADY_CAPTURED":
            got = self._request("GET", f"/v2/checkout/orders/{provider_order_id}")
            return order_to_state(got.json())
        if issue in ("ORDER_NOT_APPROVED", "PAYER_ACTION_REQUIRED"):
            return ProviderPaymentState(status="pending", payment_ref=payment_id, provider_order_id=provider_order_id)
        if issue in ("INSTRUMENT_DECLINED", "TRANSACTION_REFUSED", "PAYER_CANNOT_PAY"):
            return ProviderPaymentState(status="failed", payment_ref=payment_id, provider_order_id=provider_order_id,
                                        failure_reason=f"PayPal declined the payment ({issue})")
        raise ProviderUnavailable(f"PayPal capture failed ({resp.status_code}: {issue})")

    def lookup_payment(self, provider_order_id: str, provider_payment_id: str | None) -> ProviderPaymentState:
        # GET only: fetch_payment_state() captures, which reconciliation must never do.
        if provider_payment_id:
            resp = self._request("GET", f"/v2/payments/captures/{provider_payment_id}")
            if resp.status_code == 200:
                return capture_to_state(resp.json(), provider_order_id)
        resp = self._request("GET", f"/v2/checkout/orders/{provider_order_id}")
        if resp.status_code != 200:
            raise ProviderUnavailable(f"PayPal lookup failed ({resp.status_code})")
        return order_to_state(resp.json())

    def lookup_refund(self, provider_refund_id: str) -> ProviderRefundState:
        resp = self._request("GET", f"/v2/payments/refunds/{provider_refund_id}")
        if resp.status_code != 200:
            raise ProviderUnavailable(f"PayPal refund lookup failed ({resp.status_code})")
        return refund_to_state(resp.json())

    def cancel_checkout(self, provider_order_id: str) -> bool:
        # A PayPal order only moves money when *we* capture it, so abandoning it is enough.
        return True

    def refund(self, req: RefundRequest) -> ProviderRefundState:
        if not req.provider_payment_id:
            raise ProviderUnavailable("Payment has no PayPal capture reference")
        body = {
            "amount": {"currency_code": req.currency, "value": cents_to_value(req.amount_cents)},
            "custom_id": req.refund_id,
            "note_to_payer": req.reason[:255],
        }
        resp = self._request(
            "POST", f"/v2/payments/captures/{req.provider_payment_id}/refund", json_body=body,
            request_id=f"refund-{req.refund_id}",
        )
        if resp.status_code in (200, 201):
            state = refund_to_state(resp.json())
            return ProviderRefundState(**{**state.__dict__, "refund_ref": state.refund_ref or req.refund_id})
        if 400 <= resp.status_code < 500:
            return ProviderRefundState(status="failed", refund_ref=req.refund_id,
                                       failure_reason=f"PayPal rejected the refund ({self._issue(resp)})")
        raise ProviderUnavailable(f"PayPal refund failed ({resp.status_code})")

    # -------------------------------------------------------------- webhooks
    def parse_webhook(self, headers: dict[str, str], body: bytes) -> WebhookNotification:
        if not self._webhook_id:
            raise InvalidWebhook("PayPal webhook id is not configured")
        try:
            event = json.loads(body)
        except ValueError as exc:
            raise InvalidWebhook("Malformed PayPal webhook body") from exc
        required = ["paypal-auth-algo", "paypal-cert-url", "paypal-transmission-id",
                    "paypal-transmission-sig", "paypal-transmission-time"]
        if any(not headers.get(h) for h in required):
            raise InvalidWebhook("Missing PayPal transmission headers")
        verification = {
            "auth_algo": headers["paypal-auth-algo"],
            "cert_url": headers["paypal-cert-url"],
            "transmission_id": headers["paypal-transmission-id"],
            "transmission_sig": headers["paypal-transmission-sig"],
            "transmission_time": headers["paypal-transmission-time"],
            "webhook_id": self._webhook_id,
            "webhook_event": event,
        }
        resp = self._request("POST", "/v1/notifications/verify-webhook-signature", json_body=verification)
        if resp.status_code != 200 or resp.json().get("verification_status") != "SUCCESS":
            raise InvalidWebhook("PayPal webhook signature verification failed")
        return notification_from_event(event)
