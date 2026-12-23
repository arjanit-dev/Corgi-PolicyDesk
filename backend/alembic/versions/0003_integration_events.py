"""Integration log: one row per interaction with an external payment provider.

Existing payments, refunds and webhook receipts are backfilled as *reconstructed* rows
(details.reconstructed = true, no duration), so history recorded before this table existed
stays visible. Nothing is invented: every reconstructed row maps to a stored record.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integration_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("operation", sa.String(60), nullable=False),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("result", sa.String(40)),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("policy_id", sa.Uuid()),
        sa.Column("payment_id", sa.Uuid()),
        sa.Column("refund_id", sa.Uuid()),
        sa.Column("amount_cents", sa.BigInteger()),
        sa.Column("currency", sa.String(3)),
        sa.Column("external_reference", sa.String(255)),
        sa.Column("external_event_id", sa.String(255)),
        sa.Column("correlation_id", sa.String(32)),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("error", sa.Text()),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.CheckConstraint("direction IN ('outbound', 'inbound')", name="ck_integration_direction"),
        sa.CheckConstraint("status IN ('succeeded', 'failed', 'pending', 'ignored', 'duplicate')",
                           name="ck_integration_status"),
    )
    op.create_index("ix_integration_events_occurred", "integration_events", ["occurred_at"])
    op.create_index("ix_integration_events_payment", "integration_events", ["payment_id"])
    op.create_index("ix_integration_events_refund", "integration_events", ["refund_id"])
    op.create_index("ix_integration_events_policy", "integration_events", ["policy_id"])

    # ---- backfill from records that already exist --------------------------------------
    op.execute("""
        INSERT INTO integration_events (id, occurred_at, provider, operation, direction, status, result,
            is_simulated, policy_id, payment_id, amount_cents, currency, external_reference, details)
        SELECT gen_random_uuid(), p.created_at, p.provider, 'checkout.create', 'outbound', 'succeeded', 'created',
               p.is_simulated, p.policy_id, p.id, p.amount_cents, p.currency, p.provider_order_id,
               '{"reconstructed": true}'::jsonb
        FROM payments p WHERE p.provider_order_id IS NOT NULL
    """)
    op.execute("""
        INSERT INTO integration_events (id, occurred_at, provider, operation, direction, status, result,
            is_simulated, policy_id, payment_id, refund_id, amount_cents, currency, external_reference, error, details)
        SELECT gen_random_uuid(), r.created_at, r.provider, 'refund.create', 'outbound',
               CASE r.status WHEN 'succeeded' THEN 'succeeded' WHEN 'failed' THEN 'failed' ELSE 'pending' END,
               r.status, r.is_simulated, r.policy_id, r.payment_id, r.id, r.amount_cents, r.currency,
               r.provider_refund_id, r.failure_reason, '{"reconstructed": true}'::jsonb
        FROM refunds r
    """)
    op.execute("""
        INSERT INTO integration_events (id, occurred_at, provider, operation, direction, status, result,
            policy_id, payment_id, refund_id, external_event_id, attempt, error, details)
        SELECT gen_random_uuid(), w.received_at, w.provider, 'webhook.' || w.event_type, 'inbound',
               CASE w.status WHEN 'processed' THEN 'succeeded' WHEN 'ignored' THEN 'ignored'
                             WHEN 'failed' THEN 'failed' ELSE 'pending' END,
               w.status, COALESCE(p.policy_id, r.policy_id), w.payment_id, w.refund_id, w.external_event_id,
               w.attempts, w.error, '{"reconstructed": true}'::jsonb
        FROM webhook_events w
        LEFT JOIN payments p ON p.id = w.payment_id
        LEFT JOIN refunds r ON r.id = w.refund_id
    """)


def downgrade() -> None:
    op.drop_table("integration_events")
