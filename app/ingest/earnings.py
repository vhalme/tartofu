"""Earnings-surprise ingest via Finnhub. One ticker per API call; rate-limited."""
from __future__ import annotations

import logging
from datetime import date as date_type
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ingest.finnhub import FinnhubClient
from app.models import DiscoveryCandidate, EarningsSurprise

logger = logging.getLogger(__name__)


def _to_decimal(v) -> Decimal | None:
    if v is None:
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def fetch_and_store(
    client: FinnhubClient,
    session: Session,
    tickers: list[str],
) -> int:
    """Fetch Finnhub earnings-surprise for each ticker. Returns rows written."""
    if not tickers:
        return 0

    total_written = 0
    for i, ticker in enumerate(tickers, 1):
        try:
            items = client.earnings_surprise(ticker)
        except Exception as e:
            logger.warning("finnhub earnings: %s failed: %s", ticker, e)
            continue

        if not items:
            continue

        rows: list[dict] = []
        seen_periods: set[date_type] = set()
        for it in items:
            period_s = it.get("period")
            if not period_s:
                continue
            try:
                period = date_type.fromisoformat(period_s)
            except ValueError:
                continue
            if period in seen_periods:
                continue
            seen_periods.add(period)

            actual = _to_decimal(it.get("actual"))
            estimate = _to_decimal(it.get("estimate"))
            surprise = _to_decimal(it.get("surprise"))
            surprise_pct = _to_decimal(it.get("surprisePercent"))

            rows.append(
                {
                    "ticker": ticker,
                    "period": period,
                    "eps_actual": actual,
                    "eps_estimate": estimate,
                    "surprise": surprise,
                    "surprise_pct": surprise_pct,
                }
            )

        if not rows:
            continue

        stmt = (
            insert(EarningsSurprise)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["ticker", "period"])
            .returning(EarningsSurprise.id)
        )
        inserted = session.execute(stmt).scalars().all()
        total_written += len(inserted)
        session.commit()
        if i % 20 == 0:
            logger.info(
                "finnhub earnings: %d/%d tickers done, %d rows so far",
                i,
                len(tickers),
                total_written,
            )

    logger.info(
        "finnhub earnings: wrote %d rows across %d ticker(s)",
        total_written,
        len(tickers),
    )
    return total_written


def candidate_tickers(session: Session) -> list[str]:
    rows = (
        session.query(DiscoveryCandidate.ticker)
        .filter(DiscoveryCandidate.ticker.isnot(None))
        .distinct()
        .all()
    )
    return sorted({r[0] for r in rows if r[0]})
