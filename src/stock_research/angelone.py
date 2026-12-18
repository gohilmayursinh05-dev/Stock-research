"""Angel One SmartAPI client for authentication and historical candle data.

Docs referenced:
- Login flow: https://smartapi.angelbroking.com/docs/User
- Historical candles: https://smartapi.angelbroking.com/docs/Historical
- Instrument master: https://smartapi.angelbroking.com/docs/Instruments
- Rate limits: https://smartapi.angelbroking.com/docs/RateLimit
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pyotp
import requests

from stock_research.config import get_settings

INSTRUMENT_CACHE_PATH = Path(__file__).resolve().parents[2] / "data" / "angel_instruments.json"

# Historical candle interval limits per Angel One docs: max days allowed per single request.
MAX_DAYS_PER_REQUEST: dict[str, int] = {
    "ONE_MINUTE": 30,
    "THREE_MINUTE": 60,
    "FIVE_MINUTE": 100,
    "TEN_MINUTE": 100,
    "FIFTEEN_MINUTE": 200,
    "THIRTY_MINUTE": 200,
    "ONE_HOUR": 400,
    "ONE_DAY": 2000,
}

# Historical candle endpoint is rate limited to 3 requests/second (150/minute, 5000/hour).
MIN_SECONDS_BETWEEN_CANDLE_REQUESTS = 0.35

# Transient network hiccups (dropped connection, empty response body, timeout) are retried
# a few times with backoff before giving up on a chunk.
MAX_CANDLE_REQUEST_RETRIES = 5
RETRY_BACKOFF_SECONDS = 2.0
# Angel One's API gateway rate-limit block ("Access denied because of exceeding
# access rate") persists for tens of seconds, so back off much longer than a
# normal transient-error retry before trying again.
RATE_LIMIT_BACKOFF_SECONDS = 20.0


class AngelOneAuthError(RuntimeError):
    """Raised when login or token refresh fails."""


class AngelOneAPIError(RuntimeError):
    """Raised when an authenticated API call returns an error response."""


@dataclass
class AngelOneSession:
    jwt_token: str
    refresh_token: str
    feed_token: str


class AngelOneClient:
    def __init__(self) -> None:
        settings = get_settings()
        if not all(
            [
                settings.angel_api_key,
                settings.angel_client_code,
                settings.angel_password,
                settings.angel_totp_secret,
            ]
        ):
            raise AngelOneAuthError(
                "Missing Angel One credentials. Set ANGEL_API_KEY, ANGEL_CLIENT_CODE, "
                "ANGEL_PASSWORD, and ANGEL_TOTP_SECRET in .env."
            )
        self.base_url = settings.angel_base_url.rstrip("/")
        self.api_key = settings.angel_api_key
        self.client_code = settings.angel_client_code
        self.password = settings.angel_password
        self.totp_secret = settings.angel_totp_secret
        self.local_ip = settings.angel_local_ip
        self.public_ip = settings.angel_public_ip
        self.mac_address = settings.angel_mac_address
        self.timeout = settings.request_timeout_seconds
        self.instrument_master_url = settings.angel_instrument_master_url
        self._session: AngelOneSession | None = None
        self._instruments: list[dict[str, Any]] | None = None
        self._last_candle_request_at: float = 0.0

    def _common_headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-UserType": "USER",
            "X-SourceID": "WEB",
            "X-ClientLocalIP": self.local_ip,
            "X-ClientPublicIP": self.public_ip,
            "X-MACAddress": self.mac_address,
            "X-PrivateKey": self.api_key,
        }

    def login(self) -> AngelOneSession:
        totp_code = pyotp.TOTP(self.totp_secret).now()
        response = requests.post(
            f"{self.base_url}/rest/auth/angelbroking/user/v1/loginByPassword",
            json={
                "clientcode": self.client_code,
                "password": self.password,
                "totp": totp_code,
            },
            headers=self._common_headers(),
            timeout=self.timeout,
        )
        payload = response.json()
        if response.status_code != 200 or not payload.get("status"):
            raise AngelOneAuthError(f"Angel One login failed: {payload}")
        data = payload["data"]
        self._session = AngelOneSession(
            jwt_token=data["jwtToken"],
            refresh_token=data["refreshToken"],
            feed_token=data["feedToken"],
        )
        return self._session

    def _ensure_session(self) -> AngelOneSession:
        if self._session is None:
            return self.login()
        return self._session

    def _auth_headers(self) -> dict[str, str]:
        session = self._ensure_session()
        headers = self._common_headers()
        headers["Authorization"] = f"Bearer {session.jwt_token}"
        return headers

    def load_instruments(self, force_refresh: bool = False) -> list[dict[str, Any]]:
        """Load the daily instrument master list, cached locally to avoid re-downloading."""
        if self._instruments is not None and not force_refresh:
            return self._instruments
        if INSTRUMENT_CACHE_PATH.exists() and not force_refresh:
            cached_age = time.time() - INSTRUMENT_CACHE_PATH.stat().st_mtime
            if cached_age < 24 * 3600:
                self._instruments = json.loads(INSTRUMENT_CACHE_PATH.read_text(encoding="utf-8"))
                return self._instruments
        response = requests.get(self.instrument_master_url, timeout=60)
        response.raise_for_status()
        instruments = response.json()
        INSTRUMENT_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        INSTRUMENT_CACHE_PATH.write_text(json.dumps(instruments), encoding="utf-8")
        self._instruments = instruments
        return instruments

    def find_symbol_token(self, trading_symbol: str, exchange_segment: str) -> str:
        """Look up the numeric symboltoken required by the historical candle API.

        trading_symbol should match Angel One's format, e.g. "RELIANCE-EQ".
        exchange_segment should match the instrument master's exch_seg field,
        e.g. "NSE" for NSE cash market equities.
        """
        instruments = self.load_instruments()
        for entry in instruments:
            if (
                entry.get("symbol", "").upper() == trading_symbol.upper()
                and entry.get("exch_seg", "").lower() == exchange_segment.lower()
            ):
                return str(entry["token"])
        raise AngelOneAPIError(
            f"Symbol {trading_symbol!r} not found on segment {exchange_segment!r}. "
            "Check the exact trading symbol and segment in the instrument master."
        )

    def _throttle_candle_requests(self) -> None:
        elapsed = time.monotonic() - self._last_candle_request_at
        remaining = MIN_SECONDS_BETWEEN_CANDLE_REQUESTS - elapsed
        if remaining > 0:
            time.sleep(remaining)
        self._last_candle_request_at = time.monotonic()

    def get_candle_data(
        self,
        exchange: str,
        symbol_token: str,
        interval: str,
        from_dt: datetime,
        to_dt: datetime,
    ) -> list[list[Any]]:
        """Fetch one chunk of candle data. Caller must respect MAX_DAYS_PER_REQUEST.

        Retries a few times with backoff on transient network errors (dropped
        connection, timeout, empty/non-JSON body) or rate-limit responses (HTTP
        429/403 from Angel One's API gateway) before raising.
        """
        last_error: Exception | None = None
        for attempt in range(1, MAX_CANDLE_REQUEST_RETRIES + 1):
            self._throttle_candle_requests()
            try:
                response = requests.post(
                    f"{self.base_url}/rest/secure/angelbroking/historical/v1/getCandleData",
                    json={
                        "exchange": exchange,
                        "symboltoken": symbol_token,
                        "interval": interval,
                        "fromdate": from_dt.strftime("%Y-%m-%d %H:%M"),
                        "todate": to_dt.strftime("%Y-%m-%d %H:%M"),
                    },
                    headers=self._auth_headers(),
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_error = exc
                if attempt < MAX_CANDLE_REQUEST_RETRIES:
                    time.sleep(RETRY_BACKOFF_SECONDS * attempt)
                    continue
                raise AngelOneAPIError(
                    f"Angel One candle request failed after {MAX_CANDLE_REQUEST_RETRIES} "
                    f"attempts (likely a network issue): {exc}"
                ) from exc

            if response.status_code in (403, 429):
                # Angel One's API gateway returns a plain-text (non-JSON) body when
                # the request rate limit is exceeded, e.g. "Access denied because
                # of exceeding access rate". This block can persist for tens of
                # seconds, so back off much longer than a normal transient retry.
                last_error = AngelOneAPIError(
                    f"Rate limited by Angel One (HTTP {response.status_code}): {response.text!r}"
                )
                if attempt < MAX_CANDLE_REQUEST_RETRIES:
                    time.sleep(RATE_LIMIT_BACKOFF_SECONDS * attempt)
                    continue
                raise last_error

            try:
                payload = response.json()
            except json.JSONDecodeError as exc:
                last_error = exc
                if attempt < MAX_CANDLE_REQUEST_RETRIES:
                    time.sleep(RETRY_BACKOFF_SECONDS * attempt)
                    continue
                raise AngelOneAPIError(
                    f"Angel One candle request failed after {MAX_CANDLE_REQUEST_RETRIES} "
                    f"attempts (non-JSON response, HTTP {response.status_code}): "
                    f"{response.text!r}"
                ) from exc

            if response.status_code != 200 or not payload.get("status"):
                raise AngelOneAPIError(f"Angel One candle request failed: {payload}")
            return payload.get("data") or []

        # Unreachable: the loop above always returns or raises.
        raise AngelOneAPIError(f"Angel One candle request failed: {last_error}")

    def get_candle_data_range(
        self,
        exchange: str,
        symbol_token: str,
        interval: str,
        start: date,
        end: date,
    ) -> list[list[Any]]:
        """Fetch candles across an arbitrary date range, chunked to respect per-request limits.

        If Angel One repeatedly times out or returns a transient gateway error for a
        large chunk, the chunk is split into smaller date ranges and retried. This
        keeps long intraday backfills moving when the API struggles with older or
        larger historical ranges.
        """
        max_days = MAX_DAYS_PER_REQUEST.get(interval)
        if max_days is None:
            raise ValueError(f"Unknown interval {interval!r}")

        all_candles: list[list[Any]] = []
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(chunk_start + timedelta(days=max_days - 1), end)
            candles = self._get_candle_data_range_adaptive(
                exchange, symbol_token, interval, chunk_start, chunk_end
            )
            all_candles.extend(candles)
            chunk_start = chunk_end + timedelta(days=1)
        return all_candles

    def _get_candle_data_range_adaptive(
        self,
        exchange: str,
        symbol_token: str,
        interval: str,
        start: date,
        end: date,
    ) -> list[list[Any]]:
        from_dt = datetime.combine(start, datetime.min.time()).replace(hour=9, minute=15)
        to_dt = datetime.combine(end, datetime.min.time()).replace(hour=15, minute=30)
        try:
            return self.get_candle_data(exchange, symbol_token, interval, from_dt, to_dt)
        except AngelOneAPIError:
            if start >= end:
                raise
            midpoint = start + (end - start) // 2
            left = self._get_candle_data_range_adaptive(
                exchange, symbol_token, interval, start, midpoint
            )
            right = self._get_candle_data_range_adaptive(
                exchange, symbol_token, interval, midpoint + timedelta(days=1), end
            )
            return left + right
