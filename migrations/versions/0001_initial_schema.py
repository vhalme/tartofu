"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-04-17

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "superinvestors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("cik", sa.String(20), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("cik"),
    )
    op.create_index("ix_superinvestors_cik", "superinvestors", ["cik"])

    op.create_table(
        "thirteen_f_filings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "superinvestor_id",
            sa.Integer(),
            sa.ForeignKey("superinvestors.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cik", sa.String(20), nullable=False),
        sa.Column("filing_date", sa.Date(), nullable=False),
        sa.Column("period_of_report", sa.Date(), nullable=False),
        sa.Column("accession_number", sa.String(30), nullable=False),
        sa.Column("raw_url", sa.String(500), nullable=False),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("accession_number"),
    )
    op.create_index(
        "ix_thirteen_f_filings_superinvestor_id",
        "thirteen_f_filings",
        ["superinvestor_id"],
    )
    op.create_index(
        "ix_thirteen_f_filings_period_of_report",
        "thirteen_f_filings",
        ["period_of_report"],
    )
    op.create_index(
        "ix_13f_filings_investor_period",
        "thirteen_f_filings",
        ["superinvestor_id", "period_of_report"],
    )

    op.create_table(
        "thirteen_f_positions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "filing_id",
            sa.Integer(),
            sa.ForeignKey("thirteen_f_filings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cusip", sa.String(12), nullable=False),
        sa.Column("issuer_name", sa.String(300), nullable=False),
        sa.Column("ticker", sa.String(20), nullable=True),
        sa.Column("value_usd", sa.Numeric(20, 2), nullable=False),
        sa.Column("shares", sa.Numeric(20, 4), nullable=False),
        sa.Column("put_call", sa.String(10), nullable=True),
        sa.UniqueConstraint("filing_id", "cusip", "put_call", name="uq_13f_position"),
    )
    op.create_index(
        "ix_thirteen_f_positions_filing_id", "thirteen_f_positions", ["filing_id"]
    )
    op.create_index("ix_thirteen_f_positions_cusip", "thirteen_f_positions", ["cusip"])
    op.create_index(
        "ix_thirteen_f_positions_ticker", "thirteen_f_positions", ["ticker"]
    )

    op.create_table(
        "insider_transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cik_issuer", sa.String(20), nullable=False),
        sa.Column("ticker", sa.String(20), nullable=True),
        sa.Column("cik_insider", sa.String(20), nullable=False),
        sa.Column("insider_name", sa.String(200), nullable=False),
        sa.Column("insider_title", sa.String(200), nullable=True),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("transaction_code", sa.String(5), nullable=False),
        sa.Column("shares", sa.Numeric(20, 4), nullable=False),
        sa.Column("price_per_share", sa.Numeric(20, 4), nullable=True),
        sa.Column("total_value_usd", sa.Numeric(20, 2), nullable=True),
        sa.Column("accession_number", sa.String(30), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "accession_number",
            "cik_insider",
            "transaction_date",
            "transaction_code",
            "shares",
            name="uq_insider_txn",
        ),
    )
    op.create_index(
        "ix_insider_transactions_cik_issuer", "insider_transactions", ["cik_issuer"]
    )
    op.create_index(
        "ix_insider_transactions_ticker", "insider_transactions", ["ticker"]
    )
    op.create_index(
        "ix_insider_transactions_transaction_date",
        "insider_transactions",
        ["transaction_date"],
    )
    op.create_index(
        "ix_insider_issuer_date",
        "insider_transactions",
        ["cik_issuer", "transaction_date"],
    )
    op.create_index(
        "ix_insider_ticker_date",
        "insider_transactions",
        ["ticker", "transaction_date"],
    )

    op.create_table(
        "discovery_candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticker", sa.String(20), nullable=False),
        sa.Column("screen", sa.String(50), nullable=False),
        sa.Column("score", sa.Numeric(8, 6), nullable=False),
        sa.Column("raw_score", sa.Numeric(20, 6), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_discovery_candidates_seen_at", "discovery_candidates", ["seen_at"]
    )
    op.create_index(
        "ix_candidate_ticker_seen", "discovery_candidates", ["ticker", "seen_at"]
    )
    op.create_index(
        "ix_candidate_screen_seen", "discovery_candidates", ["screen", "seen_at"]
    )

    op.create_table(
        "watchlist",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticker", sa.String(20), nullable=False),
        sa.Column("exchange", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("sector", sa.String(100), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "added_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("notes", sa.Text(), nullable=True),
    )
    op.create_index("ix_watchlist_ticker", "watchlist", ["ticker"])


def downgrade() -> None:
    op.drop_index("ix_watchlist_ticker", table_name="watchlist")
    op.drop_table("watchlist")

    op.drop_index("ix_candidate_screen_seen", table_name="discovery_candidates")
    op.drop_index("ix_candidate_ticker_seen", table_name="discovery_candidates")
    op.drop_index("ix_discovery_candidates_seen_at", table_name="discovery_candidates")
    op.drop_table("discovery_candidates")

    op.drop_index("ix_insider_ticker_date", table_name="insider_transactions")
    op.drop_index("ix_insider_issuer_date", table_name="insider_transactions")
    op.drop_index(
        "ix_insider_transactions_transaction_date", table_name="insider_transactions"
    )
    op.drop_index("ix_insider_transactions_ticker", table_name="insider_transactions")
    op.drop_index(
        "ix_insider_transactions_cik_issuer", table_name="insider_transactions"
    )
    op.drop_table("insider_transactions")

    op.drop_index("ix_thirteen_f_positions_ticker", table_name="thirteen_f_positions")
    op.drop_index("ix_thirteen_f_positions_cusip", table_name="thirteen_f_positions")
    op.drop_index(
        "ix_thirteen_f_positions_filing_id", table_name="thirteen_f_positions"
    )
    op.drop_table("thirteen_f_positions")

    op.drop_index("ix_13f_filings_investor_period", table_name="thirteen_f_filings")
    op.drop_index(
        "ix_thirteen_f_filings_period_of_report", table_name="thirteen_f_filings"
    )
    op.drop_index(
        "ix_thirteen_f_filings_superinvestor_id", table_name="thirteen_f_filings"
    )
    op.drop_table("thirteen_f_filings")

    op.drop_index("ix_superinvestors_cik", table_name="superinvestors")
    op.drop_table("superinvestors")
