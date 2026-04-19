"""create trade_proposals table

Revision ID: 0006
Revises: 0005
Create Date: 2026-04-18

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trade_proposals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticker", sa.String(20), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("conviction", sa.Integer, nullable=False),
        sa.Column("expected_move_pct", sa.Numeric(8, 4), nullable=False),
        sa.Column("time_horizon_days", sa.Integer, nullable=False),
        sa.Column("thesis", sa.String, nullable=False),
        sa.Column("llm_proposal", postgresql.JSONB, nullable=False),
        sa.Column(
            "gate_results", postgresql.JSONB, nullable=False, server_default="[]"
        ),
        sa.Column("context", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column(
            "all_gates_passed",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )
    op.create_index("ix_trade_proposals_ticker", "trade_proposals", ["ticker"])


def downgrade() -> None:
    op.drop_table("trade_proposals")
