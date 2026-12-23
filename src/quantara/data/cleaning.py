"""Cleaning steps applied between raw download and validation.

Yahoo fills missing sessions with a fabricated flat bar: open = high = low = close =
previous close, volume 0. We never trade on those and never let them look like real
sessions, so they are flagged, and removed entirely on days the market was closed.
"""

from __future__ import annotations

import polars as pl

from quantara.data.calendar import TradingCalendar


def flag_stale_bars(df: pl.DataFrame) -> pl.DataFrame:
    """Add boolean `is_stale`: zero volume and a perfectly flat bar."""
    return df.with_columns(
        (
            (pl.col("volume") == 0)
            & (pl.col("open") == pl.col("high"))
            & (pl.col("high") == pl.col("low"))
            & (pl.col("low") == pl.col("close"))
        ).alias("is_stale")
    )


def drop_stale_non_trading_bars(
    df: pl.DataFrame, calendar: TradingCalendar
) -> tuple[pl.DataFrame, int]:
    """Drop stale bars that fall on days the market was closed. Returns (frame, n_dropped)."""
    if "is_stale" not in df.columns:
        raise ValueError("call flag_stale_bars first")
    closed = ~pl.col("date").is_in(list(calendar.days))
    drop = pl.col("is_stale") & closed
    dropped = int(df.select(drop.sum()).item())
    return df.filter(~drop), dropped
