from datetime import UTC, date, datetime
from typing import Any

import requests

from stock_research.config import get_settings


class FinnhubClient:
    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = settings.finnhub_base_url.rstrip("/")
        self.api_key = settings.finnhub_api_key
        self.timeout = settings.request_timeout_seconds

    def stock_candles(
        self, symbol: str, resolution: str, start: date, end: date
    ) -> dict[str, Any]:
        response = requests.get(
            f"{self.base_url}/stock/candle",
            params={
                "symbol": symbol,
                "resolution": resolution,
                "from": int(datetime.combine(start, datetime.min.time(), tzinfo=UTC).timestamp()),
                "to": int(datetime.combine(end, datetime.max.time(), tzinfo=UTC).timestamp()),
            },
            headers={"X-Finnhub-Token": self.api_key},
            timeout=self.timeout,
        )
        if response.status_code == 403:
            raise RuntimeError(
                "Finnhub denied candle access (HTTP 403). The API key is valid, "
                "but this endpoint is not enabled for the current plan or market entitlement."
            )
        response.raise_for_status()
        payload = response.json()
        if payload.get("s") != "ok":
            raise RuntimeError(f"Finnhub returned an unsuccessful candle response: {payload}")
        return payload
