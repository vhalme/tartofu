"""Ingest Finnhub earnings surprises.

Usage:
    uv run python -m scripts.ingest_earnings                   # all candidate tickers
    uv run python -m scripts.ingest_earnings --tickers AAPL,MSFT
"""
from __future__ import annotations

import argparse
import logging
import sys

from app.config import settings
from app.db import SessionLocal
from app.ingest.earnings import candidate_tickers, fetch_and_store
from app.ingest.finnhub import FinnhubClient

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger("ingest-earnings")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--tickers",
        type=str,
        default=None,
        help="comma-separated list (default: all discovery candidate tickers)",
    )
    args = parser.parse_args()

    if not settings.finnhub_api_key:
        logger.error("FINNHUB_API_KEY not set")
        return 1

    client = FinnhubClient(api_key=settings.finnhub_api_key)
    session = SessionLocal()
    try:
        if args.tickers:
            tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
        else:
            tickers = candidate_tickers(session)
        if not tickers:
            logger.warning("No tickers to fetch")
            return 0
        fetch_and_store(client, session, tickers)
    finally:
        session.close()
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
