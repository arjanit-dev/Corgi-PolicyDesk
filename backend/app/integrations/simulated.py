"""SIMULATED provider — no external calls, no real money, clearly labelled everywhere.

Used for: seeded historical payments, local demos without sandbox credentials, and CI/E2E
tests. It goes through exactly the same payment/refund state machine as Stripe and PayPal;
only the "provider" side is faked. Disabled with ENABLE_SIMULATED_PAYMENTS=false.
"""

from __future__ import annotations

import uuid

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


class SimulatedProvider:
    name = "simulated"
    is_simulated = True

    def __init__(self, frontend_url: str):
        self._frontend_url = frontend_url.rstrip("/")

    def create_checkout(self, req: CheckoutRequest) -> CheckoutSession:
        return CheckoutSession(
            provider_order_id=f"sim_order_{uuid.uuid4().hex[:16]}",
            checkout_url=f"{self._frontend_url}/portal/pay/simulated/{req.payment_id}",
        )

    def fetch_payment_state(self, provider_order_id: str, payment_id: str) -> ProviderPaymentState:
        # The outcome is decided explicitly through the simulate endpoint.
        return ProviderPaymentState(status="pending", payment_ref=payment_id, provider_order_id=provider_order_id)

    def lookup_payment(self, provider_order_id: str, provider_payment_id: str | None) -> ProviderPaymentState:
        raise ProviderUnavailable("Simulated payments have no external provider record")

    def lookup_refund(self, provider_refund_id: str) -> ProviderRefundState:
        raise ProviderUnavailable("Simulated refunds have no external provider record")

    def cancel_checkout(self, provider_order_id: str) -> bool:
        return True

    def refund(self, req: RefundRequest) -> ProviderRefundState:
        return ProviderRefundState(
            status="succeeded",
            provider_refund_id=f"sim_re_{uuid.uuid4().hex[:16]}",
            refund_ref=req.refund_id,
            amount_cents=req.amount_cents,
            currency=req.currency,
        )

    def parse_webhook(self, headers: dict[str, str], body: bytes) -> WebhookNotification:
        raise InvalidWebhook("The simulated provider does not receive webhooks")
