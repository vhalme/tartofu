"""13F-HR ingestion: parse the InformationTable XML and upsert into Postgres.

Note on value units: pre-2023 Q2 filings report `value` in thousands of dollars;
later filings report whole dollars. We normalize to whole dollars using the
period-of-report date as the switchover reference.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.ingest.edgar import EdgarClient
from app.models import Superinvestor, ThirteenFFiling, ThirteenFPosition

logger = logging.getLogger(__name__)

# SEC switched 13F value reporting from thousands to whole dollars for periods
# ending 2022-06-30 and later (per Release 34-94313).
VALUE_UNIT_DOLLARS_SINCE = date(2022, 6, 30)

# Minimum report period we ingest — older data uses the old unit and is rarely
# useful for current-quarter cluster detection.
MIN_PERIOD = date(2023, 6, 30)

NS = "http://www.sec.gov/edgar/document/thirteenf/informationtable"


@dataclass
class ParsedPosition:
    name: str
    cusip: str
    value_usd: Decimal
    shares: Decimal
    put_call: str | None


def _find(el: ET.Element, tag: str) -> ET.Element | None:
    found = el.find(f"{{{NS}}}{tag}")
    if found is not None:
        return found
    return el.find(tag)


def _text(el: ET.Element, tag: str) -> str | None:
    found = _find(el, tag)
    return found.text.strip() if (found is not None and found.text) else None


def parse_information_table(xml_bytes: bytes, period: date) -> list[ParsedPosition]:
    """Parse a 13F-HR InformationTable XML into a list of positions (value in USD)."""
    root = ET.fromstring(xml_bytes)
    unit_multiplier = Decimal(1) if period >= VALUE_UNIT_DOLLARS_SINCE else Decimal(1000)

    positions: list[ParsedPosition] = []
    info_tables = root.findall(f"{{{NS}}}infoTable") or root.findall("infoTable")
    for it in info_tables:
        cusip = _text(it, "cusip")
        name = _text(it, "nameOfIssuer")
        value_raw = _text(it, "value")
        if not cusip or not name or value_raw is None:
            continue

        shrs_el = _find(it, "shrsOrPrnAmt")
        shares_raw = _text(shrs_el, "sshPrnamt") if shrs_el is not None else "0"

        positions.append(
            ParsedPosition(
                name=name,
                cusip=cusip.upper(),
                value_usd=Decimal(value_raw) * unit_multiplier,
                shares=Decimal(shares_raw or "0"),
                put_call=_text(it, "putCall"),
            )
        )
    return positions


def _extract_13f_filings(submissions: dict, min_period: date) -> list[dict]:
    """Pull 13F-HR filings (not amendments) from a submissions.json payload."""
    recent = submissions.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    accession = recent.get("accessionNumber", [])
    filing_date = recent.get("filingDate", [])
    report_date = recent.get("reportDate", [])
    primary_doc = recent.get("primaryDocument", [])

    out = []
    for i, form in enumerate(forms):
        if form != "13F-HR":
            continue
        period = date.fromisoformat(report_date[i])
        if period < min_period:
            continue
        out.append(
            {
                "accession": accession[i],
                "filing_date": date.fromisoformat(filing_date[i]),
                "period": period,
                "primary_doc": primary_doc[i],
            }
        )
    out.sort(key=lambda f: f["period"], reverse=True)
    return out


def _find_information_table_filename(index_json: dict) -> str | None:
    """Pick the InformationTable XML from a filing directory listing.

    Modern 13F-HR filings ship the holdings as `infotable.xml` (or variants:
    `InformationTable.xml`, `form13fInfoTable.xml`, …). The cover page lives
    in `primary_doc.xml`, which we skip.
    """
    items = index_json.get("directory", {}).get("item", [])
    for item in items:
        name = item.get("name", "")
        lower = name.lower()
        if not lower.endswith(".xml"):
            continue
        if lower == "primary_doc.xml":
            continue
        stripped = lower.replace("_", "").replace("-", "").replace(" ", "")
        if "infotable" in stripped or "informationtable" in stripped:
            return name
    return None


def ingest_filer(
    client: EdgarClient,
    session: Session,
    filer: Superinvestor,
    *,
    max_filings: int = 4,
    min_period: date = MIN_PERIOD,
) -> int:
    """Fetch up to `max_filings` recent 13F-HRs for a filer; write new ones to DB.

    Returns the number of newly ingested filings (existing ones are skipped).
    """
    submissions = client.submissions(filer.cik)
    filings = _extract_13f_filings(submissions, min_period)[:max_filings]

    new_count = 0
    for f in filings:
        exists = session.query(ThirteenFFiling.id).filter_by(
            accession_number=f["accession"]
        ).first()
        if exists:
            continue

        try:
            index = client.filing_index(filer.cik, f["accession"])
        except Exception:
            logger.exception(
                "Failed to fetch filing index for %s / %s", filer.cik, f["accession"]
            )
            continue

        it_filename = _find_information_table_filename(index)
        if not it_filename:
            names = [i.get("name") for i in index.get("directory", {}).get("item", [])]
            logger.warning(
                "No InformationTable found in %s (%s). Files: %s",
                f["accession"],
                filer.name,
                names,
            )
            continue

        try:
            xml_bytes = client.filing_file(filer.cik, f["accession"], it_filename)
            positions = parse_information_table(xml_bytes, f["period"])
        except Exception:
            logger.exception(
                "Failed to parse InformationTable for %s / %s",
                filer.cik,
                f["accession"],
            )
            continue

        acc_dashless = f["accession"].replace("-", "")
        raw_url = (
            f"https://www.sec.gov/Archives/edgar/data/{int(filer.cik)}/"
            f"{acc_dashless}/{it_filename}"
        )

        filing = ThirteenFFiling(
            superinvestor_id=filer.id,
            cik=filer.cik,
            filing_date=f["filing_date"],
            period_of_report=f["period"],
            accession_number=f["accession"],
            raw_url=raw_url,
        )
        session.add(filing)
        session.flush()

        for p in positions:
            session.add(
                ThirteenFPosition(
                    filing_id=filing.id,
                    cusip=p.cusip,
                    issuer_name=p.name,
                    value_usd=p.value_usd,
                    shares=p.shares,
                    put_call=p.put_call,
                )
            )

        session.commit()
        new_count += 1
        logger.info(
            "Ingested %s / %s (%d positions)",
            filer.name,
            f["period"].isoformat(),
            len(positions),
        )

    return new_count
