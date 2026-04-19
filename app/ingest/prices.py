"""Daily OHLCV price ingest via yfinance.

Batch-downloads in a single call (much faster than per-ticker fetches) and
upserts into `daily_prices` so re-runs are idempotent.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal

import yfinance as yf
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import DailyPrice, DiscoveryCandidate

logger = logging.getLogger(__name__)

DEFAULT_LOOKBACK_DAYS = 180


def _to_decimal(val: float) -> Decimal:
    return Decimal(f"{float(val):.6f}")


def fetch_and_store(
    session: Session,
    tickers: list[str],
    start: date,
    end: date | None = None,
) -> int:
    """Fetch OHLCV from yfinance for `tickers` in [start, end]. Returns rows written."""
    if not tickers:
        return 0

    end = end or date.today()
    # yfinance treats `end` as exclusive; add a day so the caller's `end` is inclusive.
    yf_end = end + timedelta(days=1)
    logger.info(
        "yfinance: fetching %d ticker(s) from %s to %s", len(tickers), start, end
    )

    data = yf.download(
        tickers=tickers,
        start=start.isoformat(),
        end=yf_end.isoformat(),
        group_by="ticker",
        auto_adjust=True,
        progress=False,
        threads=True,
    )

    if data.empty:
        logger.warning("yfinance returned empty DataFrame")
        return 0

    total_written = 0
    for ticker in tickers:
        try:
            df = data[ticker]
        except KeyError:
            logger.warning("yfinance: no data for %s", ticker)
            continue

        rows: list[dict] = []
        for idx, row in df.iterrows():
            if row.isna().any():
                continue
            rows.append(
                {
                    "ticker": ticker,
                    "date": idx.date(),
                    "open": _to_decimal(row["Open"]),
                    "high": _to_decimal(row["High"]),
                    "low": _to_decimal(row["Low"]),
                    "close": _to_decimal(row["Close"]),
                    "volume": int(row["Volume"]),
                }
            )

        if not rows:
            logger.warning("yfinance: %s returned no usable rows", ticker)
            continue

        stmt = (
            insert(DailyPrice)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["ticker", "date"])
            .returning(DailyPrice.id)
        )
        inserted_ids = session.execute(stmt).scalars().all()
        total_written += len(inserted_ids)

    session.commit()
    logger.info("yfinance: wrote %d new rows", total_written)
    return total_written


def candidate_tickers(session: Session) -> list[str]:
    """Distinct tickers across all discovery_candidates."""
    rows = (
        session.query(DiscoveryCandidate.ticker)
        .filter(DiscoveryCandidate.ticker.isnot(None))
        .distinct()
        .all()
    )
    return sorted({r[0] for r in rows if r[0]})
