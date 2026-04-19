"""Gate 4 — portfolio-level limits.

Reads live state from IBKR (paper) plus recent approved proposals. If TWS is
unreachable, the gate softly passes with a clear reason — the decision loop
should stay usable when the broker isn't running, but proposals through this
path must never auto-execute.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.broker.ibkr import get_account_snapshot
from app.config import settings
from app.schemas.decision import GateResult, TradeProposal

logger = logging.getLogger(__name__)


def _recent_trades_count(session: Session, days: int = 7) -> int:
    row = session.execute(
        text(
            """
            SELECT COUNT(*)
            FROM trade_proposals
            WHERE approved_at IS NOT NULL
              AND approved_at > :cutoff
            """
        ),
        {"cutoff": datetime.now(UTC) - timedelta(days=days)},
    ).scalar()
    return int(row or 0)


def portfolio_gate(session: Session, proposal: TradeProposal) -> GateResult:
    snapshot = get_account_snapshot()
    if snapshot is None:
        return GateResult(
            gate="portfolio",
            passed=True,
            reason="IBKR unreachable — gate soft-passed (no auto-execute)",
        )

    recent_trades = _recent_trades_count(session)
    if recent_trades >= settings.max_new_trades_per_week:
        return GateResult(
            gate="portfolio",
            passed=False,
            reason=(
                f"{recent_trades} approved trades in last 7d "
                f">= max {settings.max_new_trades_per_week}"
            ),
        )

    if snapshot.net_liquidation <= 0:
        return GateResult(
            gate="portfolio",
            passed=False,
            reason="net liquidation non-positive — account not funded",
        )

    existing_value = snapshot.position_value(proposal.ticker)
    existing_pct = (
        100.0 * existing_value / snapshot.net_liquidation
        if snapshot.net_liquidation
        else 0.0
    )
    if proposal.action == "buy" and existing_pct >= settings.max_position_pct:
        return GateResult(
            gate="portfolio",
            passed=False,
            reason=(
                f"existing {proposal.ticker} position "
                f"{existing_pct:.2f}% >= max {settings.max_position_pct:.1f}%"
            ),
        )

    return GateResult(
        gate="portfolio",
        passed=True,
        reason=(
            f"ok (net_liq=${snapshot.net_liquidation:,.0f}, "
            f"{proposal.ticker}={existing_pct:.2f}%, "
            f"recent_trades={recent_trades})"
        ),
    )
