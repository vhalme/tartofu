"""Ingest Form 4 insider transactions over a recent window.

Usage:
    uv run python -m scripts.ingest_form4              # last 3 days
    uv run python -m scripts.ingest_form4 --days 7
"""
from __future__ import annotations

import argparse
import logging
import sys

from app.config import settings
from app.db import SessionLocal
from app.ingest.edgar import EdgarClient
from app.ingest.form4 import ingest_window

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger("ingest-form4")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=3, help="days of history to fetch (default: 3)")
    args = parser.parse_args()

    client = EdgarClient(user_agent=settings.edgar_user_agent)
    session = SessionLocal()
    try:
        processed, written = ingest_window(client, session, days=args.days)
        logger.info(
            "Done. filings=%d  transactions_written=%d  window=%d day(s)",
            processed,
            written,
            args.days,
        )
    finally:
        session.close()
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
