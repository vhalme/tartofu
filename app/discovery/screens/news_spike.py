"""News-spike screen.

Surfaces tickers with a sudden burst of news coverage vs their own recent
baseline. An unusual cluster of headlines often precedes — or reveals — a
material event before the 8-K hits, or confirms one that did.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import DiscoveryCandidate

logger = logging.getLogger(__name__)

SCREEN_NAME = "news_spike"
RECENT_DAYS = 3
BASELINE_DAYS = 14
MIN_RECENT = 3
MIN_RATIO = 3.0
DEDUP_WINDOW_DAYS = 2

SPIKE_SQL = text(
    """
    WITH counts AS (
        SELECT ticker,
               COUNT(*) FILTER (
                   WHERE published_at > NOW() - (:recent_days || ' days')::interval
               ) AS recent,
               COUNT(*) FILTER (
                   WHERE published_at <= NOW() - (:recent_days || ' days')::interval
                     AND published_at > NOW() - (:baseline_days || ' days')::interval
               ) AS baseline
        FROM news_items
        WHERE published_at > NOW() - (:baseline_days || ' days')::interval
        GROUP BY ticker
    )
    SELECT ticker, recent, baseline
    FROM counts
    WHERE recent >= :min_recent
      AND recent::float
          / GREATEST(baseline::float * :recent_fraction, 1.0)
          >= :min_ratio
    ORDER BY recent DESC;
    """
)

HEADLINE_SQL = text(
    """
    SELECT published_at, headline, source, url
    FROM news_items
    WHERE ticker = :t
      AND published_at > NOW() - (:recent_days || ' days')::interval
    ORDER BY published_at DESC
    LIMIT 10
    """
)


def run(session: Session) -> int:
    recent_fraction = RECENT_DAYS / (BASELINE_DAYS - RECENT_DAYS)
    rows = session.execute(
        SPIKE_SQL,
        {
            "recent_days": RECENT_DAYS,
            "baseline_days": BASELINE_DAYS,
            "min_recent": MIN_RECENT,
            "min_ratio": MIN_RATIO,
            "recent_fraction": recent_fraction,
        },
    ).mappings().all()

    if not rows:
        logger.info("News-spike: no spike tickers found")
        return 0

    dedup_cutoff = datetime.now(UTC) - timedelta(days=DEDUP_WINDOW_DAYS)
    written = 0
    for row in rows:
        ticker = row["ticker"]
        recent = int(row["recent"])
        baseline = int(row["baseline"])

        recent_exists = (
            session.query(DiscoveryCandidate.id)
            .filter(
                DiscoveryCandidate.screen == SCREEN_NAME,
                DiscoveryCandidate.ticker == ticker,
                DiscoveryCandidate.seen_at > dedup_cutoff,
            )
            .first()
        )
        if recent_exists:
            continue

        # Expected recent count if baseline rate held.
        expected = (
            baseline * (RECENT_DAYS / (BASELINE_DAYS - RECENT_DAYS))
            if baseline > 0
            else 0.5
        )
        ratio = recent / max(expected, 1.0)

        # Score: ratio of 3 → 0.5, 6 → 0.75, 12+ → ~1.0. Tempered log curve.
        score = Decimal(min(1.0, 0.3 + 0.2 * (ratio - MIN_RATIO + 1))).quantize(
            Decimal("0.000001")
        )

        headlines = session.execute(
            HEADLINE_SQL, {"t": ticker, "recent_days": RECENT_DAYS}
        ).mappings().all()

        evidence = {
            "ticker": ticker,
            "window_days": RECENT_DAYS,
            "baseline_days": BASELINE_DAYS - RECENT_DAYS,
            "recent_news_count": recent,
            "baseline_news_count": baseline,
            "spike_ratio": round(ratio, 2),
            "headlines": [
                {
                    "published_at": h["published_at"].isoformat(),
                    "headline": h["headline"],
                    "source": h["source"],
                    "url": h["url"],
                }
                for h in headlines
            ],
        }

        session.add(
            DiscoveryCandidate(
                ticker=ticker,
                screen=SCREEN_NAME,
                score=score,
                raw_score=Decimal(recent),
                evidence=evidence,
            )
        )
        written += 1

    session.commit()
    logger.info(
        "News-spike: %d candidates written (%d tickers spiked)", written, len(rows)
    )
    return written
