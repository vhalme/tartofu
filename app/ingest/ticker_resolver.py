"""Resolve issuer names to tickers using SEC's company_tickers.json.

CUSIPs aren't in the SEC's free data, so we match by normalized issuer name.
Good enough for US-listed common stocks; silently misses private companies
and obscure share classes.
"""
from __future__ import annotations

import logging
import re
from functools import cache

from app.config import settings
from app.ingest.edgar import EdgarClient

logger = logging.getLogger(__name__)

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"

# Corporate suffixes to strip before matching. Order matters: longer multi-word
# tokens first so we don't partially strip.
_SUFFIX_TOKENS = [
    "HOLDINGS INC",
    "HOLDINGS CORP",
    "HLDGS INC",
    "HLDGS CORP",
    "HLDG INC",
    "HLDG CORP",
    "INCORPORATED",
    "CORPORATION",
    "LIMITED",
    "HOLDINGS",
    "HLDGS",
    "HLDG",
    "COMPANY",
    "GROUP",
    "TRUST",
    "LLC",
    "INC",
    "CORP",
    "LTD",
    "LP",
    "CO",
    "PLC",
    "AG",
    "S A",
    "SA",
    "NV",
    "SE",
]


def _normalize(name: str) -> str:
    """Normalize an issuer name for matching.

    Upper-case, strip punctuation, drop corporate suffixes and the
    trailing `/STATE/` annotations SEC uses (e.g. 'MOODYS CORP /DE/').
    """
    n = name.upper()
    # Drop SEC's /ST/ or /DE/ annotations.
    n = re.sub(r"/[A-Z]{2}/", " ", n)
    # Replace punctuation with space.
    n = re.sub(r"[.,'\"/&()]", " ", n)
    # Collapse whitespace.
    n = re.sub(r"\s+", " ", n).strip()

    # Strip trailing corporate suffixes, possibly multiple (e.g. "HOLDINGS INC").
    changed = True
    while changed:
        changed = False
        for suf in _SUFFIX_TOKENS:
            if n.endswith(" " + suf):
                n = n[: -len(suf) - 1].rstrip()
                changed = True
                break
            if n == suf:
                return ""
    return n


@cache
def _load_table() -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]]]:
    """Returns (by_name, by_cik) mappings.

    by_name: normalized_name -> (ticker, cik_10)
    by_cik:  cik_int_str    -> (ticker, name)
    """
    client = EdgarClient(user_agent=settings.edgar_user_agent)
    try:
        data = client.get_json(SEC_TICKERS_URL)
    finally:
        client.close()

    by_name: dict[str, tuple[str, str]] = {}
    by_cik: dict[str, tuple[str, str]] = {}
    for row in data.values():
        ticker = row.get("ticker")
        cik = str(row.get("cik_str", ""))
        title = row.get("title", "")
        if not ticker or not cik or not title:
            continue
        cik10 = cik.zfill(10)
        norm = _normalize(title)
        if norm:
            # First writer wins (file ordered by popularity — NVDA/GOOGL/AAPL
            # come before obscure shells with colliding normalized names).
            by_name.setdefault(norm, (ticker, cik10))
        by_cik[cik] = (ticker, title)

    logger.info(
        "ticker-resolver: %d tickers loaded (%d unique normalized names)",
        len(by_cik),
        len(by_name),
    )
    return by_name, by_cik


def resolve_by_name(issuer_name: str) -> tuple[str, str] | None:
    """Return (ticker, cik_10) for a given issuer name, or None."""
    if not issuer_name:
        return None
    by_name, _ = _load_table()
    return by_name.get(_normalize(issuer_name))


def resolve_by_cik(cik: str) -> tuple[str, str] | None:
    """Return (ticker, title) for a CIK (as int-string or zero-padded), or None."""
    if not cik:
        return None
    _, by_cik = _load_table()
    return by_cik.get(str(int(cik)))
