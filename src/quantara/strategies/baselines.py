"""Rule-based baseline strategies. They turn features into target weights.

Each function returns a targets table (date, symbol, weight) for `run_backtest`: the weights
wanted after the close of `date`, executed at the next open. Long-only, weights sum to <= 1,
the remainder stays in cash. These are baselines to beat, not claims of an edge.
"""

from __future__ import annotations

import polars as pl

from quantara.features.technical import MIN_HISTORY

TARGET_SCHEMA: pl.Schema = pl.Schema({"date": pl.Date, "symbol": pl.String, "weight": pl.Float64})


def month_end_dates(dates: pl.Series) -> list:
    """Last trading day of each calendar month present in `dates`."""
    df = pl.DataFrame({"date": dates.unique().sort()})
    return (
        df.group_by(pl.col("date").dt.year().alias("y"), pl.col("date").dt.month().alias("m"))
        .agg(pl.col("date").max())
        .sort("date")["date"]
        .to_list()
    )


def _eligible(features: pl.DataFrame, min_value: float) -> pl.DataFrame:
    """Rows a strategy may hold: enough history, tradable, liquid enough."""
    return features.filter(
        pl.col("tradable")
        & (pl.col("history_days") >= MIN_HISTORY)
        & (pl.col("median_value_20d") >= min_value)
    )


def _equal_weight(picks: pl.DataFrame, weight_each: float) -> pl.DataFrame:
    return picks.select("date", "symbol", pl.lit(weight_each).alias("weight")).cast(TARGET_SCHEMA)


def _on_dates(df: pl.DataFrame, dates: list) -> pl.DataFrame:
    return df.filter(pl.col("date").is_in(dates))


def market_regime_on(index_features: pl.DataFrame) -> pl.DataFrame:
    """date -> True when the index closes above its 200-day average (risk-on)."""
    return index_features.select(
        "date", (pl.col("dist_sma_200") > 0).fill_null(False).alias("risk_on")
    )


def momentum_topn(
    features: pl.DataFrame,
    rebalance_dates: list,
    n: int = 10,
    min_value: float = 5e7,
    regime: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Hold the `n` strongest 12-1 momentum stocks, equal weight, rebalanced on given dates.

    With `regime`, go to cash on dates where the index is below its 200-day average.
    """
    df = _on_dates(_eligible(features, min_value), rebalance_dates).drop_nulls("mom_12_1")
    if regime is not None:
        df = df.join(regime, on="date", how="left").filter(pl.col("risk_on").fill_null(False))
    picks = df.filter(pl.col("mom_12_1").rank("ordinal", descending=True).over("date") <= n)
    return _equal_weight(picks, 1.0 / n)


def low_volatility_topn(
    features: pl.DataFrame, rebalance_dates: list, n: int = 10, min_value: float = 5e7
) -> pl.DataFrame:
    """Hold the `n` calmest stocks by 60-day volatility, equal weight."""
    df = _on_dates(_eligible(features, min_value), rebalance_dates).drop_nulls("vol_60d")
    picks = df.filter(pl.col("vol_60d").rank("ordinal").over("date") <= n)
    return _equal_weight(picks, 1.0 / n)


def trend_following(
    features: pl.DataFrame,
    rebalance_dates: list,
    max_positions: int = 20,
    min_value: float = 5e7,
) -> pl.DataFrame:
    """Hold every stock above its 200-day average at 1/max_positions each, rest in cash.

    If more than `max_positions` qualify, keep the strongest by 12-1 momentum.
    """
    df = _on_dates(_eligible(features, min_value), rebalance_dates).drop_nulls(
        ["dist_sma_200", "mom_12_1"]
    )
    df = df.filter(pl.col("dist_sma_200") > 0)
    picks = df.filter(
        pl.col("mom_12_1").rank("ordinal", descending=True).over("date") <= max_positions
    )
    return _equal_weight(picks, 1.0 / max_positions)


def equal_weight_universe(
    features: pl.DataFrame, rebalance_dates: list, min_value: float = 5e7
) -> pl.DataFrame:
    """Control: every eligible stock, equal weight. Shares the universe's survivorship bias,
    so a strategy only shows value if it beats this, not just the index."""
    picks = _on_dates(_eligible(features, min_value), rebalance_dates)
    weight = 1.0 / pl.len().over("date")
    return picks.select("date", "symbol", weight.alias("weight")).cast(TARGET_SCHEMA)


def score_topn(scores: pl.DataFrame, rebalance_dates: list, n: int = 10) -> pl.DataFrame:
    """Hold the `n` highest model scores on each rebalance date, equal weight.

    `scores` must be out-of-sample (see ml.walkforward); the model never sees these dates.
    """
    df = _on_dates(scores, rebalance_dates)
    picks = df.filter(pl.col("score").rank("ordinal", descending=True).over("date") <= n)
    return _equal_weight(picks, 1.0 / n)
