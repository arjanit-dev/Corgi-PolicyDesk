"""Payment provider abstraction.

Each provider translates its own API into these provider-neutral value objects, so the
payment/refund services contain one state machine for all providers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

PaymentStatus = Literal["pending", "succeeded", "failed", "canceled"]
RefundStatus = Literal["pending", "succeeded", "failed"]


class InvalidWebhook(Exception):
    """Signature verification failed or the payload is malformed. Respond 400."""


class ProviderUnavailable(Exception):
    """Provider not configured or a network / 5xx failure. Safe to retry."""


@dataclass(frozen=True)
class CheckoutSession:
    provider_order_id: str
    checkout_url: str


@dataclass(frozen=True)
class ProviderPaymentState:
    status: PaymentStatus
    payment_ref: str | None = None  # our payment id, echoed back via metadata / custom_id
    provider_order_id: str | None = None
    provider_payment_id: str | None = None
    amount_cents: int | None = None
    currency: str | None = None
    failure_reason: str | None = None


@dataclass(frozen=True)
class ProviderRefundState:
    status: RefundStatus
    provider_refund_id: str | None = None
    refund_ref: str | None = None  # our refund id
    amount_cents: int | None = None
    currency: str | None = None
    failure_reason: str | None = None


@dataclass(frozen=True)
class WebhookNotification:
    event_id: str
    event_type: str
    payload: dict
    payment: ProviderPaymentState | None = None
    refund: ProviderRefundState | None = None
    #: PayPal CHECKOUT.ORDER.APPROVED: the buyer approved but we still have to capture.
    capture_order_id: str | None = None
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CheckoutRequest:
    payment_id: str
    amount_cents: int
    currency: str
    description: str
    customer_email: str | None
    success_url: str
    cancel_url: str


@dataclass(frozen=True)
class RefundRequest:
    refund_id: str
    payment_id: str
    amount_cents: int
    currency: str
    provider_order_id: str | None
    provider_payment_id: str | None
    reason: str


class PaymentProvider(Protocol):
    name: str
    is_simulated: bool

    def create_checkout(self, req: CheckoutRequest) -> CheckoutSession: ...

    def fetch_payment_state(self, provider_order_id: str, payment_id: str) -> ProviderPaymentState:
        """Server-side source of truth used after a redirect (never trust the redirect itself)."""
        ...

    def cancel_checkout(self, provider_order_id: str) -> bool:
        """Close an unpaid checkout so it can no longer be paid. False if it was already paid."""
        ...

    def refund(self, req: RefundRequest) -> ProviderRefundState: ...

    def lookup_payment(self, provider_order_id: str, provider_payment_id: str | None) -> ProviderPaymentState:
        """Read-only: the provider's current record of a payment. Never captures or changes anything."""
        ...

    def lookup_refund(self, provider_refund_id: str) -> ProviderRefundState:
        """Read-only: the provider's current record of a refund."""
        ...

    def parse_webhook(self, headers: dict[str, str], body: bytes) -> WebhookNotification: ...
