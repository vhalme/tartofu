"""Cross-signal confirmation screen.

Surfaces tickers that appear in 2+ independent source screens within the
window. The idea: a 13F filer newly adding AND an insider buying AND an 8-K
management change at the same issuer is much stronger than any one alone —
independent agents using different information agreeing on the same name.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import DiscoveryCandidate

logger = logging.getLogger(__name__)

SCREEN_NAME = "cross_signal"
WINDOW_DAYS = 90
DEDUP_WINDOW_DAYS = 3

CROSS_SQL = text(
    """
    SELECT ticker,
           array_agg(DISTINCT screen ORDER BY screen)  AS screens,
           COUNT(DISTINCT screen)                       AS n_screens,
           AVG(score)                                   AS avg_score,
           MAX(score)                                   AS max_score,
           jsonb_agg(
               jsonb_build_object(
                   'screen', screen,
                   'score', score::text,
                   'seen_at', seen_at::text,
                   'evidence', evidence
               )
               ORDER BY seen_at DESC
           )                                            AS sources
    FROM discovery_candidates
    WHERE ticker IS NOT NULL
      AND screen != :self_screen
      AND seen_at > :cutoff
    GROUP BY ticker
    HAVING COUNT(DISTINCT screen) >= 2
    ORDER BY n_screens DESC, max_score DESC;
    """
)


def run(session: Session, window_days: int = WINDOW_DAYS) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=window_days)
    rows = session.execute(
        CROSS_SQL, {"self_screen": SCREEN_NAME, "cutoff": cutoff}
    ).mappings().all()

    if not rows:
        logger.info("Cross-signal: no tickers in ≥2 screens within %d days", window_days)
        return 0

    dedup_cutoff = datetime.now(UTC) - timedelta(days=DEDUP_WINDOW_DAYS)
    written = 0
    for row in rows:
        ticker = row["ticker"]
        recent = (
            session.query(DiscoveryCandidate.id)
            .filter(
                DiscoveryCandidate.screen == SCREEN_NAME,
                DiscoveryCandidate.ticker == ticker,
                DiscoveryCandidate.seen_at > dedup_cutoff,
            )
            .first()
        )
        if recent:
            continue

        n_screens = int(row["n_screens"])
        max_score = float(row["max_score"]) if row["max_score"] is not None else 0.0

        # Confirmation is the signal — a 0.2 candidate from 3 screens is more
        # interesting than a 0.9 candidate from 1 screen. Weight the count
        # heavily, treat source score as a tiebreaker.
        confirm_score = min(0.5 + 0.2 * (n_screens - 1), 1.0)
        blended = Decimal(min(1.0, confirm_score + 0.15 * max_score)).quantize(
            Decimal("0.000001")
        )

        # Grab the most recent issuer_name from any source evidence for labelling.
        issuer_name = None
        for src in row["sources"]:
            ev = src.get("evidence") or {}
            if ev.get("issuer_name"):
                issuer_name = ev["issuer_name"]
                break

        evidence = {
            "ticker": ticker,
            "issuer_name": issuer_name or ticker,
            "window_days": window_days,
            "n_screens": n_screens,
            "screens": row["screens"],
            "max_source_score": str(row["max_score"]),
            "avg_source_score": str(row["avg_score"]),
            "sources": row["sources"],
        }

        session.add(
            DiscoveryCandidate(
                ticker=ticker,
                screen=SCREEN_NAME,
                score=blended,
                raw_score=Decimal(n_screens),
                evidence=evidence,
            )
        )
        written += 1

    session.commit()
    logger.info("Cross-signal: %d candidates written (%d tickers matched)", written, len(rows))
    return written
