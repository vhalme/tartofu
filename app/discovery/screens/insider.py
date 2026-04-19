"""Insider cluster-buy screen.

Flags issuers where N+ distinct insiders made open-market purchases
(transaction_code = 'P') within a rolling window. Insider cluster buys have
historically been one of the highest-signal public data points.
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

SCREEN_NAME = "insider_cluster_buy"
MIN_CLUSTER = 2
WINDOW_DAYS = 30
DEDUP_WINDOW_DAYS = 7

CLUSTER_BUY_SQL = text(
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
    ),
    per_insider AS (
        -- Aggregate each insider's buys at an issuer into one row.
        SELECT cik_issuer,
               MAX(issuer_name)       AS issuer_name,
               MAX(ticker)            AS ticker,
               cik_insider,
               MAX(insider_name)      AS insider_name,
               MAX(insider_title)     AS insider_title,
               SUM(shares)            AS shares,
               SUM(value_usd)         AS value_usd,
               MAX(transaction_date)  AS last_date
        FROM recent_buys
        GROUP BY cik_issuer, cik_insider
    )
    SELECT cik_issuer,
           MAX(issuer_name)                   AS issuer_name,
           MAX(ticker)                        AS ticker,
           COUNT(DISTINCT cik_insider)        AS n_buyers,
           SUM(value_usd)                     AS total_value_usd,
           SUM(shares)                        AS total_shares,
           MAX(last_date)                     AS latest_buy,
           jsonb_agg(jsonb_build_object(
               'cik', cik_insider,
               'name', insider_name,
               'title', insider_title,
               'shares', shares::text,
               'value_usd', value_usd::text,
               'last_date', last_date::text
           ) ORDER BY value_usd DESC NULLS LAST)   AS buyers
    FROM per_insider
    GROUP BY cik_issuer
    HAVING COUNT(DISTINCT cik_insider) >= :min_cluster
    ORDER BY n_buyers DESC, total_value_usd DESC NULLS LAST;
    """
)


def run(
    session: Session,
    min_cluster: int = MIN_CLUSTER,
    window_days: int = WINDOW_DAYS,
) -> int:
    """Run the insider cluster-buy screen. Returns number of candidates written."""
    cutoff = (datetime.now(UTC) - timedelta(days=window_days)).date()
    rows = session.execute(
        CLUSTER_BUY_SQL, {"cutoff": cutoff, "min_cluster": min_cluster}
    ).mappings().all()

    if not rows:
        logger.info("Insider cluster-buy: no candidates meet threshold (%d)", min_cluster)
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

        n_buyers = int(row["n_buyers"])
        total_value = row["total_value_usd"] or Decimal(0)
        latest_buy = row["latest_buy"]

        evidence = {
            "ticker": ticker,
            "cik_issuer": row["cik_issuer"],
            "issuer_name": row["issuer_name"] or ticker or f"CIK {row['cik_issuer']}",
            "window_days": window_days,
            "latest_buy": latest_buy.isoformat() if latest_buy else None,
            "n_buyers": n_buyers,
            "total_bought_value_usd": str(total_value),
            "total_bought_shares": str(row["total_shares"] or 0),
            "buyers": row["buyers"],
        }

        cluster_score = min((n_buyers - 1) / 5.0, 1.0)
        value_dollars = float(total_value) if total_value > 0 else 0.0
        value_score = max(0.0, min(math.log10(max(value_dollars, 1) / 1e6) / 3.0, 1.0))
        score = Decimal(0.5 * cluster_score + 0.5 * value_score).quantize(Decimal("0.000001"))

        session.add(
            DiscoveryCandidate(
                ticker=ticker,
                screen=SCREEN_NAME,
                score=score,
                raw_score=Decimal(n_buyers),
                evidence=evidence,
            )
        )
        written += 1

    session.commit()
    logger.info(
        "Insider cluster-buy: %d candidates written (%d matched, %d deduped)",
        written,
        len(rows),
        len(rows) - written,
    )
    return written
