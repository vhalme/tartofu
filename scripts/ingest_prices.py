"""Ingest daily OHLCV prices via yfinance.

Usage:
    uv run python -m scripts.ingest_prices                      # 180d, all candidate tickers
    uv run python -m scripts.ingest_prices --days 30
    uv run python -m scripts.ingest_prices --tickers AAPL,MSFT
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, timedelta

from app.db import SessionLocal
from app.ingest.prices import DEFAULT_LOOKBACK_DAYS, candidate_tickers, fetch_and_store

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger("ingest-prices")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=DEFAULT_LOOKBACK_DAYS)
    parser.add_argument(
        "--tickers",
        type=str,
        default=None,
        help="comma-separated ticker list (default: all discovery_candidates tickers)",
    )
    args = parser.parse_args()

    session = SessionLocal()
    try:
        if args.tickers:
            tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
        else:
            tickers = candidate_tickers(session)

        if not tickers:
            logger.warning("No tickers to fetch")
            return 0

        start = date.today() - timedelta(days=args.days)
        fetch_and_store(session, tickers, start=start)
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
