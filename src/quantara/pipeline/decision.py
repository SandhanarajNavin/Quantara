"""Turn the latest data into target weights: point-in-time universe, LightGBM, top N.

Training uses only rows whose 21-day label window ended before `asof` (purged), so a decision
on `asof` never sees information from after it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import polars as pl

from quantara.data.membership import load_spells, point_in_time
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK
from quantara.features.technical import compute_features
from quantara.ml.dataset import HORIZON, MODEL_FEATURES, add_forward_labels, build_dataset
from quantara.ml.walkforward import Regressor, lightgbm_model, purged_train_end


@dataclass(frozen=True)
class Decision:
    asof: date
    targets: dict[str, float]
    scores: dict[str, float]
    n_train_rows: int
    n_candidates: int


def compute_targets(
    store: DataStore,
    asof: date,
    n: int = 10,
    model_factory=lightgbm_model,
    min_train_rows: int = 5000,
) -> Decision:
    symbols = [s for s in store.symbols() if s != BENCHMARK.symbol]
    bars = store.read_ohlcv([*symbols, BENCHMARK.symbol], end=asof)
    feats_all = compute_features(bars)
    index_feats = feats_all.filter(pl.col("symbol") == BENCHMARK.symbol)
    feats = point_in_time(feats_all.filter(pl.col("symbol") != BENCHMARK.symbol), load_spells())
    stocks = bars.filter(pl.col("symbol") != BENCHMARK.symbol)
    data = build_dataset(feats, index_feats, add_forward_labels(stocks))

    all_dates = sorted(data["date"].unique().to_list())
    if asof not in all_dates:
        raise ValueError(f"no eligible rows on {asof}; is the data refreshed to that day?")
    end = purged_train_end(all_dates, asof, HORIZON)
    train = (
        data.filter(pl.col("date") <= end).drop_nulls("label") if end is not None else data.clear()
    )
    if train.height < min_train_rows:
        raise ValueError(f"only {train.height} training rows before {asof}")
    model: Regressor = model_factory()
    model.fit(train.select(MODEL_FEATURES).to_numpy(), train["label"].to_numpy())
    today = data.filter(pl.col("date") == asof)
    pred = model.predict(today.select(MODEL_FEATURES).to_numpy())
    scored = (
        today.select("symbol").with_columns(pl.Series("score", pred)).sort("score", descending=True)
    )
    picks = scored.head(n)["symbol"].to_list()
    scores = dict(zip(scored["symbol"].to_list(), scored["score"].to_list(), strict=True))
    return Decision(
        asof=asof,
        targets={s: 1.0 / n for s in picks},
        scores=scores,
        n_train_rows=train.height,
        n_candidates=today.height,
    )
