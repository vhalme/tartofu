"""Insider big-bet screen.

Complements cluster-buy: catches issuers where a *single* insider made a
large open-market purchase (≥ MIN_VALUE_USD) that wouldn't trigger the
cluster threshold but still signals high conviction from someone with
non-public information about the business.
"""
from __future__ import annotations

import logging
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import DiscoveryCandidate

logger = logging.getLogger(__name__)

SCREEN_NAME = "insider_big_bet"
MIN_VALUE_USD = Decimal("1000000")  # $1M open-market buy threshold
WINDOW_DAYS = 60
DEDUP_WINDOW_DAYS = 7

BIG_BET_SQL = text(
    """
    WITH recent_buys AS (
        SELECT cik_issuer,
               issuer_name,
               ticker,
               cik_insider,
               insider_name,
               insider_title,
               transaction_date,
               shares,
               price_per_share,
               COALESCE(total_value_usd, shares * price_per_share) AS value_usd
        FROM insider_transactions
        WHERE transaction_code = 'P'
          AND transaction_date >= :cutoff
          AND shares > 0
          AND COALESCE(total_value_usd, shares * price_per_share) >= :min_value
    )
    SELECT cik_issuer,
           MAX(issuer_name)                   AS issuer_name,
           MAX(ticker)                        AS ticker,
           COUNT(*)                           AS n_big_bets,
           MAX(value_usd)                     AS max_bet_value,
           SUM(value_usd)                     AS total_big_bet_value,
           MAX(transaction_date)              AS latest_bet,
           jsonb_agg(jsonb_build_object(
               'cik', cik_insider,
               'name', insider_name,
               'title', insider_title,
               'shares', shares::text,
               'price', price_per_share::text,
               'value_usd', value_usd::text,
               'date', transaction_date::text
           ) ORDER BY value_usd DESC)         AS bets
    FROM recent_buys
    GROUP BY cik_issuer
    ORDER BY max_bet_value DESC;
    """
)


def run(
    session: Session,
    min_value: Decimal = MIN_VALUE_USD,
    window_days: int = WINDOW_DAYS,
) -> int:
    """Run the insider big-bet screen. Returns number of candidates written."""
    cutoff = (datetime.now(UTC) - timedelta(days=window_days)).date()
    rows = session.execute(
        BIG_BET_SQL, {"cutoff": cutoff, "min_value": min_value}
    ).mappings().all()

    if not rows:
        logger.info("Insider big-bet: no buys ≥ $%s in last %d days", min_value, window_days)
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

        max_bet = row["max_bet_value"] or Decimal(0)
        total_bet = row["total_big_bet_value"] or Decimal(0)
        n_big_bets = int(row["n_big_bets"])
        latest_bet = row["latest_bet"]

        evidence = {
            "ticker": ticker,
            "cik_issuer": row["cik_issuer"],
            "issuer_name": row["issuer_name"] or ticker or f"CIK {row['cik_issuer']}",
            "window_days": window_days,
            "min_value_usd": str(min_value),
            "latest_bet": latest_bet.isoformat() if latest_bet else None,
            "n_big_bets": n_big_bets,
            "max_bet_value_usd": str(max_bet),
            "total_big_bet_value_usd": str(total_bet),
            "bets": row["bets"],
        }

        # Score by max single bet, log-scaled. $1M → 0.0, $10M → 0.5, $100M → 1.0.
        max_bet_f = float(max_bet) if max_bet > 0 else 0.0
        score_raw = math.log10(max(max_bet_f, 1) / 1e6) / 2.0
        score = Decimal(max(0.0, min(score_raw, 1.0))).quantize(Decimal("0.000001"))

        session.add(
            DiscoveryCandidate(
                ticker=ticker,
                screen=SCREEN_NAME,
                score=score,
                raw_score=Decimal(max_bet_f),
                evidence=evidence,
            )
        )
        written += 1

    session.commit()
    logger.info(
        "Insider big-bet: %d candidates written (%d matched, %d deduped)",
        written,
        len(rows),
        len(rows) - written,
    )
    return written
