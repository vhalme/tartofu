"""create earnings_surprises table

Revision ID: 0008
Revises: 0007
Create Date: 2026-04-17

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "earnings_surprises",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticker", sa.String(20), nullable=False),
        sa.Column("period", sa.Date, nullable=False),
        sa.Column("eps_actual", sa.Numeric(12, 4), nullable=True),
        sa.Column("eps_estimate", sa.Numeric(12, 4), nullable=True),
        sa.Column("surprise", sa.Numeric(12, 4), nullable=True),
        sa.Column("surprise_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "ticker", "period", name="uq_earnings_ticker_period"
        ),
    )
    op.create_index("ix_earnings_surprises_ticker", "earnings_surprises", ["ticker"])
    op.create_index("ix_earnings_surprises_period", "earnings_surprises", ["period"])


def downgrade() -> None:
    op.drop_table("earnings_surprises")
