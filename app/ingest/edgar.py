"""SEC EDGAR client: rate-limited, caching, proper User-Agent.

SEC rules:
  - Max 10 requests/second per IP.
  - User-Agent must include a contact email.
  - Filings at www.sec.gov, structured data at data.sec.gov.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import date
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

BASE_DATA = "https://data.sec.gov"
BASE_ARCHIVES = "https://www.sec.gov/Archives"


class EdgarClient:
    def __init__(
        self,
        user_agent: str,
        cache_dir: Path | str = ".cache/edgar",
        min_interval: float = 0.12,
    ) -> None:
        if "@" not in user_agent:
            raise ValueError(
                "EDGAR User-Agent must include a contact email. "
                "Set EDGAR_USER_AGENT in .env."
            )
        self._client = httpx.Client(
            headers={
                "User-Agent": user_agent,
                "Accept-Encoding": "gzip, deflate",
            },
            timeout=30.0,
            follow_redirects=True,
        )
        self._cache_dir = Path(cache_dir)
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._min_interval = min_interval
        self._last_request = 0.0

    def close(self) -> None:
        self._client.close()

    def _rate_limit(self) -> None:
        now = time.monotonic()
        delta = now - self._last_request
        if delta < self._min_interval:
            time.sleep(self._min_interval - delta)
        self._last_request = time.monotonic()

    def _cache_path(self, url: str) -> Path:
        h = hashlib.sha256(url.encode()).hexdigest()[:20]
        return self._cache_dir / f"{h}.bin"

    def get(self, url: str, *, cache: bool = True) -> bytes:
        """Fetch a URL with rate limiting and optional disk cache."""
        if cache:
            p = self._cache_path(url)
            if p.exists():
                return p.read_bytes()

        self._rate_limit()
        logger.debug("GET %s", url)
        resp = self._client.get(url)
        resp.raise_for_status()
        body = resp.content

        if cache:
            self._cache_path(url).write_bytes(body)
        return body

    def get_json(self, url: str, *, cache: bool = True) -> dict:
        return json.loads(self.get(url, cache=cache))

    def submissions(self, cik: str) -> dict:
        """Full submissions metadata for a filer (do not cache — it changes)."""
        cik10 = cik.zfill(10)
        return self.get_json(f"{BASE_DATA}/submissions/CIK{cik10}.json", cache=False)

    def filing_index(self, cik: str, accession_number: str) -> dict:
        """List files contained in a specific filing."""
        acc = accession_number.replace("-", "")
        cik_int = int(cik)
        url = f"{BASE_ARCHIVES}/edgar/data/{cik_int}/{acc}/index.json"
        return self.get_json(url)

    def filing_file(self, cik: str, accession_number: str, filename: str) -> bytes:
        acc = accession_number.replace("-", "")
        cik_int = int(cik)
        url = f"{BASE_ARCHIVES}/edgar/data/{cik_int}/{acc}/{filename}"
        return self.get(url)

    def daily_master_index(self, day: date) -> bytes | None:
        """Fetch the daily master index for `day`. Returns None on 404 (weekend/holiday)."""
        quarter = (day.month - 1) // 3 + 1
        yyyymmdd = day.strftime("%Y%m%d")
        url = (
            f"{BASE_ARCHIVES}/edgar/daily-index/{day.year}/QTR{quarter}/"
            f"master.{yyyymmdd}.idx"
        )
        self._rate_limit()
        resp = self._client.get(url)
        # 403 is what SEC returns for not-yet-published days (today before EOD).
        if resp.status_code in (403, 404):
            return None
        resp.raise_for_status()
        return resp.content
