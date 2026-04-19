"""Gate 3 — at least one non-LLM signal must agree with the LLM's direction.

For MVP, confirmation is "the ticker appears in a discovery screen aligned with
the proposed direction":

- Buy: 13F cluster add, insider cluster buy, insider big bet, or cross_signal.
- Sell: not implemented yet (no sell-side screens live).

Price structure checks (above-MA, breakdown) can be added later; for now the
screen presence is sufficient.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.decision import GateResult, TradeProposal

BUY_SCREENS = {
    "13f_cluster_add",
    "insider_cluster_buy",
    "insider_big_bet",
    "cross_signal",
}
# sec_event_signal is direction-agnostic — an 8-K can be good or bad news.
NEUTRAL_SCREENS = {"sec_event_signal"}


def confirmation_gate(session: Session, proposal: TradeProposal) -> GateResult:
    if proposal.action == "sell":
        return GateResult(
            gate="confirmation",
            passed=False,
            reason="no sell-side screens implemented yet",
        )

    if proposal.action != "buy":
        # Hold never reaches here (killed by conviction gate).
        return GateResult(
            gate="confirmation",
            passed=False,
            reason=f"unsupported action '{proposal.action}'",
        )

    screens = session.execute(
        text(
            """
            SELECT DISTINCT screen
            FROM discovery_candidates
            WHERE ticker = :t
              AND seen_at > NOW() - INTERVAL '90 days'
            """
        ),
        {"t": proposal.ticker},
    ).scalars().all()

    hits = sorted(set(screens) & BUY_SCREENS)
    passed = bool(hits)
    return GateResult(
        gate="confirmation",
        passed=passed,
        reason=(
            f"buy-aligned screens present: {hits}"
            if passed
            else "no buy-aligned screens (narrative-only)"
        ),
    )
