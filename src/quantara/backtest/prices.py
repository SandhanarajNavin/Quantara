"""Price panel for backtests: one row per (date, symbol) with what a trader could use."""

from __future__ import annotations

from datetime import date

import polars as pl

from quantara.data.store import DataStore

PANEL_COLUMNS = ["date", "symbol", "open", "close", "volume", "tradable"]


def load_price_panel(
    store: DataStore,
    symbols: list[str],
    start: date | None = None,
    end: date | None = None,
    *,
    total_return: bool = False,
) -> pl.DataFrame:
    """Load open/close/volume from the clean store.

    `total_return=False` uses split-adjusted prices and ignores dividends (comparable with a
    price index). `total_return=True` scales open and close by adj_close/close so dividends
    are reinvested, as in a total-return index.

    `tradable` is False on stale placeholder bars and zero-volume bars: nothing can be
    executed on those days, although they still carry a price for valuation.
    """
    df = store.read_ohlcv(symbols, start, end)
    if df.is_empty():
        raise ValueError(f"no data in the clean store for {symbols[:3]}...")
    if total_return:
        factor = pl.col("adj_close") / pl.col("close")
        df = df.with_columns(
            (pl.col("open") * factor).alias("open"), pl.col("adj_close").alias("close")
        )
    return df.select(
        "date",
        "symbol",
        "open",
        "close",
        "volume",
        (~pl.col("is_stale") & (pl.col("volume") > 0)).alias("tradable"),
    ).sort("date", "symbol")
