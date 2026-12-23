"""Point-in-time technical features from daily bars.

Every feature in row (symbol, date) is computed from bars up to and including that date's
close, never later. A decision taken on that close executes at the next open (see backtest).
`tests/unit/test_features.py` enforces this by recomputing on truncated data.
"""

from __future__ import annotations

import polars as pl

FEATURE_COLUMNS = [
    "ret_1d",
    "ret_21d",
    "ret_63d",
    "mom_12_1",
    "vol_20d",
    "vol_60d",
    "sma_50",
    "sma_200",
    "dist_sma_200",
    "dist_high_252",
    "rsi_2",
    "rsi_14",
    "atr_14_pct",
    "median_value_20d",
    "history_days",
]

# Rows needed before the slowest feature (mom_12_1 uses close 252 days back) is defined.
MIN_HISTORY = 253


def _rsi(period: int) -> pl.Expr:
    """Wilder RSI per symbol; exponential smoothing with alpha=1/period."""
    delta = pl.col("close").diff().over("symbol")
    gain = delta.clip(lower_bound=0).ewm_mean(alpha=1 / period, adjust=False, min_samples=period)
    loss = (-delta).clip(lower_bound=0).ewm_mean(alpha=1 / period, adjust=False, min_samples=period)
    return (100 - 100 / (1 + gain / loss)).over("symbol")


def compute_features(bars: pl.DataFrame) -> pl.DataFrame:
    """Add features to OHLCV bars (needs symbol, date, high, low, close, volume).

    Returns date, symbol, close, tradable and the FEATURE_COLUMNS. Null where history is short.
    Stale placeholder bars (is_stale) and zero-volume days are flagged `tradable=False`.
    """
    df = bars.sort("symbol", "date")
    c = pl.col("close")
    ret1 = (c / c.shift(1) - 1).over("symbol")
    prev_close = c.shift(1).over("symbol")
    true_range = pl.max_horizontal(
        pl.col("high") - pl.col("low"),
        (pl.col("high") - prev_close).abs(),
        (pl.col("low") - prev_close).abs(),
    )
    out = df.with_columns(
        ret1.alias("ret_1d"),
        (c / c.shift(21) - 1).over("symbol").alias("ret_21d"),
        (c / c.shift(63) - 1).over("symbol").alias("ret_63d"),
        # classic 12-1 momentum: skip the most recent month, which tends to mean-revert
        (c.shift(21) / c.shift(252) - 1).over("symbol").alias("mom_12_1"),
        c.rolling_mean(50).over("symbol").alias("sma_50"),
        c.rolling_mean(200).over("symbol").alias("sma_200"),
        (c / c.rolling_max(252).over("symbol") - 1).alias("dist_high_252"),
        _rsi(2).alias("rsi_2"),
        _rsi(14).alias("rsi_14"),
        (true_range.rolling_mean(14).over("symbol") / c).alias("atr_14_pct"),
        (c * pl.col("volume")).rolling_median(20).over("symbol").alias("median_value_20d"),
        pl.int_range(pl.len()).over("symbol").add(1).alias("history_days"),
    ).with_columns(
        ret1.rolling_std(20).over("symbol").mul(252**0.5).alias("vol_20d"),
        ret1.rolling_std(60).over("symbol").mul(252**0.5).alias("vol_60d"),
        (c / pl.col("sma_200") - 1).alias("dist_sma_200"),
    )
    tradable = pl.col("volume") > 0
    if "is_stale" in out.columns:
        tradable = tradable & ~pl.col("is_stale")
    return out.select("date", "symbol", "close", tradable.alias("tradable"), *FEATURE_COLUMNS)
