from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class InsiderTransaction(Base, TimestampMixin):
    __tablename__ = "insider_transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    cik_issuer: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    issuer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ticker: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    cik_insider: Mapped[str] = mapped_column(String(20), nullable=False)
    insider_name: Mapped[str] = mapped_column(String(200), nullable=False)
    insider_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    transaction_code: Mapped[str] = mapped_column(String(5), nullable=False)
    shares: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    price_per_share: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), nullable=True)
    total_value_usd: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), nullable=True)
    accession_number: Mapped[str] = mapped_column(String(30), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "accession_number",
            "cik_insider",
            "transaction_date",
            "transaction_code",
            "shares",
            name="uq_insider_txn",
        ),
        Index("ix_insider_issuer_date", "cik_issuer", "transaction_date"),
        Index("ix_insider_ticker_date", "ticker", "transaction_date"),
    )
