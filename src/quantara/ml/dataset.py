"""Training table: cross-sectional features and forward-return labels.

Label timing mirrors the backtester. A decision on the close of day t buys at the open of
t+1 and (for horizon h) sells at the open of t+1+h, so the label of row t is
`open[t+1+h] / open[t+1] - 1`. It therefore needs prices up to t+1+h; `purged_train_end`
in `walkforward` keeps training rows whose label window ends before the test period starts.

Features are cross-sectional percentile ranks per date (robust to regime scale) plus a few
raw market-level features of the index, identical for every stock on a date.
"""

from __future__ import annotations

import polars as pl

from quantara.features.technical import FEATURE_COLUMNS, MIN_HISTORY

HORIZON = 21
RANKED = [c for c in FEATURE_COLUMNS if c not in ("history_days",)]
MARKET = ["mkt_ret_63d", "mkt_vol_20d", "mkt_dist_sma_200"]
MODEL_FEATURES = [f"{c}_rk" for c in RANKED] + MARKET


def add_forward_labels(bars: pl.DataFrame, horizon: int = HORIZON) -> pl.DataFrame:
    """Return (symbol, date, fwd_ret, label) where label is the per-date percentile rank of
    fwd_ret among symbols that have one. Null for the last `horizon + 1` rows of a symbol."""
    o = pl.col("open")
    out = (
        bars.sort("symbol", "date")
        .select(
            "symbol",
            "date",
            (o.shift(-(1 + horizon)).over("symbol") / o.shift(-1).over("symbol") - 1).alias(
                "fwd_ret"
            ),
        )
        .with_columns(
            (
                pl.col("fwd_ret").rank("average").over("date")
                / pl.col("fwd_ret").count().over("date")
            ).alias("label")
        )
    )
    return out


def build_dataset(
    features: pl.DataFrame,
    index_features: pl.DataFrame,
    labels: pl.DataFrame,
    min_value: float = 5e7,
) -> pl.DataFrame:
    """One row per eligible (date, symbol) with model features and (maybe null) labels.

    Rows keep null labels for recent dates so the same table serves live scoring; training
    code drops them. Ranks use only same-date information.
    """
    df = features.filter(
        pl.col("tradable")
        & (pl.col("history_days") >= MIN_HISTORY)
        & (pl.col("median_value_20d") >= min_value)
    )
    ranks = [
        (pl.col(c).rank("average").over("date") / pl.col(c).count().over("date")).alias(f"{c}_rk")
        for c in RANKED
    ]
    mkt = index_features.select(
        "date",
        pl.col("ret_63d").alias("mkt_ret_63d"),
        pl.col("vol_20d").alias("mkt_vol_20d"),
        pl.col("dist_sma_200").alias("mkt_dist_sma_200"),
    )
    return (
        df.with_columns(ranks)
        .join(mkt, on="date", how="left")
        .join(labels, on=["symbol", "date"], how="left")
        .select("date", "symbol", *MODEL_FEATURES, "fwd_ret", "label")
        .sort("date", "symbol")
    )
