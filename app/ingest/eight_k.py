"""8-K material event ingest.

Walks EDGAR daily master indices, fetches each 8-K primary doc, and extracts
the Item numbers listed in the filing. Writes rows into `sec_events`.
"""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.ingest.edgar import EdgarClient
from app.ingest.ticker_resolver import resolve_by_cik
from app.models import SecEvent

logger = logging.getLogger(__name__)

ITEM_RE = re.compile(r"Item\s+(\d+\.\d+)\b", re.IGNORECASE)
# Primary doc size for 8-K is normally 5–50 KB. Cap at 256 KB to avoid
# pulling giant exhibits-embedded files when extracting items.
MAX_DOC_BYTES = 256 * 1024


def _parse_master_idx_for_8k(body: bytes) -> list[tuple[str, str, str, str]]:
    """Return (cik, company_name, form_type, accession) tuples for 8-K rows."""
    rows: list[tuple[str, str, str, str]] = []
    for raw in body.decode("latin-1").splitlines():
        if "|" not in raw:
            continue
        parts = raw.split("|")
        if len(parts) != 5:
            continue
        cik, name, form, _date, filename = parts
        if form not in {"8-K", "8-K/A"}:
            continue
        base = filename.rsplit("/", 1)[-1]
        accession = base.rsplit(".", 1)[0]
        if not accession or not cik.isdigit():
            continue
        rows.append((cik, name.strip(), form, accession))
    return rows


_XBRL_REPORT = re.compile(r"^r\d+\.htm?$")


def _candidate_primary_docs(index_json: dict) -> list[str]:
    """Return plausible 8-K primary-document filenames, smallest first.

    Excludes auto-generated index/xbrl/report files and obvious exhibits.
    The primary 8-K cover page is typically the smallest non-exhibit .htm.
    """
    items = index_json.get("directory", {}).get("item", [])
    cands: list[tuple[int, str]] = []
    for it in items:
        name = it.get("name", "")
        low = name.lower()
        if not low.endswith((".htm", ".html")):
            continue
        # Skip auto-generated files (accession-prefixed, index pages).
        if low.startswith(("0000", "0001", "0002")) or "-index" in low:
            continue
        # Skip XBRL report fragments (R1.htm, R2.htm, …).
        if _XBRL_REPORT.match(low):
            continue
        # Skip obvious exhibits. Filer naming conventions include:
        #   ex99-1.htm, exhibit.htm, a-ex99.htm, d33175dex991.htm (d<hash>dex<num>)
        if low.startswith("ex") or "-ex" in low or "exhibit" in low:
            continue
        if re.search(r"dex\d", low):
            continue
        size = int(it.get("size") or 0) or 10**9
        cands.append((size, name))
    cands.sort(key=lambda x: x[0])
    return [n for _, n in cands]


def _strip_html(text: str) -> str:
    """Crude HTML strip — good enough for item-number extraction."""
    # Remove script/style blocks entirely.
    text = re.sub(r"<(script|style).*?</\1>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    # Remove tags.
    text = re.sub(r"<[^>]+>", " ", text)
    # Decode common entities.
    return (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&#8209;", "-")
        .replace("\xa0", " ")
    )


def extract_items(doc_bytes: bytes) -> list[str]:
    """Return unique Item numbers (e.g. ['5.02', '9.01']) from an 8-K doc."""
    text = doc_bytes[:MAX_DOC_BYTES].decode("utf-8", errors="replace")
    text = _strip_html(text)
    seen: list[str] = []
    for m in ITEM_RE.finditer(text):
        item = m.group(1)
        if item not in seen:
            seen.append(item)
    return seen


def ingest_day(client: EdgarClient, session: Session, day: date) -> tuple[int, int]:
    """Ingest all 8-K filings from the given day's master index.

    Returns (filings_processed, rows_written).
    """
    body = client.daily_master_index(day)
    if body is None:
        logger.info("8-K: no daily index for %s", day.isoformat())
        return 0, 0

    entries = _parse_master_idx_for_8k(body)
    if not entries:
        return 0, 0

    logger.info("8-K: %s has %d filings", day.isoformat(), len(entries))
    processed = 0
    written = 0

    for cik, company, form, accession in entries:
        already = (
            session.query(SecEvent.id).filter_by(accession_number=accession).first()
        )
        if already:
            continue

        try:
            index = client.filing_index(cik, accession)
            doc_candidates = _candidate_primary_docs(index)
            if not doc_candidates:
                continue
            # Try smallest candidate first — cover pages are usually compact.
            # Fall back to larger candidates only if item extraction is empty.
            items: list[str] = []
            doc_name = doc_candidates[0]
            for cand in doc_candidates[:3]:
                doc_bytes = client.filing_file(cik, accession, cand)
                found = extract_items(doc_bytes)
                if found:
                    items = found
                    doc_name = cand
                    break
        except Exception:
            logger.warning("8-K: failed to fetch %s / %s", cik, accession, exc_info=False)
            continue
        processed += 1

        acc_dashless = accession.replace("-", "")
        raw_url = (
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
            f"{acc_dashless}/{doc_name}"
        )

        resolved = resolve_by_cik(cik)
        ticker = resolved[0] if resolved else None

        session.add(
            SecEvent(
                cik=cik,
                ticker=ticker,
                issuer_name=company,
                form_type=form,
                filing_date=day,
                accession_number=accession,
                items=items,
                raw_url=raw_url,
            )
        )
        try:
            session.commit()
            written += 1
        except Exception:
            session.rollback()
            logger.warning("8-K: commit failed for %s, skipping", accession, exc_info=False)

    return processed, written


def ingest_window(
    client: EdgarClient, session: Session, days: int, end: date | None = None
) -> tuple[int, int]:
    end = end or date.today()
    total_processed = 0
    total_written = 0
    for i in range(days):
        day = end - timedelta(days=i)
        p, w = ingest_day(client, session, day)
        total_processed += p
        total_written += w
    return total_processed, total_written
