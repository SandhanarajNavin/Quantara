"""Zerodha Kite Connect historical candles (needs the user's own paid API subscription).

Credentials come from the environment (QUANTARA_KITE_API_KEY, QUANTARA_KITE_ACCESS_TOKEN) and
are never stored in code. The access token expires every day and must be refreshed by the
user's own login flow. This module only READS market data; it has no order calls.

NOTE: `parse_candles` is unit-tested. The HTTP calls follow Kite's documented v3 API but have
NOT been run against the live service yet (no credentials in this environment), so expect to
adjust details on first real use.
"""

from __future__ import annotations

import csv
import io
import time
from datetime import date, datetime, timedelta

import polars as pl
import requests

from quantara.intraday.bars import INTRADAY_SCHEMA, empty_intraday, filter_session

BASE_URL = "https://api.kite.trade"
# Kite interval name -> max days of data per request (documented limits)
KITE_INTERVALS = {
    "1m": ("minute", 60),
    "5m": ("5minute", 100),
    "10m": ("10minute", 100),
    "15m": ("15minute", 200),
    "30m": ("30minute", 200),
    "1h": ("60minute", 400),
}


def parse_candles(candles: list[list], symbol: str) -> pl.DataFrame:
    """Kite candle rows [iso_ts, o, h, l, c, v] -> canonical intraday schema (IST wall-clock)."""
    if not candles:
        return empty_intraday()
    ts = [datetime.fromisoformat(c[0]).replace(tzinfo=None) for c in candles]
    df = pl.DataFrame(
        {
            "symbol": [symbol] * len(ts),
            "ts": ts,
            "open": [float(c[1]) for c in candles],
            "high": [float(c[2]) for c in candles],
            "low": [float(c[3]) for c in candles],
            "close": [float(c[4]) for c in candles],
            "volume": [int(c[5]) for c in candles],
        }
    ).with_columns(pl.col("ts").cast(pl.Datetime("us")))
    return filter_session(df.cast(INTRADAY_SCHEMA)).sort("ts")  # type: ignore[arg-type]


class KiteHistorical:
    def __init__(self, api_key: str, access_token: str, session: requests.Session | None = None):
        self._http = session or requests.Session()
        self._http.headers.update(
            {"X-Kite-Version": "3", "Authorization": f"token {api_key}:{access_token}"}
        )
        self._tokens: dict[str, int] | None = None

    def instrument_tokens(self) -> dict[str, int]:
        if self._tokens is None:
            resp = self._http.get(f"{BASE_URL}/instruments/NSE", timeout=60)
            resp.raise_for_status()
            rows = csv.DictReader(io.StringIO(resp.text))
            self._tokens = {
                r["tradingsymbol"]: int(r["instrument_token"])
                for r in rows
                if r["exchange"] == "NSE" and r["segment"] == "NSE"
            }
        return self._tokens

    def fetch(self, symbol: str, interval: str, start: date, end: date) -> pl.DataFrame:
        name, max_days = KITE_INTERVALS[interval]
        token = self.instrument_tokens()[symbol]
        frames: list[pl.DataFrame] = []
        cursor = start
        while cursor <= end:
            stop = min(cursor + timedelta(days=max_days - 1), end)
            params = {
                "from": f"{cursor} 09:15:00",
                "to": f"{stop} 15:30:00",
                "continuous": 0,
                "oi": 0,
            }
            resp = self._http.get(
                f"{BASE_URL}/instruments/historical/{token}/{name}", params=params, timeout=60
            )
            resp.raise_for_status()
            frames.append(parse_candles(resp.json()["data"]["candles"], symbol))
            cursor = stop + timedelta(days=1)
            time.sleep(0.4)  # stay under Kite's ~3 requests/second historical limit
        return pl.concat(frames).unique(["symbol", "ts"]).sort("ts") if frames else empty_intraday()
