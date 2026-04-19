"""Company-news ingest via Finnhub. One ticker per API call; rate-limited."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ingest.finnhub import FinnhubClient
from app.models import DiscoveryCandidate, NewsItem

logger = logging.getLogger(__name__)

MAX_HEADLINE_LEN = 500
MAX_URL_LEN = 1000
MAX_SOURCE_LEN = 100
MAX_CATEGORY_LEN = 50


def _truncate(s: str | None, n: int) -> str | None:
    if s is None:
        return None
    return s[:n]


def fetch_and_store(
    client: FinnhubClient,
    session: Session,
    tickers: list[str],
    days: int = 14,
) -> int:
    """Fetch Finnhub company-news for each ticker. Returns rows written."""
    if not tickers:
        return 0

    to_d = date.today()
    from_d = to_d - timedelta(days=days)
    from_s, to_s = from_d.isoformat(), to_d.isoformat()

    total_written = 0
    for i, ticker in enumerate(tickers, 1):
        try:
            items = client.company_news(ticker, from_s, to_s)
        except Exception as e:
            logger.warning("finnhub: %s failed: %s", ticker, e)
            continue

        if not items:
            continue

        rows: list[dict] = []
        seen_ids: set[str] = set()
        for it in items:
            ts = it.get("datetime")
            ext_id = str(it.get("id") or "")
            headline = it.get("headline") or ""
            if not ts or not headline:
                continue
            if ext_id and ext_id in seen_ids:
                continue
            seen_ids.add(ext_id)
            rows.append(
                {
                    "ticker": ticker,
                    "published_at": datetime.fromtimestamp(int(ts), tz=UTC),
                    "headline": _truncate(headline, MAX_HEADLINE_LEN),
                    "summary": it.get("summary") or None,
                    "url": _truncate(it.get("url") or None, MAX_URL_LEN),
                    "source": _truncate(it.get("source") or None, MAX_SOURCE_LEN),
                    "category": _truncate(
                        it.get("category") or None, MAX_CATEGORY_LEN
                    ),
                    "external_id": ext_id or None,
                }
            )

        if not rows:
            continue

        stmt = (
            insert(NewsItem)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["ticker", "external_id"])
            .returning(NewsItem.id)
        )
        inserted = session.execute(stmt).scalars().all()
        total_written += len(inserted)
        session.commit()
        if i % 20 == 0:
            logger.info("finnhub: %d/%d tickers done, %d rows so far", i, len(tickers), total_written)

    logger.info("finnhub: wrote %d news rows across %d ticker(s)", total_written, len(tickers))
    return total_written


def candidate_tickers(session: Session) -> list[str]:
    rows = (
        session.query(DiscoveryCandidate.ticker)
        .filter(DiscoveryCandidate.ticker.isnot(None))
        .distinct()
        .all()
    )
    return sorted({r[0] for r in rows if r[0]})
