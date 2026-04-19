"""13F superinvestor cluster-add screen.

Finds CUSIPs that N or more tracked superinvestors *newly* held in the latest
reported quarter (no position in any filing from the prior year).
"""
from __future__ import annotations

import logging
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ingest.ticker_resolver import resolve_by_name
from app.models import DiscoveryCandidate

logger = logging.getLogger(__name__)

SCREEN_NAME = "13f_cluster_add"
# With ~10 active filers, 3+ independent "new" additions to the same name is very
# rare in a given quarter. Default of 2 surfaces meaningful overlap; raise as the
# tracked-filer universe grows.
MIN_CLUSTER = 2
DEDUP_WINDOW_DAYS = 7

CLUSTER_ADD_SQL = text(
    """
    WITH per_investor_latest AS (
        -- Each investor's most recent filing period. Investors with only one
        -- filing are excluded — we can't tell what's "new" without a baseline.
        SELECT superinvestor_id, MAX(period_of_report) AS latest
        FROM thirteen_f_filings
        GROUP BY superinvestor_id
        HAVING COUNT(DISTINCT period_of_report) >= 2
    ),
    latest_filings AS (
        SELECT f.id AS filing_id,
               f.superinvestor_id,
               f.period_of_report
        FROM thirteen_f_filings f
        JOIN per_investor_latest pil
          ON pil.superinvestor_id = f.superinvestor_id
         AND pil.latest = f.period_of_report
    ),
    latest_positions AS (
        SELECT lf.superinvestor_id,
               lf.period_of_report,
               p.cusip,
               p.issuer_name,
               p.value_usd
        FROM latest_filings lf
        JOIN thirteen_f_positions p ON p.filing_id = lf.filing_id
        WHERE p.put_call IS NULL
    ),
    prev_positions AS (
        SELECT DISTINCT f.superinvestor_id, p.cusip
        FROM thirteen_f_filings f
        JOIN thirteen_f_positions p ON p.filing_id = f.id
        JOIN per_investor_latest pil ON pil.superinvestor_id = f.superinvestor_id
        WHERE f.period_of_report < pil.latest
          AND f.period_of_report >= pil.latest - INTERVAL '1 year'
          AND p.put_call IS NULL
    ),
    new_positions AS (
        SELECT l.superinvestor_id,
               l.cusip,
               l.issuer_name,
               l.value_usd,
               l.period_of_report,
               si.name AS investor_name,
               si.cik AS investor_cik
        FROM latest_positions l
        LEFT JOIN prev_positions pp
          ON pp.superinvestor_id = l.superinvestor_id AND pp.cusip = l.cusip
        JOIN superinvestors si ON si.id = l.superinvestor_id
        WHERE pp.cusip IS NULL
    )
    SELECT cusip,
           MAX(issuer_name)                      AS issuer_name,
           COUNT(DISTINCT superinvestor_id)      AS n_adders,
           SUM(value_usd)                        AS total_value_usd,
           MAX(period_of_report)                 AS latest_period,
           jsonb_agg(jsonb_build_object(
               'cik', investor_cik,
               'name', investor_name,
               'value_usd', value_usd::text,
               'period', period_of_report::text
           ))                                     AS adders
    FROM new_positions
    GROUP BY cusip
    HAVING COUNT(DISTINCT superinvestor_id) >= :min_cluster
    ORDER BY n_adders DESC, total_value_usd DESC NULLS LAST;
    """
)


def run(session: Session, min_cluster: int = MIN_CLUSTER) -> int:
    """Run the 13F cluster-add screen; write candidates.

    Idempotent-ish: skips writing a candidate for (screen, cusip) if one was
    already written within the last DEDUP_WINDOW_DAYS days.

    Returns the number of new candidate rows written.
    """
    rows = session.execute(CLUSTER_ADD_SQL, {"min_cluster": min_cluster}).mappings().all()

    if not rows:
        logger.info("13F cluster-add: no candidates meet threshold (%d)", min_cluster)
        return 0

    cutoff = datetime.now(UTC) - timedelta(days=DEDUP_WINDOW_DAYS)
    written = 0
    for row in rows:
        recent = (
            session.query(DiscoveryCandidate.id)
            .filter(
                DiscoveryCandidate.screen == SCREEN_NAME,
                DiscoveryCandidate.cusip == row["cusip"],
                DiscoveryCandidate.seen_at > cutoff,
            )
            .first()
        )
        if recent:
            continue

        n_adders = int(row["n_adders"])
        total_value = row["total_value_usd"] or Decimal(0)
        latest_period = row["latest_period"]

        resolved = resolve_by_name(row["issuer_name"])
        ticker = resolved[0] if resolved else None
        cik_issuer = resolved[1] if resolved else None

        evidence = {
            "cusip": row["cusip"],
            "ticker": ticker,
            "cik_issuer": cik_issuer,
            "issuer_name": row["issuer_name"],
            "period_of_report": latest_period.isoformat() if latest_period else None,
            "n_adders": n_adders,
            "total_added_value_usd": str(total_value),
            "adders": row["adders"],
        }

        # Blend cluster size with total dollar value so we can rank candidates
        # when many share the same n_adders. Cluster: 2→0.2, 3→0.4, … capped at 1.0.
        # Value: log-scaled, $10M→0, $100M→0.33, $1B→0.67, $10B→1.0.
        cluster_score = min((n_adders - 1) / 5.0, 1.0)
        value_dollars = float(total_value) if total_value > 0 else 0.0
        value_score = max(0.0, min(math.log10(max(value_dollars, 1) / 1e7) / 3.0, 1.0))
        score = Decimal(0.5 * cluster_score + 0.5 * value_score).quantize(Decimal("0.000001"))
        session.add(
            DiscoveryCandidate(
                cusip=row["cusip"],
                ticker=ticker,
                screen=SCREEN_NAME,
                score=score,
                raw_score=Decimal(n_adders),
                evidence=evidence,
            )
        )
        written += 1

    session.commit()
    logger.info(
        "13F cluster-add: %d candidates written (%d matched threshold, %d deduped)",
        written,
        len(rows),
        len(rows) - written,
    )
    return written
