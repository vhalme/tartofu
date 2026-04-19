"""discovery_candidates: ticker nullable, add cusip

Revision ID: 0002
Revises: 0001
Create Date: 2026-04-17

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "discovery_candidates",
        "ticker",
        existing_type=sa.String(20),
        nullable=True,
    )
    op.add_column(
        "discovery_candidates",
        sa.Column("cusip", sa.String(12), nullable=True),
    )
    op.create_index(
        "ix_discovery_candidates_cusip", "discovery_candidates", ["cusip"]
    )


def downgrade() -> None:
    op.drop_index("ix_discovery_candidates_cusip", table_name="discovery_candidates")
    op.drop_column("discovery_candidates", "cusip")
    op.alter_column(
        "discovery_candidates",
        "ticker",
        existing_type=sa.String(20),
        nullable=False,
    )
