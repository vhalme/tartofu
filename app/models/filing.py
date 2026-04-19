from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class ThirteenFFiling(Base, TimestampMixin):
    __tablename__ = "thirteen_f_filings"

    id: Mapped[int] = mapped_column(primary_key=True)
    superinvestor_id: Mapped[int] = mapped_column(
        ForeignKey("superinvestors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cik: Mapped[str] = mapped_column(String(20), nullable=False)
    filing_date: Mapped[date] = mapped_column(Date, nullable=False)
    period_of_report: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    accession_number: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    raw_url: Mapped[str] = mapped_column(String(500), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    superinvestor: Mapped["Superinvestor"] = relationship(back_populates="filings")  # noqa: F821
    positions: Mapped[list["ThirteenFPosition"]] = relationship(
        back_populates="filing", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_13f_filings_investor_period", "superinvestor_id", "period_of_report"),
    )


class ThirteenFPosition(Base):
    __tablename__ = "thirteen_f_positions"

    id: Mapped[int] = mapped_column(primary_key=True)
    filing_id: Mapped[int] = mapped_column(
        ForeignKey("thirteen_f_filings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cusip: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    issuer_name: Mapped[str] = mapped_column(String(300), nullable=False)
    ticker: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    value_usd: Mapped[Decimal] = mapped_column(Numeric(20, 2), nullable=False)
    shares: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    put_call: Mapped[str | None] = mapped_column(String(10), nullable=True)

    filing: Mapped[ThirteenFFiling] = relationship(back_populates="positions")

    __table_args__ = (
        UniqueConstraint("filing_id", "cusip", "put_call", name="uq_13f_position"),
    )
