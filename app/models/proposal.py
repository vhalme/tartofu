from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class TradeProposal(Base, TimestampMixin):
    __tablename__ = "trade_proposals"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(8), nullable=False)
    conviction: Mapped[int] = mapped_column(nullable=False)
    expected_move_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    time_horizon_days: Mapped[int] = mapped_column(nullable=False)
    thesis: Mapped[str] = mapped_column(String, nullable=False)

    # Raw LLM output for replay / audit.
    llm_proposal: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # [{gate: "edge", passed: bool, reason: str}, ...]
    gate_results: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # Snapshot of the context handed to the LLM (candidate + price stats).
    context: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    all_gates_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Human approval status, filled by UI later.
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
