from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from quantara.features.technical import compute_features
from quantara.ml.dataset import MODEL_FEATURES, add_forward_labels, build_dataset
from quantara.ml.walkforward import (
    lightgbm_model,
    purged_train_end,
    rank_ic,
    walk_forward_scores,
)
from quantara.strategies.baselines import month_end_dates, score_topn


def make_bars(n_days=900, n_sym=12, seed=3) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    days = [date(2018, 1, 1) + timedelta(days=i) for i in range(n_days)]
    frames = []
    for k in range(n_sym):
        close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, n_days)))
        frames.append(
            pl.DataFrame(
                {
                    "symbol": f"S{k:02d}",
                    "date": days,
                    "open": close * (1 + rng.normal(0, 0.002, n_days)),
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "volume": rng.integers(10**6, 2 * 10**6, n_days),
                }
            )
        )
    return pl.concat(frames)


def test_forward_label_timing_matches_backtester():
    bars = make_bars(60, 3)
    lab = add_forward_labels(bars, horizon=5).filter(pl.col("symbol") == "S00").sort("date")
    o = bars.filter(pl.col("symbol") == "S00").sort("date")["open"].to_numpy()
    # decide at close of t, buy open t+1, sell open t+1+h
    assert lab["fwd_ret"][10] == pytest.approx(o[16] / o[11] - 1)
    assert lab["fwd_ret"].tail(6).is_null().all()  # needs prices through t+1+h
    assert lab["fwd_ret"][-7] is not None


def test_label_is_cross_sectional_percentile():
    bars = make_bars(60, 5)
    lab = add_forward_labels(bars, horizon=5).drop_nulls()
    per_date = lab.group_by("date").agg(
        pl.col("label").min().alias("lo"), pl.col("label").max().alias("hi")
    )
    assert np.allclose(per_date["hi"].to_numpy(), 1.0)
    assert np.allclose(per_date["lo"].to_numpy(), 1 / 5)


def test_purge_leaves_embargo_gap():
    dates = [date(2020, 1, 1) + timedelta(days=i) for i in range(400)]
    test_start = dates[300]
    end = purged_train_end(dates, test_start, horizon=21)
    assert end is not None
    i_end = dates.index(end)
    # label of the last training row uses index i_end + 1 + 21, which must be before the test
    assert i_end + 1 + 21 < 300
    assert purged_train_end(dates, dates[10], horizon=21) is None


def _dataset(bars: pl.DataFrame, planted: bool = False) -> pl.DataFrame:
    feats = compute_features(bars).with_columns(pl.lit(1e9).alias("median_value_20d"))
    idx = feats.filter(pl.col("symbol") == "S00")
    labels = add_forward_labels(bars, 21)
    data = build_dataset(feats, idx, labels, min_value=0)
    if planted:
        # make the label a noisy function of a feature, so a working pipeline must find it
        rng = np.random.default_rng(0)
        f = data["mom_12_1_rk"].to_numpy()
        lab = np.clip(f + rng.normal(0, 0.15, data.height), 0, 1)
        data = data.with_columns(pl.Series("label", lab), pl.Series("fwd_ret", lab - 0.5))
    return data


def test_dataset_ranks_are_same_date_only_and_bounded():
    data = _dataset(make_bars())
    for c in MODEL_FEATURES:
        if c.endswith("_rk"):
            v = data[c].drop_nulls().to_numpy()
            assert v.min() > 0 and v.max() <= 1
    assert data.select(pl.struct("date", "symbol").is_duplicated().any()).item() is False


def test_walkforward_finds_planted_signal_and_scores_are_out_of_sample():
    data = _dataset(make_bars(), planted=True)
    scores = walk_forward_scores(data, lambda: lightgbm_model(), 2020, 2020, min_train_rows=500)
    assert min(scores["date"].to_list()) >= date(2020, 1, 1)
    ic = float(rank_ic(scores, data)["ic"].to_numpy().mean())
    assert ic > 0.3


def test_walkforward_shuffled_labels_have_no_skill():
    """Leak check: with destroyed labels, out-of-sample IC must hover around zero."""
    data = _dataset(make_bars(), planted=False).drop_nulls()
    rng = np.random.default_rng(1)
    shuffled = data.with_columns(
        pl.Series("label", rng.permutation(data["label"].to_numpy())),
        pl.Series("fwd_ret", rng.permutation(data["fwd_ret"].to_numpy())),
    )
    scores = walk_forward_scores(shuffled, lambda: lightgbm_model(), 2020, 2020, min_train_rows=500)
    ic = float(rank_ic(scores, shuffled)["ic"].to_numpy().mean())
    assert abs(ic) < 0.08


def test_score_topn_picks_highest_and_caps_weight():
    d = date(2021, 1, 29)
    scores = pl.DataFrame({"date": [d] * 4, "symbol": list("ABCD"), "score": [0.1, 0.9, 0.5, 0.7]})
    t = score_topn(scores, [d], n=2)
    assert sorted(t["symbol"].to_list()) == ["B", "D"]
    assert t["weight"].sum() == pytest.approx(1.0)
    assert score_topn(scores, [date(2021, 2, 26)], n=2).is_empty()
    assert month_end_dates(scores["date"]) == [d]
