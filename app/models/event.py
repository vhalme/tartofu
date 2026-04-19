from datetime import date

from sqlalchemy import Date, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class SecEvent(Base, TimestampMixin):
    __tablename__ = "sec_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    cik: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    ticker: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    issuer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    form_type: Mapped[str] = mapped_column(String(20), nullable=False)
    filing_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    accession_number: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    items: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    raw_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    __table_args__ = (
        Index("ix_sec_events_filing_date_form", "filing_date", "form_type"),
    )
