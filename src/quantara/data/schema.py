"""Canonical column layout for daily OHLCV tables."""

from __future__ import annotations

import polars as pl

OHLCV_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "symbol": pl.String,
    "date": pl.Date,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,  # split/bonus-adjusted, NOT dividend-adjusted
    "adj_close": pl.Float64,  # split- and dividend-adjusted (total return)
    "volume": pl.Int64,
    "dividends": pl.Float64,
    "splits": pl.Float64,  # split ratio on the ex-date, 0 otherwise (bonus issues appear here)
}


def empty_ohlcv() -> pl.DataFrame:
    return pl.DataFrame(schema=OHLCV_SCHEMA)
