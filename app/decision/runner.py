"""End-to-end: context → LLM → gates → persist proposal."""
from __future__ import annotations

import logging
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.decision.context import build_context
from app.decision.gates import (
    confirmation_gate,
    conviction_gate,
    edge_gate,
    portfolio_gate,
)
from app.decision.llm import propose
from app.decision.prefilter import rank as prefilter_rank
from app.models import TradeProposal as TradeProposalRow

logger = logging.getLogger(__name__)

PREFILTER_THRESHOLD = 15


def top_candidate_tickers(session: Session, limit: int = 10) -> list[str]:
    """Rank by confirmation strength, not raw score.

    A single-screen 8-K event can raw-score 0.9, but a ticker that appears in
    3 independent screens is more interesting even if each individual score
    is lower. Ordering: cross-signal first, then distinct-screen count, then
    raw top score as tiebreaker.

    When the candidate pool exceeds `PREFILTER_THRESHOLD`, fetch a wider pool
    (3× limit) and let Haiku pick the top `limit` before the caller spends
    Sonnet tokens on them.
    """
    fetch_n = limit if limit >= PREFILTER_THRESHOLD else limit * 3
    rows = session.execute(
        text(
            """
            SELECT ticker,
                   COUNT(DISTINCT screen) AS n_screens,
                   MAX(score)             AS top_score,
                   bool_or(screen = 'cross_signal') AS has_cross
            FROM discovery_candidates
            WHERE ticker IS NOT NULL
              AND seen_at > NOW() - INTERVAL '30 days'
            GROUP BY ticker
            ORDER BY has_cross DESC, n_screens DESC, top_score DESC
            LIMIT :lim
            """
        ),
        {"lim": fetch_n},
    ).all()
    pool = [r.ticker for r in rows]

    if len(pool) <= limit:
        return pool

    ranked = prefilter_rank(session, pool, top_k=limit)
    if ranked:
        logger.info(
            "Haiku pre-filter: %d -> %d candidates", len(pool), len(ranked)
        )
        for t, reason in ranked:
            logger.info("  pick  %-6s  %s", t, reason)
    return [t for t, _ in ranked]


def decide_one(session: Session, ticker: str) -> TradeProposalRow:
    """Run one candidate through the LLM + gates and write a proposal row."""
    ctx = build_context(session, ticker)
    proposal = propose(ctx)

    # Gates fire in order; log each result regardless so the audit trail is complete.
    results = [
        conviction_gate(proposal),
        edge_gate(proposal),
        confirmation_gate(session, proposal),
        portfolio_gate(session, proposal),
    ]
    all_passed = all(r.passed for r in results)

    row = TradeProposalRow(
        ticker=proposal.ticker,
        action=proposal.action,
        conviction=proposal.conviction,
        expected_move_pct=Decimal(str(round(proposal.expected_move_pct, 4))),
        time_horizon_days=proposal.time_horizon_days,
        thesis=proposal.thesis,
        llm_proposal=proposal.model_dump(),
        gate_results=[r.model_dump() for r in results],
        context=ctx,
        all_gates_passed=all_passed,
    )
    session.add(row)
    session.commit()

    status = "PASS" if all_passed else "FAIL"
    failed = [r.gate for r in results if not r.passed]
    logger.info(
        "  %s  %s  action=%s  conviction=%d  move=%+.2f%%  %s",
        proposal.ticker,
        status,
        proposal.action,
        proposal.conviction,
        proposal.expected_move_pct,
        f"(blocked: {','.join(failed)})" if failed else "",
    )
    return row
