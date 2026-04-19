"""create sec_events table

Revision ID: 0004
Revises: 0003
Create Date: 2026-04-17

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sec_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("cik", sa.String(20), nullable=False),
        sa.Column("ticker", sa.String(20), nullable=True),
        sa.Column("issuer_name", sa.String(200), nullable=True),
        sa.Column("form_type", sa.String(20), nullable=False),
        sa.Column("filing_date", sa.Date, nullable=False),
        sa.Column("accession_number", sa.String(30), nullable=False, unique=True),
        sa.Column("items", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("raw_url", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )
    op.create_index("ix_sec_events_cik", "sec_events", ["cik"])
    op.create_index("ix_sec_events_ticker", "sec_events", ["ticker"])
    op.create_index("ix_sec_events_filing_date", "sec_events", ["filing_date"])
    op.create_index(
        "ix_sec_events_filing_date_form", "sec_events", ["filing_date", "form_type"]
    )


def downgrade() -> None:
    op.drop_table("sec_events")
