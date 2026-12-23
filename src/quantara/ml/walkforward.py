"""Purged expanding-window walk-forward training and out-of-sample scoring.

For each test year the model is fit only on rows whose label window ended before the test
year began (an embargo of `horizon + 1` trading days), then scores that year. Nothing from the
test period, or from labels that overlap it, reaches training. Models are retrained once per
test year with fixed hyperparameters chosen in advance.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Protocol, cast

import numpy as np
import polars as pl

from quantara.ml.dataset import HORIZON, MODEL_FEATURES


class Regressor(Protocol):
    def fit(self, x: np.ndarray, y: np.ndarray) -> object: ...
    def predict(self, x: np.ndarray) -> np.ndarray: ...


def lightgbm_model(seed: int = 7) -> Regressor:
    import lightgbm as lgb

    return cast(
        Regressor,
        lgb.LGBMRegressor(
            n_estimators=200,
            learning_rate=0.03,
            num_leaves=15,
            min_child_samples=200,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.7,
            reg_lambda=5.0,
            random_state=seed,
            n_jobs=2,
            verbose=-1,
        ),
    )


def catboost_model(seed: int = 7) -> Regressor:
    from catboost import CatBoostRegressor

    return cast(
        Regressor,
        CatBoostRegressor(
            iterations=300,
            depth=4,
            learning_rate=0.05,
            l2_leaf_reg=5.0,
            random_seed=seed,
            thread_count=2,
            verbose=False,
            allow_writing_files=False,
        ),
    )


def purged_train_end(
    all_dates: list[date], test_start: date, horizon: int = HORIZON
) -> date | None:
    """Latest decision date allowed in training for a test period starting at `test_start`.

    A row at index i has a label that uses prices through index i + 1 + horizon, so it must
    satisfy i + 1 + horizon < index(test_start). Returns None if there is no such date.
    """
    idx = next((i for i, d in enumerate(all_dates) if d >= test_start), None)
    if idx is None:
        return None
    last = idx - horizon - 2
    return all_dates[last] if last >= 0 else None


def walk_forward_scores(
    data: pl.DataFrame,
    make_model: Callable[[], Regressor],
    first_test_year: int,
    last_test_year: int,
    horizon: int = HORIZON,
    min_train_rows: int = 5000,
) -> pl.DataFrame:
    """Out-of-sample scores (date, symbol, score) for each year in the range."""
    all_dates = sorted(data["date"].unique().to_list())
    parts: list[pl.DataFrame] = []
    for year in range(first_test_year, last_test_year + 1):
        test_start = date(year, 1, 1)
        end = purged_train_end(all_dates, test_start, horizon)
        if end is None:
            continue
        train = data.filter((pl.col("date") <= end) & pl.col("label").is_not_null())
        test = data.filter((pl.col("date") >= test_start) & (pl.col("date") <= date(year, 12, 31)))
        if train.height < min_train_rows or test.is_empty():
            continue
        model = make_model()
        model.fit(train.select(MODEL_FEATURES).to_numpy(), train["label"].to_numpy())
        pred = model.predict(test.select(MODEL_FEATURES).to_numpy())
        parts.append(test.select("date", "symbol").with_columns(pl.Series("score", pred)))
    if not parts:
        return pl.DataFrame(schema={"date": pl.Date, "symbol": pl.String, "score": pl.Float64})
    return pl.concat(parts).sort("date", "symbol")


def rank_ic(scores: pl.DataFrame, data: pl.DataFrame) -> pl.DataFrame:
    """Per-date Spearman correlation of score with realised forward return."""
    j = scores.join(data.select("date", "symbol", "fwd_ret"), on=["date", "symbol"]).drop_nulls()
    return (
        j.group_by("date")
        .agg(pl.corr("score", "fwd_ret", method="spearman").alias("ic"), pl.len().alias("n"))
        .filter(pl.col("n") >= 10)
        .sort("date")
    )
