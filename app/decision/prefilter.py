"""Haiku pre-filter: cheap ranking over candidate tickers before Sonnet.

Candidates come in as lightweight signal-only summaries (screens + quick price
moves + headline count + earnings surprise). Haiku returns a ranked top-K list
with one-sentence justifications. Sonnet then gets the heavy context bundle
only for those K tickers.
"""
from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from typing import Any

from anthropic import Anthropic
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings

logger = logging.getLogger(__name__)

MODEL = "claude-haiku-4-5-20251001"

SYSTEM_PROMPT = """You are a triage analyst. You are given a list of stock \
candidates, each with a compact signal summary: which screens surfaced them, \
a 30-day price move, a recent-news count, and the latest earnings surprise \
(actual vs estimate). Your job is to pick the top K candidates most worth \
deeper analysis by a senior analyst.

Favor:
- Multiple independent signals (more screens = stronger confirmation)
- Cross-signal hits
- Recent strong earnings beats backing the signal
- Clear directional news
Avoid:
- Single weak signals with no confirmation
- Names with conflicting signals and no clear story

Return the tickers in ranked order (best first) with a one-sentence justification \
each. Use the `emit_ranking` tool. Do NOT include tickers you are not recommending.
"""

RESPONSE_SCHEMA = {
    "type": "object",
    "required": ["ranked"],
    "properties": {
        "ranked": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["ticker", "reason"],
                "properties": {
                    "ticker": {"type": "string"},
                    "reason": {"type": "string"},
                },
            },
        }
    },
}


def _compact_summary(session: Session, ticker: str) -> dict[str, Any]:
    """Cheap per-ticker summary — no full price curve, no full news bodies."""
    screens = session.execute(
        text(
            """
            SELECT screen, MAX(score) AS score
            FROM discovery_candidates
            WHERE ticker = :t
              AND seen_at > NOW() - INTERVAL '90 days'
            GROUP BY screen
            """
        ),
        {"t": ticker},
    ).mappings().all()

    price_row = session.execute(
        text(
            """
            WITH recent AS (
                SELECT close, date
                FROM daily_prices
                WHERE ticker = :t AND date >= :cutoff
                ORDER BY date DESC
                LIMIT 35
            )
            SELECT
                (SELECT close FROM recent ORDER BY date DESC LIMIT 1) AS latest,
                (SELECT close FROM recent ORDER BY date ASC LIMIT 1)  AS oldest
            """
        ),
        {"t": ticker, "cutoff": date.today() - timedelta(days=45)},
    ).mappings().first()

    pct_30d: float | None = None
    if price_row and price_row["latest"] and price_row["oldest"]:
        latest = float(price_row["latest"])
        oldest = float(price_row["oldest"])
        if oldest:
            pct_30d = round((latest / oldest - 1.0) * 100.0, 2)

    news_count = session.execute(
        text(
            """
            SELECT COUNT(*) AS c
            FROM news_items
            WHERE ticker = :t
              AND published_at > NOW() - INTERVAL '14 days'
            """
        ),
        {"t": ticker},
    ).scalar() or 0

    latest_earn = session.execute(
        text(
            """
            SELECT period, surprise_pct
            FROM earnings_surprises
            WHERE ticker = :t
            ORDER BY period DESC
            LIMIT 1
            """
        ),
        {"t": ticker},
    ).mappings().first()

    return {
        "ticker": ticker,
        "screens": [
            {"screen": s["screen"], "score": float(s["score"])} for s in screens
        ],
        "pct_30d": pct_30d,
        "recent_news_count": int(news_count),
        "latest_earnings": (
            {
                "period": latest_earn["period"].isoformat(),
                "surprise_pct": (
                    float(latest_earn["surprise_pct"])
                    if latest_earn["surprise_pct"] is not None
                    else None
                ),
            }
            if latest_earn
            else None
        ),
    }


def rank(
    session: Session, tickers: list[str], top_k: int
) -> list[tuple[str, str]]:
    """Rank candidates with Haiku; return [(ticker, reason)] in chosen order.

    If the API call fails, degrade gracefully and return the first `top_k`
    tickers in input order with an empty reason — Sonnet still runs.
    """
    if not tickers:
        return []
    if len(tickers) <= top_k:
        return [(t, "below pre-filter threshold") for t in tickers]
    if not settings.anthropic_api_key:
        logger.warning("ANTHROPIC_API_KEY not set — skipping Haiku pre-filter")
        return [(t, "") for t in tickers[:top_k]]

    summaries = [_compact_summary(session, t) for t in tickers]
    client = Anthropic(api_key=settings.anthropic_api_key)

    user_msg = (
        f"Pick the top {top_k} tickers worth deeper analysis.\n\n"
        "Candidates:\n"
        + json.dumps(summaries, indent=2, default=str)
        + "\n\nUse the `emit_ranking` tool."
    )

    try:
        resp = client.messages.create(
            model=MODEL,
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
            tools=[
                {
                    "name": "emit_ranking",
                    "description": "Emit the ranked top candidates.",
                    "input_schema": RESPONSE_SCHEMA,
                }
            ],
            tool_choice={"type": "tool", "name": "emit_ranking"},
        )
    except Exception as e:
        logger.warning("Haiku pre-filter failed: %s — falling back to input order", e)
        return [(t, "") for t in tickers[:top_k]]

    for block in resp.content:
        if block.type == "tool_use" and block.name == "emit_ranking":
            ranked = block.input.get("ranked", [])
            valid = {t.upper() for t in tickers}
            out: list[tuple[str, str]] = []
            seen: set[str] = set()
            for item in ranked:
                t = (item.get("ticker") or "").upper()
                if t in valid and t not in seen:
                    out.append((t, item.get("reason") or ""))
                    seen.add(t)
                if len(out) >= top_k:
                    break
            if out:
                return out

    logger.warning("Haiku returned no usable ranking — falling back to input order")
    return [(t, "") for t in tickers[:top_k]]
