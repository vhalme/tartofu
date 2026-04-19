"""Run all discovery screens and write candidates.

Usage:
    uv run python -m scripts.run_screens
"""
from __future__ import annotations

import logging
import sys

from app.db import SessionLocal
from app.discovery.screens import (
    cross_signal,
    insider,
    insider_big_bet,
    news_spike,
    sec_event,
    thirteen_f,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger("screens")


def main() -> int:
    session = SessionLocal()
    total = 0
    try:
        total += thirteen_f.run(session)
        total += insider.run(session)
        total += insider_big_bet.run(session)
        total += sec_event.run(session)
        total += news_spike.run(session)
        # Meta-screen: runs last so it sees everything written above.
        total += cross_signal.run(session)
        # future: momentum.run(session), ...
    finally:
        session.close()

    logger.info("Total new candidates: %d", total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
