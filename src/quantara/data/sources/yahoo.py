"""Daily OHLCV from Yahoo Finance (unofficial API, so everything is validated downstream)."""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

import polars as pl

from quantara.data.schema import OHLCV_SCHEMA, empty_ohlcv

log = logging.getLogger(__name__)

_COLUMN_MAP = {
    "Open": "open",
    "High": "high",
    "Low": "low",
    "Close": "close",
    "Adj Close": "adj_close",
    "Volume": "volume",
    "Dividends": "dividends",
    "Stock Splits": "splits",
}


def normalize_yahoo_frame(raw: Any, symbol: str) -> pl.DataFrame:
    """Convert a yfinance history() DataFrame into the canonical OHLCV schema.

    Dates are the exchange-local (IST) calendar date of each bar. Rows with a missing
    close are dropped.
    """
    if raw is None or len(raw) == 0:
        return empty_ohlcv()

    index = raw.index
    if getattr(index, "tz", None) is not None:
        index = index.tz_localize(None)
    dates = list(index.normalize().date)

    data: dict[str, Any] = {"symbol": [symbol] * len(dates), "date": dates}
    for source, target in _COLUMN_MAP.items():
        if source in raw.columns:
            data[target] = raw[source].to_numpy()
        elif target in ("dividends", "splits"):
            data[target] = [0.0] * len(dates)
        else:
            raise ValueError(f"Yahoo frame for {symbol} is missing column {source!r}")

    df = pl.DataFrame(data).with_columns(
        pl.col("date").cast(pl.Date),
        # pandas NaN arrives as float NaN, not null: normalize before filling or casting
        pl.col(pl.Float64).fill_nan(None),
    )
    df = df.with_columns(
        pl.col("volume").fill_null(0).cast(pl.Int64),
        pl.col("dividends").fill_null(0.0).cast(pl.Float64),
        pl.col("splits").fill_null(0.0).cast(pl.Float64),
    )
    df = df.drop_nulls(subset=["close"]).select(list(OHLCV_SCHEMA))
    return df.cast(OHLCV_SCHEMA).sort("date")  # type: ignore[arg-type]


def fetch_daily(
    yahoo_symbol: str,
    symbol: str,
    start: date,
    end: date | None = None,
    *,
    retries: int = 3,
    backoff_seconds: float = 2.0,
) -> pl.DataFrame:
    """Download daily bars for one instrument, retrying on transient failures."""
    import yfinance as yf

    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            raw = yf.Ticker(yahoo_symbol).history(
                start=start.isoformat(),
                end=end.isoformat() if end else None,
                auto_adjust=False,
                actions=True,
            )
            frame = normalize_yahoo_frame(raw, symbol)
            if not frame.is_empty():
                return frame
            # yfinance reports many failures (rate limits, timeouts) as an empty frame
            # instead of raising, so an empty result is retried like an error.
            last_error = RuntimeError("empty result")
            log.warning("fetch %s returned no rows (attempt %d/%d)", yahoo_symbol, attempt, retries)
        except Exception as exc:  # network and parsing errors are all retryable here
            last_error = exc
            log.warning("fetch %s failed (attempt %d/%d): %s", yahoo_symbol, attempt, retries, exc)
        if attempt < retries:
            time.sleep(backoff_seconds * attempt)
    if isinstance(last_error, RuntimeError) and str(last_error) == "empty result":
        return empty_ohlcv()  # persistently empty: let validation report no_data
    raise RuntimeError(f"could not fetch {yahoo_symbol}: {last_error}") from last_error
