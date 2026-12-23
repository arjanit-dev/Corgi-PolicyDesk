"""Database models.

Design notes
* UUID primary keys for every externally visible resource (no enumerable IDs).
* Monetary columns are BIGINT cents. Coverage dates are DATE; system events are TIMESTAMPTZ (UTC).
* ``coverage_revisions`` and ``ledger_entries`` are append-only: a trigger created in the
  initial migration rejects UPDATE and DELETE on them.
* ``effective_date`` (when a financial event applies to coverage) is always stored
  separately from ``recorded_at`` (when the system recorded it).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ------------------------------------------------------------------------------ identity


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('broker', 'policyholder')", name="ck_users_role"),
        CheckConstraint(
            "(role = 'broker' AND customer_id IS NULL) OR (role = 'policyholder' AND customer_id IS NOT NULL)",
            name="ck_users_role_customer",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = _created_at()

    customer: Mapped[Customer | None] = relationship(back_populates="users")


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (CheckConstraint("char_length(state) = 2", name="ck_customers_state"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    industry: Mapped[str] = mapped_column(String(100), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    address_line1: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    city: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    state: Mapped[str] = mapped_column(String(2), nullable=False)
    postal_code: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    users: Mapped[list[User]] = relationship(back_populates="customer")
    policies: Mapped[list[Policy]] = relationship(back_populates="customer")


# ------------------------------------------------------------------------------ policies


class InsuranceProduct(Base):
    """One commercial product. ``coverage_options`` is the catalogue of coverages a broker
    can attach, each with a default limit and annual premium (brokers may override)."""

    __tablename__ = "insurance_products"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    coverage_options: Mapped[list] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = _created_at()


class Policy(Base):
    __tablename__ = "policies"
    __table_args__ = (
        CheckConstraint("end_date > start_date", name="ck_policies_term"),
        CheckConstraint("end_date - start_date <= 366", name="ck_policies_max_term"),
        CheckConstraint("status IN ('active', 'cancelled')", name="ck_policies_status"),
        CheckConstraint(
            "(status = 'cancelled') = (cancellation_effective_date IS NOT NULL)",
            name="ck_policies_cancellation_consistency",
        ),
        CheckConstraint(
            "cancellation_effective_date IS NULL OR "
            "(cancellation_effective_date >= start_date AND cancellation_effective_date < end_date)",
            name="ck_policies_cancellation_in_term",
        ),
        Index("ix_policies_customer_status", "customer_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    policy_number: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("insurance_products.id"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)  # exclusive
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    cancellation_effective_date: Mapped[date | None] = mapped_column(Date)
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Incremented on every financial mutation; used for optimistic "preview then confirm" checks.
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()

    customer: Mapped[Customer] = relationship(back_populates="policies")
    product: Mapped[InsuranceProduct] = relationship()
    coverages: Mapped[list[Coverage]] = relationship(
        back_populates="policy", order_by="Coverage.created_at"
    )


class Coverage(Base):
    __tablename__ = "coverages"
    __table_args__ = (
        CheckConstraint("kind IN ('base', 'additional')", name="ck_coverages_kind"),
        CheckConstraint("limit_cents > 0", name="ck_coverages_limit"),
        UniqueConstraint("policy_id", "code", name="uq_coverages_policy_code"),
        Index("uq_coverages_one_base", "policy_id", unique=True, postgresql_where=text("kind = 'base'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policies.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    limit_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()

    policy: Mapped[Policy] = relationship(back_populates="coverages")
    revisions: Mapped[list[CoverageRevision]] = relationship(
        back_populates="coverage", order_by="CoverageRevision.revision_number"
    )

    @property
    def current_revision(self) -> CoverageRevision:
        return self.revisions[-1]


class CoverageRevision(Base):
    """Immutable snapshot of a coverage's financial terms. The highest revision_number is current."""

    __tablename__ = "coverage_revisions"
    __table_args__ = (
        UniqueConstraint("coverage_id", "revision_number", name="uq_coverage_revisions_number"),
        CheckConstraint("end_date >= effective_date", name="ck_coverage_revisions_period"),
        CheckConstraint("annual_premium_cents > 0", name="ck_coverage_revisions_annual"),
        CheckConstraint("covered_days = end_date - effective_date", name="ck_coverage_revisions_days"),
        CheckConstraint("premium_cents >= 0", name="ck_coverage_revisions_premium"),
        CheckConstraint(
            "change_type IN ('initial', 'correction', 'cancellation')", name="ck_coverage_revisions_change"
        ),
        CheckConstraint(
            "(revision_number = 1) = (supersedes_revision_id IS NULL)", name="ck_coverage_revisions_chain"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    coverage_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("coverages.id"), nullable=False, index=True)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    supersedes_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("coverage_revisions.id"), unique=True
    )
    change_type: Mapped[str] = mapped_column(String(20), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)  # exclusive
    annual_premium_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    covered_days: Mapped[int] = mapped_column(Integer, nullable=False)
    premium_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    calculation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()

    coverage: Mapped[Coverage] = relationship(back_populates="revisions")


class PolicyEvent(Base):
    """Business timeline of a policy (issued, coverage added, corrected, paid, cancelled, refunded).

    ``idempotency_key`` makes every broker mutation safely retryable: the same key can only
    ever produce one event (and therefore one set of ledger entries).
    """

    __tablename__ = "policy_events"
    __table_args__ = (Index("ix_policy_events_policy_time", "policy_id", "occurred_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policies.id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    customer_summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)

    actor: Mapped[User | None] = relationship()


# ------------------------------------------------------------------------------ money


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint(
            "entry_type IN ('charge','debit_adjustment','credit_adjustment','cancellation_credit','payment','refund')",
            name="ck_ledger_entry_type",
        ),
        CheckConstraint(
            "(entry_type IN ('charge','debit_adjustment','refund') AND amount_cents > 0) OR "
            "(entry_type IN ('credit_adjustment','cancellation_credit','payment') AND amount_cents < 0)",
            name="ck_ledger_sign",
        ),
        CheckConstraint("currency = 'USD'", name="ck_ledger_currency"),
        CheckConstraint(
            "(entry_type = 'payment') = (payment_id IS NOT NULL)", name="ck_ledger_payment_ref"
        ),
        CheckConstraint("(entry_type = 'refund') = (refund_id IS NOT NULL)", name="ck_ledger_refund_ref"),
        CheckConstraint(
            "(entry_type IN ('charge','debit_adjustment','credit_adjustment','cancellation_credit')) "
            "= (coverage_revision_id IS NOT NULL)",
            name="ck_ledger_revision_ref",
        ),
        CheckConstraint(
            "entry_type NOT IN ('debit_adjustment','credit_adjustment','cancellation_credit') "
            "OR related_entry_id IS NOT NULL",
            name="ck_ledger_adjustment_references_original",
        ),
        # A payment / refund / coverage revision can be posted to the ledger at most once.
        Index("uq_ledger_payment", "payment_id", unique=True, postgresql_where=text("payment_id IS NOT NULL")),
        Index("uq_ledger_refund", "refund_id", unique=True, postgresql_where=text("refund_id IS NOT NULL")),
        Index(
            "uq_ledger_revision", "coverage_revision_id", unique=True,
            postgresql_where=text("coverage_revision_id IS NOT NULL"),
        ),
        Index("ix_ledger_policy_recorded", "policy_id", "recorded_at"),
        Index("ix_ledger_customer", "customer_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    # Monotonic insertion order. Entries posted in one transaction can share recorded_at,
    # so statements order by (recorded_at, seq) to stay deterministic.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False, unique=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policies.id"), nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(30), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)  # signed, see app/finance/ledger.py
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    customer_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    calculation: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    coverage_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("coverages.id"))
    coverage_revision_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("coverage_revisions.id"))
    related_entry_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ledger_entries.id"))
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id"))
    refund_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("refunds.id"))
    policy_event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("policy_events.id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    coverage: Mapped[Coverage | None] = relationship()
    revision: Mapped[CoverageRevision | None] = relationship()
    payment: Mapped[Payment | None] = relationship(foreign_keys=[payment_id])
    refund: Mapped[Refund | None] = relationship(foreign_keys=[refund_id])
    creator: Mapped[User | None] = relationship()


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("provider IN ('stripe', 'paypal', 'simulated')", name="ck_payments_provider"),
        CheckConstraint("status IN ('pending', 'succeeded', 'failed', 'canceled')", name="ck_payments_status"),
        CheckConstraint("amount_cents > 0", name="ck_payments_amount"),
        CheckConstraint("currency = 'USD'", name="ck_payments_currency"),
        CheckConstraint("(status = 'succeeded') = (succeeded_at IS NOT NULL)", name="ck_payments_succeeded_at"),
        UniqueConstraint("provider", "provider_order_id", name="uq_payments_provider_order"),
        UniqueConstraint("provider", "provider_payment_id", name="uq_payments_provider_payment"),
        # Concurrency guard: at most one in-flight payment per policy.
        Index("uq_payments_one_pending_per_policy", "policy_id", unique=True,
              postgresql_where=text("status = 'pending'")),
        Index("ix_payments_customer", "customer_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policies.id"), nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    provider_order_id: Mapped[str | None] = mapped_column(String(255))  # Stripe Checkout Session / PayPal order
    provider_payment_id: Mapped[str | None] = mapped_column(String(255))  # PaymentIntent / PayPal capture
    checkout_url: Mapped[str | None] = mapped_column(Text)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    succeeded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    policy: Mapped[Policy] = relationship()


class Refund(Base):
    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'succeeded', 'failed')", name="ck_refunds_status"),
        CheckConstraint("amount_cents > 0", name="ck_refunds_amount"),
        CheckConstraint("currency = 'USD'", name="ck_refunds_currency"),
        CheckConstraint("(status = 'succeeded') = (succeeded_at IS NOT NULL)", name="ck_refunds_succeeded_at"),
        UniqueConstraint("provider", "provider_refund_id", name="uq_refunds_provider_refund"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"), nullable=False, index=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policies.id"), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    provider_refund_id: Mapped[str | None] = mapped_column(String(255))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    succeeded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    payment: Mapped[Payment] = relationship()


class WebhookEvent(Base):
    """Every provider event we receive. (provider, external_event_id) is unique, which is what
    makes duplicate deliveries harmless."""

    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("provider", "external_event_id", name="uq_webhook_events_external"),
        CheckConstraint("status IN ('received', 'processed', 'ignored', 'failed')", name="ck_webhook_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    external_event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="received")
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id"))
    refund_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("refunds.id"))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IntegrationEvent(Base):
    """One interaction between PolicyDesk and an external payment provider: an outbound API
    call (create checkout, look up a payment, refund ...) or an inbound webhook delivery.

    Written in its own short transaction so a failed call is still recorded when the business
    transaction around it rolls back. For that reason it holds plain UUIDs, not foreign keys.
    Never stores credentials, authorization headers, card data or raw provider payloads.
    """

    __tablename__ = "integration_events"
    __table_args__ = (
        CheckConstraint("direction IN ('outbound', 'inbound')", name="ck_integration_direction"),
        CheckConstraint("status IN ('succeeded', 'failed', 'pending', 'ignored', 'duplicate')",
                        name="ck_integration_status"),
        Index("ix_integration_events_occurred", "occurred_at"),
        Index("ix_integration_events_payment", "payment_id"),
        Index("ix_integration_events_refund", "refund_id"),
        Index("ix_integration_events_policy", "policy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    operation: Mapped[str] = mapped_column(String(60), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    #: What the provider reported (paid, pending, refunded ...), distinct from whether the call worked.
    result: Mapped[str | None] = mapped_column(String(40))
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    policy_id: Mapped[uuid.UUID | None] = mapped_column()
    payment_id: Mapped[uuid.UUID | None] = mapped_column()
    refund_id: Mapped[uuid.UUID | None] = mapped_column()
    amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(String(3))
    external_reference: Mapped[str | None] = mapped_column(String(255))
    external_event_id: Mapped[str | None] = mapped_column(String(255))
    correlation_id: Mapped[str | None] = mapped_column(String(32))
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity", "entity_type", "entity_id"),
                      Index("ix_audit_logs_created", "created_at"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=_uuid)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    actor_label: Mapped[str] = mapped_column(String(254), nullable=False)  # e-mail or "system:stripe-webhook"
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("policies.id"), index=True)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = _created_at()


__all__ = [
    "AuditLog",
    "Base",
    "Coverage",
    "CoverageRevision",
    "Customer",
    "InsuranceProduct",
    "IntegrationEvent",
    "LedgerEntry",
    "Payment",
    "Policy",
    "PolicyEvent",
    "Refund",
    "User",
    "WebhookEvent",
]
