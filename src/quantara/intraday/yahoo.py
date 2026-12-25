"""Intraday bars from Yahoo Finance.

Yahoo only serves a short window of fine bars: 1m for about the last 7 days, 5m/15m/30m for
about 60 days, 1h for about 730 days. That is enough to exercise the pipeline and to measure
typical bar sizes against costs, NOT enough to validate a strategy. Use the Kite source for
real history.
"""

from __future__ import annotations

from typing import Any

import polars as pl

from quantara.intraday.bars import INTRADAY_SCHEMA, empty_intraday, filter_session

YAHOO_MAX_DAYS = {"1m": 7, "5m": 60, "15m": 60, "30m": 60, "1h": 730}


def normalize_yahoo_intraday(raw: Any, symbol: str) -> pl.DataFrame:
    """yfinance history() frame -> canonical intraday schema, bar-start IST wall-clock."""
    if raw is None or len(raw) == 0:
        return empty_intraday()
    index = raw.index
    if getattr(index, "tz", None) is not None:
        index = index.tz_convert("Asia/Kolkata").tz_localize(None)
    df = pl.DataFrame(
        {
            "symbol": [symbol] * len(index),
            "ts": index.values,
            "open": raw["Open"].to_numpy(),
            "high": raw["High"].to_numpy(),
            "low": raw["Low"].to_numpy(),
            "close": raw["Close"].to_numpy(),
            "volume": raw["Volume"].to_numpy(),
        }
    ).with_columns(pl.col(pl.Float64).fill_nan(None))
    df = df.drop_nulls(["open", "high", "low", "close"]).with_columns(
        pl.col("volume").fill_null(0).cast(pl.Int64), pl.col("ts").cast(pl.Datetime("us"))
    )
    return filter_session(df.select(list(INTRADAY_SCHEMA)).cast(INTRADAY_SCHEMA)).sort("ts")  # type: ignore[arg-type]


def fetch_intraday(yahoo_symbol: str, symbol: str, interval: str, days: int) -> pl.DataFrame:
    import yfinance as yf

    limit = YAHOO_MAX_DAYS.get(interval)
    if limit is None:
        raise ValueError(f"Yahoo does not serve interval {interval!r}")
    days = min(days, limit - 1)
    raw = yf.Ticker(yahoo_symbol).history(
        period=f"{days}d", interval=interval, auto_adjust=False, actions=False
    )
    return normalize_yahoo_intraday(raw, symbol)
