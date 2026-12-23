"""Corporate-action helpers.

Yahoo already returns `close` adjusted for splits and bonus issues, and `adj_close`
adjusted for dividends as well. We keep both, add the ratio between them, and expose the
action events so they can be audited and so extreme-return checks can explain jumps.
"""

from __future__ import annotations

import polars as pl


def add_adj_factor(df: pl.DataFrame) -> pl.DataFrame:
    """Add `adj_factor` = adj_close / close (1.0 means no dividend adjustment yet applied)."""
    return df.with_columns((pl.col("adj_close") / pl.col("close")).alias("adj_factor"))


def split_events(df: pl.DataFrame) -> pl.DataFrame:
    """Rows where a split or bonus issue took effect."""
    return df.filter(pl.col("splits") > 0).select("symbol", "date", "splits")


def dividend_events(df: pl.DataFrame) -> pl.DataFrame:
    return df.filter(pl.col("dividends") > 0).select("symbol", "date", "dividends")
