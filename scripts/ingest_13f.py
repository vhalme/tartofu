"""Ingest recent 13F-HR filings for tracked superinvestors.

Usage:
    uv run python -m scripts.ingest_13f            # all active filers
    uv run python -m scripts.ingest_13f 0001067983 # one filer by CIK
"""
from __future__ import annotations

import logging
import sys

from app.config import settings
from app.db import SessionLocal
from app.ingest.edgar import EdgarClient
from app.ingest.thirteen_f import ingest_filer
from app.models import Superinvestor

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger("ingest-13f")


def main() -> int:
    target_cik = sys.argv[1].zfill(10) if len(sys.argv) > 1 else None

    client = EdgarClient(user_agent=settings.edgar_user_agent)
    session = SessionLocal()
    total_new = 0

    try:
        query = session.query(Superinvestor).filter_by(active=True)
        if target_cik:
            query = query.filter_by(cik=target_cik)
        filers = query.all()

        if not filers:
            logger.error("No active filers found%s", f" for CIK {target_cik}" if target_cik else "")
            return 1

        for filer in filers:
            try:
                n = ingest_filer(client, session, filer)
                total_new += n
                logger.info("%s: %d new filing(s)", filer.name, n)
            except Exception:
                logger.exception("Failed to ingest %s (%s)", filer.name, filer.cik)
    finally:
        session.close()
        client.close()

    logger.info("Done. total new filings=%d", total_new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
