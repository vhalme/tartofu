"""Run the LLM decision loop over top discovery candidates.

Usage:
    uv run python -m scripts.run_decisions                 # top 10 by score
    uv run python -m scripts.run_decisions --top 5
    uv run python -m scripts.run_decisions --tickers CAG,YORW
"""
from __future__ import annotations

import argparse
import logging
import sys

from app.db import SessionLocal
from app.decision.runner import decide_one, top_candidate_tickers

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger("decisions")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument(
        "--tickers",
        type=str,
        default=None,
        help="comma-separated list (overrides --top)",
    )
    args = parser.parse_args()

    session = SessionLocal()
    try:
        if args.tickers:
            tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
        else:
            tickers = top_candidate_tickers(session, limit=args.top)

        if not tickers:
            logger.warning("No tickers to decide on")
            return 0

        logger.info("Deciding on %d ticker(s): %s", len(tickers), tickers)
        passed = 0
        for t in tickers:
            try:
                row = decide_one(session, t)
                if row.all_gates_passed:
                    passed += 1
            except Exception as e:
                logger.warning("  %s  ERROR  %s", t, e, exc_info=False)
        logger.info("Done. %d/%d passed all gates", passed, len(tickers))
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
