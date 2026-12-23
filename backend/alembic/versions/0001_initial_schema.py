"""initial schema

Revision ID: 0001
Revises: 
Create Date: 2026-12-23 12:20:00.755026

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('customers',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('legal_name', sa.String(length=200), nullable=False),
    sa.Column('industry', sa.String(length=100), nullable=False),
    sa.Column('contact_name', sa.String(length=200), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('phone', sa.String(length=40), nullable=False),
    sa.Column('address_line1', sa.String(length=200), nullable=False),
    sa.Column('city', sa.String(length=100), nullable=False),
    sa.Column('state', sa.String(length=2), nullable=False),
    sa.Column('postal_code', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('char_length(state) = 2', name='ck_customers_state'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_customers_email'), 'customers', ['email'], unique=False)
    op.create_table('insurance_products',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('coverage_options', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_table('users',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('full_name', sa.String(length=200), nullable=False),
    sa.Column('password_hash', sa.String(length=100), nullable=False),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('customer_id', sa.Uuid(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(role = 'broker' AND customer_id IS NULL) OR (role = 'policyholder' AND customer_id IS NOT NULL)", name='ck_users_role_customer'),
    sa.CheckConstraint("role IN ('broker', 'policyholder')", name='ck_users_role'),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email')
    )
    op.create_index(op.f('ix_users_customer_id'), 'users', ['customer_id'], unique=False)
    op.create_table('policies',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('policy_number', sa.String(length=30), nullable=False),
    sa.Column('customer_id', sa.Uuid(), nullable=False),
    sa.Column('product_id', sa.Uuid(), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('end_date', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('cancellation_effective_date', sa.Date(), nullable=True),
    sa.Column('cancellation_reason', sa.Text(), nullable=True),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('lock_version', sa.Integer(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'cancelled') = (cancellation_effective_date IS NOT NULL)", name='ck_policies_cancellation_consistency'),
    sa.CheckConstraint("status IN ('active', 'cancelled')", name='ck_policies_status'),
    sa.CheckConstraint('cancellation_effective_date IS NULL OR (cancellation_effective_date >= start_date AND cancellation_effective_date < end_date)', name='ck_policies_cancellation_in_term'),
    sa.CheckConstraint('end_date - start_date <= 366', name='ck_policies_max_term'),
    sa.CheckConstraint('end_date > start_date', name='ck_policies_term'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
    sa.ForeignKeyConstraint(['product_id'], ['insurance_products.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('policy_number')
    )
    op.create_index('ix_policies_customer_status', 'policies', ['customer_id', 'status'], unique=False)
    op.create_table('audit_logs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('actor_user_id', sa.Uuid(), nullable=True),
    sa.Column('actor_label', sa.String(length=254), nullable=False),
    sa.Column('action', sa.String(length=60), nullable=False),
    sa.Column('entity_type', sa.String(length=40), nullable=False),
    sa.Column('entity_id', sa.String(length=64), nullable=False),
    sa.Column('policy_id', sa.Uuid(), nullable=True),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('request_id', sa.String(length=32), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['policy_id'], ['policies.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_audit_logs_created', 'audit_logs', ['created_at'], unique=False)
    op.create_index('ix_audit_logs_entity', 'audit_logs', ['entity_type', 'entity_id'], unique=False)
    op.create_index(op.f('ix_audit_logs_policy_id'), 'audit_logs', ['policy_id'], unique=False)
    op.create_table('coverages',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('policy_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('code', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('limit_cents', sa.BigInteger(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('base', 'additional')", name='ck_coverages_kind'),
    sa.CheckConstraint('limit_cents > 0', name='ck_coverages_limit'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['policy_id'], ['policies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('policy_id', 'code', name='uq_coverages_policy_code')
    )
    op.create_index(op.f('ix_coverages_policy_id'), 'coverages', ['policy_id'], unique=False)
    op.create_index('uq_coverages_one_base', 'coverages', ['policy_id'], unique=True, postgresql_where=sa.text("kind = 'base'"))
    op.create_table('payments',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('policy_id', sa.Uuid(), nullable=False),
    sa.Column('customer_id', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('amount_cents', sa.BigInteger(), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('provider_order_id', sa.String(length=255), nullable=True),
    sa.Column('provider_payment_id', sa.String(length=255), nullable=True),
    sa.Column('checkout_url', sa.Text(), nullable=True),
    sa.Column('failure_reason', sa.Text(), nullable=True),
    sa.Column('idempotency_key', sa.String(length=100), nullable=False),
    sa.Column('is_simulated', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('succeeded_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'succeeded') = (succeeded_at IS NOT NULL)", name='ck_payments_succeeded_at'),
    sa.CheckConstraint("currency = 'USD'", name='ck_payments_currency'),
    sa.CheckConstraint("provider IN ('stripe', 'paypal', 'simulated')", name='ck_payments_provider'),
    sa.CheckConstraint("status IN ('pending', 'succeeded', 'failed', 'canceled')", name='ck_payments_status'),
    sa.CheckConstraint('amount_cents > 0', name='ck_payments_amount'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
    sa.ForeignKeyConstraint(['policy_id'], ['policies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('idempotency_key'),
    sa.UniqueConstraint('provider', 'provider_order_id', name='uq_payments_provider_order'),
    sa.UniqueConstraint('provider', 'provider_payment_id', name='uq_payments_provider_payment')
    )
    op.create_index('ix_payments_customer', 'payments', ['customer_id'], unique=False)
    op.create_index(op.f('ix_payments_policy_id'), 'payments', ['policy_id'], unique=False)
    op.create_index('uq_payments_one_pending_per_policy', 'payments', ['policy_id'], unique=True, postgresql_where=sa.text("status = 'pending'"))
    op.create_table('policy_events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('policy_id', sa.Uuid(), nullable=False),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('effective_date', sa.Date(), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('actor_user_id', sa.Uuid(), nullable=True),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('customer_summary', sa.Text(), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('idempotency_key', sa.String(length=100), nullable=True),
    sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['policy_id'], ['policies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('idempotency_key')
    )
    op.create_index('ix_policy_events_policy_time', 'policy_events', ['policy_id', 'occurred_at'], unique=False)
    op.create_table('coverage_revisions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('coverage_id', sa.Uuid(), nullable=False),
    sa.Column('revision_number', sa.Integer(), nullable=False),
    sa.Column('supersedes_revision_id', sa.Uuid(), nullable=True),
    sa.Column('change_type', sa.String(length=20), nullable=False),
    sa.Column('effective_date', sa.Date(), nullable=False),
    sa.Column('end_date', sa.Date(), nullable=False),
    sa.Column('annual_premium_cents', sa.BigInteger(), nullable=False),
    sa.Column('covered_days', sa.Integer(), nullable=False),
    sa.Column('premium_cents', sa.BigInteger(), nullable=False),
    sa.Column('calculation', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("change_type IN ('initial', 'correction', 'cancellation')", name='ck_coverage_revisions_change'),
    sa.CheckConstraint('(revision_number = 1) = (supersedes_revision_id IS NULL)', name='ck_coverage_revisions_chain'),
    sa.CheckConstraint('annual_premium_cents > 0', name='ck_coverage_revisions_annual'),
    sa.CheckConstraint('covered_days = end_date - effective_date', name='ck_coverage_revisions_days'),
    sa.CheckConstraint('end_date >= effective_date', name='ck_coverage_revisions_period'),
    sa.CheckConstraint('premium_cents >= 0', name='ck_coverage_revisions_premium'),
    sa.ForeignKeyConstraint(['coverage_id'], ['coverages.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['supersedes_revision_id'], ['coverage_revisions.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('coverage_id', 'revision_number', name='uq_coverage_revisions_number'),
    sa.UniqueConstraint('supersedes_revision_id')
    )
    op.create_index(op.f('ix_coverage_revisions_coverage_id'), 'coverage_revisions', ['coverage_id'], unique=False)
    op.create_table('refunds',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('payment_id', sa.Uuid(), nullable=False),
    sa.Column('policy_id', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('amount_cents', sa.BigInteger(), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('provider_refund_id', sa.String(length=255), nullable=True),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('failure_reason', sa.Text(), nullable=True),
    sa.Column('idempotency_key', sa.String(length=100), nullable=False),
    sa.Column('is_simulated', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('succeeded_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'succeeded') = (succeeded_at IS NOT NULL)", name='ck_refunds_succeeded_at'),
    sa.CheckConstraint("currency = 'USD'", name='ck_refunds_currency'),
    sa.CheckConstraint("status IN ('pending', 'succeeded', 'failed')", name='ck_refunds_status'),
    sa.CheckConstraint('amount_cents > 0', name='ck_refunds_amount'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['payment_id'], ['payments.id'], ),
    sa.ForeignKeyConstraint(['policy_id'], ['policies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('idempotency_key'),
    sa.UniqueConstraint('provider', 'provider_refund_id', name='uq_refunds_provider_refund')
    )
    op.create_index(op.f('ix_refunds_payment_id'), 'refunds', ['payment_id'], unique=False)
    op.create_index(op.f('ix_refunds_policy_id'), 'refunds', ['policy_id'], unique=False)
    op.create_table('ledger_entries',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('policy_id', sa.Uuid(), nullable=False),
    sa.Column('customer_id', sa.Uuid(), nullable=False),
    sa.Column('entry_type', sa.String(length=30), nullable=False),
    sa.Column('amount_cents', sa.BigInteger(), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('effective_date', sa.Date(), nullable=False),
    sa.Column('recorded_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('customer_explanation', sa.Text(), nullable=False),
    sa.Column('calculation', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('coverage_id', sa.Uuid(), nullable=True),
    sa.Column('coverage_revision_id', sa.Uuid(), nullable=True),
    sa.Column('related_entry_id', sa.Uuid(), nullable=True),
    sa.Column('payment_id', sa.Uuid(), nullable=True),
    sa.Column('refund_id', sa.Uuid(), nullable=True),
    sa.Column('policy_event_id', sa.Uuid(), nullable=True),
    sa.Column('created_by', sa.Uuid(), nullable=True),
    sa.CheckConstraint("(entry_type = 'payment') = (payment_id IS NOT NULL)", name='ck_ledger_payment_ref'),
    sa.CheckConstraint("(entry_type = 'refund') = (refund_id IS NOT NULL)", name='ck_ledger_refund_ref'),
    sa.CheckConstraint("(entry_type IN ('charge','debit_adjustment','credit_adjustment','cancellation_credit')) = (coverage_revision_id IS NOT NULL)", name='ck_ledger_revision_ref'),
    sa.CheckConstraint("(entry_type IN ('charge','debit_adjustment','refund') AND amount_cents > 0) OR (entry_type IN ('credit_adjustment','cancellation_credit','payment') AND amount_cents < 0)", name='ck_ledger_sign'),
    sa.CheckConstraint("currency = 'USD'", name='ck_ledger_currency'),
    sa.CheckConstraint("entry_type IN ('charge','debit_adjustment','credit_adjustment','cancellation_credit','payment','refund')", name='ck_ledger_entry_type'),
    sa.CheckConstraint("entry_type NOT IN ('debit_adjustment','credit_adjustment','cancellation_credit') OR related_entry_id IS NOT NULL", name='ck_ledger_adjustment_references_original'),
    sa.ForeignKeyConstraint(['coverage_id'], ['coverages.id'], ),
    sa.ForeignKeyConstraint(['coverage_revision_id'], ['coverage_revisions.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
    sa.ForeignKeyConstraint(['payment_id'], ['payments.id'], ),
    sa.ForeignKeyConstraint(['policy_event_id'], ['policy_events.id'], ),
    sa.ForeignKeyConstraint(['policy_id'], ['policies.id'], ),
    sa.ForeignKeyConstraint(['refund_id'], ['refunds.id'], ),
    sa.ForeignKeyConstraint(['related_entry_id'], ['ledger_entries.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ledger_customer', 'ledger_entries', ['customer_id'], unique=False)
    op.create_index('ix_ledger_policy_recorded', 'ledger_entries', ['policy_id', 'recorded_at'], unique=False)
    op.create_index('uq_ledger_payment', 'ledger_entries', ['payment_id'], unique=True, postgresql_where=sa.text('payment_id IS NOT NULL'))
    op.create_index('uq_ledger_refund', 'ledger_entries', ['refund_id'], unique=True, postgresql_where=sa.text('refund_id IS NOT NULL'))
    op.create_index('uq_ledger_revision', 'ledger_entries', ['coverage_revision_id'], unique=True, postgresql_where=sa.text('coverage_revision_id IS NOT NULL'))
    op.create_table('webhook_events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=20), nullable=False),
    sa.Column('external_event_id', sa.String(length=255), nullable=False),
    sa.Column('event_type', sa.String(length=100), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('payment_id', sa.Uuid(), nullable=True),
    sa.Column('refund_id', sa.Uuid(), nullable=True),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('received', 'processed', 'ignored', 'failed')", name='ck_webhook_status'),
    sa.ForeignKeyConstraint(['payment_id'], ['payments.id'], ),
    sa.ForeignKeyConstraint(['refund_id'], ['refunds.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('provider', 'external_event_id', name='uq_webhook_events_external')
    )

    # ---- hand-written: append-only financial history -----------------------------------
    op.execute("CREATE SEQUENCE policy_number_seq START 1001")
    op.execute(
        """
        CREATE FUNCTION forbid_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in ("ledger_entries", "coverage_revisions"):
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
        )


def downgrade() -> None:
    """Downgrade schema."""
    for table in ("ledger_entries", "coverage_revisions"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS forbid_mutation()")
    op.execute("DROP SEQUENCE IF EXISTS policy_number_seq")
    op.drop_table('webhook_events')
    op.drop_index('uq_ledger_revision', table_name='ledger_entries', postgresql_where=sa.text('coverage_revision_id IS NOT NULL'))
    op.drop_index('uq_ledger_refund', table_name='ledger_entries', postgresql_where=sa.text('refund_id IS NOT NULL'))
    op.drop_index('uq_ledger_payment', table_name='ledger_entries', postgresql_where=sa.text('payment_id IS NOT NULL'))
    op.drop_index('ix_ledger_policy_recorded', table_name='ledger_entries')
    op.drop_index('ix_ledger_customer', table_name='ledger_entries')
    op.drop_table('ledger_entries')
    op.drop_index(op.f('ix_refunds_policy_id'), table_name='refunds')
    op.drop_index(op.f('ix_refunds_payment_id'), table_name='refunds')
    op.drop_table('refunds')
    op.drop_index(op.f('ix_coverage_revisions_coverage_id'), table_name='coverage_revisions')
    op.drop_table('coverage_revisions')
    op.drop_index('ix_policy_events_policy_time', table_name='policy_events')
    op.drop_table('policy_events')
    op.drop_index('uq_payments_one_pending_per_policy', table_name='payments', postgresql_where=sa.text("status = 'pending'"))
    op.drop_index(op.f('ix_payments_policy_id'), table_name='payments')
    op.drop_index('ix_payments_customer', table_name='payments')
    op.drop_table('payments')
    op.drop_index('uq_coverages_one_base', table_name='coverages', postgresql_where=sa.text("kind = 'base'"))
    op.drop_index(op.f('ix_coverages_policy_id'), table_name='coverages')
    op.drop_table('coverages')
    op.drop_index(op.f('ix_audit_logs_policy_id'), table_name='audit_logs')
    op.drop_index('ix_audit_logs_entity', table_name='audit_logs')
    op.drop_index('ix_audit_logs_created', table_name='audit_logs')
    op.drop_table('audit_logs')
    op.drop_index('ix_policies_customer_status', table_name='policies')
    op.drop_table('policies')
    op.drop_index(op.f('ix_users_customer_id'), table_name='users')
    op.drop_table('users')
    op.drop_table('insurance_products')
    op.drop_index(op.f('ix_customers_email'), table_name='customers')
    op.drop_table('customers')
