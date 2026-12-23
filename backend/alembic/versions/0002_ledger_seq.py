"""Deterministic ledger ordering: monotonic seq column.

Entries posted in the same database transaction (for example cancellation credits
and the refunds they trigger) can share recorded_at; ordering by UUID then gave an
unstable statement order. seq is an identity column, so it reflects insertion order.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Adding an identity column backfills existing rows without firing the
    # append-only UPDATE trigger (it is a table rewrite, not row updates).
    op.add_column(
        "ledger_entries",
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
    )
    op.create_unique_constraint("uq_ledger_entries_seq", "ledger_entries", ["seq"])


def downgrade() -> None:
    op.drop_constraint("uq_ledger_entries_seq", "ledger_entries", type_="unique")
    op.drop_column("ledger_entries", "seq")
