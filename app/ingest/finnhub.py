"""Finnhub REST client — rate-limited, minimal surface area.

Free tier limit is 60 req/min; default interval of 1.1s leaves a small margin.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

BASE_URL = "https://finnhub.io/api/v1"


class FinnhubClient:
    def __init__(self, api_key: str, min_interval: float = 1.1) -> None:
        if not api_key:
            raise ValueError("FINNHUB_API_KEY not set")
        self._client = httpx.Client(timeout=30.0)
        self._key = api_key
        self._min_interval = min_interval
        self._last_request = 0.0

    def close(self) -> None:
        self._client.close()

    def _rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request = time.monotonic()

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        self._rate_limit()
        params = {**params, "token": self._key}
        resp = self._client.get(f"{BASE_URL}{path}", params=params)
        # 429 = rate limited; back off and retry once.
        if resp.status_code == 429:
            logger.warning("Finnhub 429; backing off 5s and retrying")
            time.sleep(5.0)
            resp = self._client.get(f"{BASE_URL}{path}", params=params)
        resp.raise_for_status()
        return resp.json()

    def company_news(
        self, symbol: str, from_date: str, to_date: str
    ) -> list[dict[str, Any]]:
        """Finnhub company-news endpoint. Dates are 'YYYY-MM-DD' strings."""
        return self._get(
            "/company-news",
            {"symbol": symbol, "from": from_date, "to": to_date},
        )

    def earnings_surprise(self, symbol: str) -> list[dict[str, Any]]:
        """Historical actual-vs-estimate EPS. Newest first, ~4 quarters typical."""
        return self._get("/stock/earnings", {"symbol": symbol})
