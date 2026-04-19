from datetime import date as date_type
from decimal import Decimal

from sqlalchemy import Date, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class EarningsSurprise(Base, TimestampMixin):
    __tablename__ = "earnings_surprises"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    period: Mapped[date_type] = mapped_column(Date, nullable=False, index=True)
    eps_actual: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    surprise: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    surprise_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("ticker", "period", name="uq_earnings_ticker_period"),
    )
