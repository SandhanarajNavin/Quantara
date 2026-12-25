"""Intraday bar schema, session rules and resampling.

Bars are keyed by `ts`, the bar START time in IST (timezone-naive, stored as IST wall-clock),
matching how brokers label candles: the 09:15 one-minute bar covers 09:15:00-09:15:59. A bar is
only known after it closes, so decisions made on a bar execute no earlier than the next bar.
"""

from __future__ import annotations

from datetime import time

import polars as pl

SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)  # bars must START before this

INTRADAY_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "symbol": pl.String,
    "ts": pl.Datetime("us"),
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Int64,
}

INTERVAL_MINUTES = {"1m": 1, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "1h": 60}


def empty_intraday() -> pl.DataFrame:
    return pl.DataFrame(schema=INTRADAY_SCHEMA)


def in_session(ts: pl.Expr) -> pl.Expr:
    t = ts.dt.time()
    return (t >= SESSION_OPEN) & (t < SESSION_CLOSE)


def filter_session(df: pl.DataFrame) -> pl.DataFrame:
    """Drop bars outside the 09:15-15:30 cash session (pre-open auction prints, junk rows)."""
    return df.filter(in_session(pl.col("ts")))


def resample(df: pl.DataFrame, minutes: int) -> pl.DataFrame:
    """Aggregate finer bars into `minutes`-minute bars anchored at 09:15 each day.

    Anchoring at the session open gives 10-minute bars 09:15, 09:25, ... and hourly bars
    09:15, 10:15, ... (the last hourly bar is the 30-minute one starting 15:15). A bucket is
    emitted only if it holds at least one source bar; volume is summed.
    """
    if minutes < 1:
        raise ValueError("minutes must be >= 1")
    open_minute = SESSION_OPEN.hour * 60 + SESSION_OPEN.minute
    ts = pl.col("ts")
    minute_of_day = ts.dt.hour().cast(pl.Int32) * 60 + ts.dt.minute().cast(pl.Int32)
    bucket = (minute_of_day - open_minute) // minutes * minutes + open_minute
    base = ts.dt.truncate("1d")
    out = (
        filter_session(df)
        .sort("symbol", "ts")
        .with_columns((base + pl.duration(minutes=bucket)).alias("bucket"))
        .group_by("symbol", "bucket", maintain_order=True)
        .agg(
            pl.col("open").first(),
            pl.col("high").max(),
            pl.col("low").min(),
            pl.col("close").last(),
            pl.col("volume").sum(),
        )
        .rename({"bucket": "ts"})
        .select(list(INTRADAY_SCHEMA))
    )
    return out.cast(INTRADAY_SCHEMA).sort("symbol", "ts")  # type: ignore[arg-type]


def validate_intraday(df: pl.DataFrame) -> list[str]:
    """Return a list of problems (empty = clean): OHLC consistency, duplicates, order."""
    problems: list[str] = []
    if df.is_empty():
        return ["no rows"]
    if df.select(pl.struct("symbol", "ts").is_duplicated().any()).item():
        problems.append("duplicate (symbol, ts) rows")
    bad = df.filter(
        (pl.col("high") < pl.max_horizontal("open", "close", "low"))
        | (pl.col("low") > pl.min_horizontal("open", "close", "high"))
        | (pl.col("low") <= 0)
    )
    if bad.height:
        problems.append(f"{bad.height} bars with inconsistent or non-positive OHLC")
    outside = df.filter(~in_session(pl.col("ts")))
    if outside.height:
        problems.append(f"{outside.height} bars outside the 09:15-15:30 session")
    if df.filter(pl.col("volume") < 0).height:
        problems.append("negative volume")
    return problems
