"""SEC 8-K event-signal screen.

Surfaces issuers who filed an 8-K in the window containing one of the items
that are historically meaningful for price movement: restatements, change
of control, management changes, completed acquisitions, or new material
agreements.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ingest.ticker_resolver import resolve_by_cik
from app.models import DiscoveryCandidate

logger = logging.getLogger(__name__)

SCREEN_NAME = "sec_event_signal"
WINDOW_DAYS = 30
DEDUP_WINDOW_DAYS = 7

# Item code → (label, score weight). Score weight is the "if this is the
# top signal item, score = this" value, clipped into [0, 1].
SIGNAL_ITEMS: dict[str, tuple[str, float]] = {
    "4.02": ("Restatement of prior financials", 0.9),
    "5.01": ("Change in control", 0.85),
    "2.01": ("Completed acquisition/disposition", 0.65),
    "5.02": ("Management change (director/officer)", 0.6),
    "1.01": ("Material definitive agreement", 0.45),
    "2.06": ("Material impairment", 0.55),
    "3.01": ("Delisting / listing standard notice", 0.7),
}

EVENT_SQL = text(
    """
    SELECT id,
           cik,
           ticker,
           issuer_name,
           filing_date,
           accession_number,
           items,
           raw_url
    FROM sec_events
    WHERE filing_date >= :cutoff
      AND items ?| :signal_items
    ORDER BY filing_date DESC, id DESC;
    """
)


def run(session: Session, window_days: int = WINDOW_DAYS) -> int:
    cutoff = (datetime.now(UTC) - timedelta(days=window_days)).date()
    rows = session.execute(
        EVENT_SQL,
        {"cutoff": cutoff, "signal_items": list(SIGNAL_ITEMS.keys())},
    ).mappings().all()

    if not rows:
        logger.info("SEC event-signal: no matching events in last %d days", window_days)
        return 0

    # Aggregate by CIK (one candidate per issuer, even if multiple 8-Ks hit).
    # Resolve ticker from CIK when the event row lacks one (older ingests).
    by_cik: dict[str, dict] = {}
    for row in rows:
        cik = row["cik"]
        ticker = row["ticker"]
        if not ticker:
            resolved = resolve_by_cik(cik)
            if resolved:
                ticker = resolved[0]
        slot = by_cik.setdefault(
            cik,
            {
                "cik": cik,
                "ticker": ticker,
                "issuer_name": row["issuer_name"],
                "events": [],
                "all_signal_items": set(),
            },
        )
        matched = [i for i in (row["items"] or []) if i in SIGNAL_ITEMS]
        slot["events"].append(
            {
                "accession": row["accession_number"],
                "filing_date": row["filing_date"].isoformat(),
                "items": row["items"],
                "signal_items": matched,
                "raw_url": row["raw_url"],
            }
        )
        slot["all_signal_items"].update(matched)

    dedup_cutoff = datetime.now(UTC) - timedelta(days=DEDUP_WINDOW_DAYS)
    written = 0
    for cik, agg in by_cik.items():
        ticker = agg["ticker"]

        dedup_filter = [
            DiscoveryCandidate.screen == SCREEN_NAME,
            DiscoveryCandidate.seen_at > dedup_cutoff,
        ]
        if ticker:
            dedup_filter.append(DiscoveryCandidate.ticker == ticker)
        else:
            # Fall back to evidence->>'cik' check
            dedup_filter.append(
                text("evidence->>'cik' = :cik").bindparams(cik=cik)
            )
        recent = session.query(DiscoveryCandidate.id).filter(*dedup_filter).first()
        if recent:
            continue

        top_item = max(
            agg["all_signal_items"], key=lambda i: SIGNAL_ITEMS[i][1]
        )
        score = Decimal(SIGNAL_ITEMS[top_item][1]).quantize(Decimal("0.000001"))

        evidence = {
            "cik": cik,
            "ticker": ticker,
            "issuer_name": agg["issuer_name"],
            "window_days": window_days,
            "n_events": len(agg["events"]),
            "signal_items": sorted(agg["all_signal_items"]),
            "top_signal_item": top_item,
            "top_signal_label": SIGNAL_ITEMS[top_item][0],
            "events": agg["events"],
        }

        session.add(
            DiscoveryCandidate(
                ticker=ticker,
                screen=SCREEN_NAME,
                score=score,
                raw_score=Decimal(len(agg["events"])),
                evidence=evidence,
            )
        )
        written += 1

    session.commit()
    logger.info(
        "SEC event-signal: %d candidates written (%d issuers matched)",
        written,
        len(by_cik),
    )
    return written
