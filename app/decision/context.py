"""Build the context bundle handed to the LLM for a single candidate.

Pulls the candidate + any sibling screens that agree on the ticker + a recent
price summary. Kept deliberately small so the prompt stays cheap.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def _pct(a: float, b: float) -> float | None:
    if not b:
        return None
    return round((a / b - 1.0) * 100.0, 2)


def _price_summary(session: Session, ticker: str) -> dict[str, Any] | None:
    """Return last close + short-window % moves, or None if no data."""
    rows = session.execute(
        text(
            """
            SELECT date, close, volume
            FROM daily_prices
            WHERE ticker = :t
              AND date >= :cutoff
            ORDER BY date ASC
            """
        ),
        {"t": ticker, "cutoff": date.today() - timedelta(days=220)},
    ).all()
    if not rows:
        return None

    closes = [float(r.close) for r in rows]
    latest_close = closes[-1]
    latest_date = rows[-1].date

    def _back(n: int) -> float | None:
        return closes[-1 - n] if len(closes) > n else None

    ma_50 = sum(closes[-50:]) / 50 if len(closes) >= 50 else None
    ma_200 = sum(closes[-200:]) / 200 if len(closes) >= 200 else None

    window = closes[-min(len(closes), 60) :]
    return {
        "latest_date": latest_date.isoformat(),
        "latest_close": round(latest_close, 4),
        "pct_1d": _pct(latest_close, _back(1)) if _back(1) else None,
        "pct_5d": _pct(latest_close, _back(5)) if _back(5) else None,
        "pct_30d": _pct(latest_close, _back(30)) if _back(30) else None,
        "pct_above_ma50": _pct(latest_close, ma_50) if ma_50 else None,
        "pct_above_ma200": _pct(latest_close, ma_200) if ma_200 else None,
        "window_high": round(max(window), 4),
        "window_low": round(min(window), 4),
        "avg_volume_20d": int(
            sum(float(r.volume) for r in rows[-20:]) / min(20, len(rows))
        ),
    }


EARNINGS_LIMIT = 4


def _recent_earnings(session: Session, ticker: str) -> list[dict[str, Any]]:
    """Last N quarterly EPS actual-vs-estimate rows, newest first."""
    rows = session.execute(
        text(
            """
            SELECT period, eps_actual, eps_estimate, surprise, surprise_pct
            FROM earnings_surprises
            WHERE ticker = :t
            ORDER BY period DESC
            LIMIT :lim
            """
        ),
        {"t": ticker, "lim": EARNINGS_LIMIT},
    ).mappings().all()
    return [
        {
            "period": r["period"].isoformat(),
            "eps_actual": float(r["eps_actual"]) if r["eps_actual"] is not None else None,
            "eps_estimate": float(r["eps_estimate"]) if r["eps_estimate"] is not None else None,
            "surprise": float(r["surprise"]) if r["surprise"] is not None else None,
            "surprise_pct": float(r["surprise_pct"]) if r["surprise_pct"] is not None else None,
        }
        for r in rows
    ]


NEWS_LIMIT = 15


def _recent_news(session: Session, ticker: str) -> list[dict[str, Any]]:
    rows = session.execute(
        text(
            """
            SELECT published_at, headline, source, url
            FROM news_items
            WHERE ticker = :t
              AND published_at > NOW() - INTERVAL '14 days'
            ORDER BY published_at DESC
            LIMIT :lim
            """
        ),
        {"t": ticker, "lim": NEWS_LIMIT},
    ).mappings().all()
    return [
        {
            "published_at": r["published_at"].isoformat(),
            "headline": r["headline"],
            "source": r["source"],
            "url": r["url"],
        }
        for r in rows
    ]


def build_context(session: Session, ticker: str) -> dict[str, Any]:
    """All signals + price snapshot + recent news for one ticker."""
    screens = session.execute(
        text(
            """
            SELECT screen, score, seen_at, evidence
            FROM discovery_candidates
            WHERE ticker = :t
              AND seen_at > NOW() - INTERVAL '90 days'
            ORDER BY seen_at DESC, score DESC
            """
        ),
        {"t": ticker},
    ).mappings().all()

    issuer_name = None
    for s in screens:
        ev = s["evidence"] or {}
        if ev.get("issuer_name"):
            issuer_name = ev["issuer_name"]
            break

    return {
        "ticker": ticker,
        "issuer_name": issuer_name,
        "screens": [
            {
                "screen": s["screen"],
                "score": float(s["score"]),
                "seen_at": s["seen_at"].isoformat(),
                "evidence": s["evidence"],
            }
            for s in screens
        ],
        "price": _price_summary(session, ticker),
        "recent_earnings": _recent_earnings(session, ticker),
        "recent_news": _recent_news(session, ticker),
    }
