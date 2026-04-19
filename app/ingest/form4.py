"""Form 4 insider-transaction ingest.

Walks EDGAR daily master indices, pulls each Form 4 XML, and writes rows into
`insider_transactions`. Idempotent — existing accessions are skipped.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.ingest.edgar import EdgarClient
from app.models import InsiderTransaction

logger = logging.getLogger(__name__)

# Transaction codes we keep. P/S capture open-market buys/sells. A/M/F/D/G
# are grants, option exercises, tax withholdings, dispositions, gifts.
KEEP_CODES = {"P", "S", "A", "M", "F", "D", "G"}


@dataclass
class ParsedTxn:
    cik_issuer: str
    issuer_name: str
    ticker: str | None
    cik_insider: str
    insider_name: str
    insider_title: str | None
    transaction_date: date
    transaction_code: str
    shares: Decimal
    price_per_share: Decimal | None
    total_value_usd: Decimal | None


def _txt(el: ET.Element | None, *path: str) -> str | None:
    cur: ET.Element | None = el
    for tag in path:
        if cur is None:
            return None
        cur = cur.find(tag)
    if cur is None or cur.text is None:
        return None
    return cur.text.strip() or None


def _decimal(s: str | None) -> Decimal | None:
    if s is None:
        return None
    try:
        return Decimal(s)
    except (InvalidOperation, ValueError):
        return None


def _insider_title(rel: ET.Element | None) -> str | None:
    if rel is None:
        return None
    bits = []
    if _txt(rel, "isDirector") == "1":
        bits.append("Director")
    if _txt(rel, "isOfficer") == "1":
        title = _txt(rel, "officerTitle") or "Officer"
        bits.append(title)
    if _txt(rel, "isTenPercentOwner") == "1":
        bits.append("10% Owner")
    return ", ".join(bits) or None


def parse_form4(xml_bytes: bytes) -> list[ParsedTxn]:
    """Extract transactions from a Form 4 XML document."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []

    if _txt(root, "documentType") not in {"4", "4/A"}:
        return []

    issuer = root.find("issuer")
    cik_issuer = _txt(issuer, "issuerCik")
    issuer_name = _txt(issuer, "issuerName")
    ticker = _txt(issuer, "issuerTradingSymbol")
    if not cik_issuer or not issuer_name:
        return []

    owners = root.findall("reportingOwner")
    if not owners:
        return []

    # Form 4s can have multiple reporting owners (joint filings).
    owner_meta: list[tuple[str, str, str | None]] = []
    for o in owners:
        oid = o.find("reportingOwnerId")
        cik_insider = _txt(oid, "rptOwnerCik")
        insider_name = _txt(oid, "rptOwnerName")
        if not cik_insider or not insider_name:
            continue
        owner_meta.append(
            (cik_insider, insider_name, _insider_title(o.find("reportingOwnerRelationship")))
        )
    if not owner_meta:
        return []

    out: list[ParsedTxn] = []
    for txn in root.iter("nonDerivativeTransaction"):
        code = _txt(txn, "transactionCoding", "transactionCode")
        if not code or code not in KEEP_CODES:
            continue
        txn_date_str = _txt(txn, "transactionDate", "value")
        if not txn_date_str:
            continue
        try:
            txn_date = date.fromisoformat(txn_date_str[:10])
        except ValueError:
            continue

        shares = _decimal(_txt(txn, "transactionAmounts", "transactionShares", "value"))
        if shares is None or shares == 0:
            continue
        price = _decimal(
            _txt(txn, "transactionAmounts", "transactionPricePerShare", "value")
        )
        total = shares * price if price is not None else None

        # One transaction row per reporting owner (rare joint-filing case).
        for cik_insider, insider_name, insider_title in owner_meta:
            out.append(
                ParsedTxn(
                    cik_issuer=cik_issuer.lstrip("0") or "0",
                    issuer_name=issuer_name,
                    ticker=ticker,
                    cik_insider=cik_insider.lstrip("0") or "0",
                    insider_name=insider_name,
                    insider_title=insider_title,
                    transaction_date=txn_date,
                    transaction_code=code,
                    shares=shares,
                    price_per_share=price,
                    total_value_usd=total,
                )
            )
    # A single Form 4 can list several non-derivative transactions that collapse
    # onto (insider, date, code, shares) — e.g. a director making multiple equal
    # gifts. They're distinct in SEC data but equivalent for our screens, and
    # our unique constraint rejects the duplicate. Collapse them here.
    seen: set[tuple] = set()
    deduped: list[ParsedTxn] = []
    for t in out:
        key = (t.cik_insider, t.transaction_date, t.transaction_code, t.shares)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(t)
    return deduped


def _parse_master_idx(body: bytes) -> list[tuple[str, str, str]]:
    """Return (cik, form_type, accession) tuples for Form 4 rows only."""
    rows: list[tuple[str, str, str]] = []
    for raw in body.decode("latin-1").splitlines():
        if "|" not in raw:
            continue
        parts = raw.split("|")
        if len(parts) != 5:
            continue
        cik, _name, form, _date, filename = parts
        if form not in {"4", "4/A"}:
            continue
        # filename like: edgar/data/<cik>/<accession-with-dashes>.txt
        base = filename.rsplit("/", 1)[-1]
        accession = base.rsplit(".", 1)[0]
        if not accession or not cik.isdigit():
            continue
        rows.append((cik, form, accession))
    return rows


def _find_form4_xml(index_json: dict) -> str | None:
    items = index_json.get("directory", {}).get("item", [])
    # Prefer named form4 XML; fall back to any .xml that isn't the filing summary.
    xmls = [i["name"] for i in items if i.get("name", "").lower().endswith(".xml")]
    for name in xmls:
        low = name.lower()
        if "form4" in low or low.startswith("wf-form4") or low == "primary_doc.xml":
            return name
    return xmls[0] if xmls else None


def ingest_day(client: EdgarClient, session: Session, day: date) -> tuple[int, int]:
    """Ingest all Form 4 filings from the given day's master index.

    Returns (filings_processed, transactions_written).
    """
    body = client.daily_master_index(day)
    if body is None:
        logger.info("Form 4: no daily index for %s (weekend/holiday)", day.isoformat())
        return 0, 0

    entries = _parse_master_idx(body)
    if not entries:
        return 0, 0

    logger.info("Form 4: %s has %d Form 4 filings", day.isoformat(), len(entries))
    processed = 0
    written = 0

    for cik, _form, accession in entries:
        # Skip if any row for this accession already exists.
        already = (
            session.query(InsiderTransaction.id)
            .filter_by(accession_number=accession)
            .first()
        )
        if already:
            continue

        try:
            index = client.filing_index(cik, accession)
            xml_name = _find_form4_xml(index)
            if not xml_name:
                continue
            xml_bytes = client.filing_file(cik, accession, xml_name)
        except Exception:
            logger.warning("Form 4: failed to fetch %s / %s", cik, accession, exc_info=False)
            continue

        txns = parse_form4(xml_bytes)
        processed += 1
        if not txns:
            continue

        for t in txns:
            session.add(
                InsiderTransaction(
                    cik_issuer=t.cik_issuer,
                    issuer_name=t.issuer_name,
                    ticker=t.ticker,
                    cik_insider=t.cik_insider,
                    insider_name=t.insider_name,
                    insider_title=t.insider_title,
                    transaction_date=t.transaction_date,
                    transaction_code=t.transaction_code,
                    shares=t.shares,
                    price_per_share=t.price_per_share,
                    total_value_usd=t.total_value_usd,
                    accession_number=accession,
                )
            )

        try:
            session.commit()
            written += len(txns)
        except Exception:
            session.rollback()
            logger.warning("Form 4: commit failed for %s, skipping", accession, exc_info=False)

    return processed, written


def ingest_window(
    client: EdgarClient, session: Session, days: int, end: date | None = None
) -> tuple[int, int]:
    """Ingest the last `days` days ending at `end` (default today)."""
    end = end or date.today()
    total_processed = 0
    total_written = 0
    for i in range(days):
        day = end - timedelta(days=i)
        p, w = ingest_day(client, session, day)
        total_processed += p
        total_written += w
    return total_processed, total_written
