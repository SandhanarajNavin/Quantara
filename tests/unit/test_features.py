from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from quantara.features.technical import FEATURE_COLUMNS, MIN_HISTORY, compute_features
from quantara.strategies.baselines import (
    low_volatility_topn,
    momentum_topn,
    month_end_dates,
    trend_following,
)


def make_bars(n_days: int = 400, symbols=("AAA", "BBB", "CCC"), seed: int = 1) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    start = date(2020, 1, 1)
    days = [start + timedelta(days=i) for i in range(n_days)]
    frames = []
    for k, sym in enumerate(symbols):
        close = 100 * np.exp(np.cumsum(rng.normal(0.0005 * (k + 1), 0.01 * (k + 1), n_days)))
        frames.append(
            pl.DataFrame(
                {
                    "symbol": sym,
                    "date": days,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "volume": rng.integers(1_000_000, 2_000_000, n_days),
                }
            )
        )
    return pl.concat(frames)


def test_features_have_no_lookahead():
    """Features at day D must be identical when all later bars are removed."""
    bars = make_bars()
    full = compute_features(bars)
    cut = bars["date"].unique().sort()[300]
    trunc = compute_features(bars.filter(pl.col("date") <= cut))
    a = full.filter(pl.col("date") <= cut).sort("symbol", "date")
    b = trunc.sort("symbol", "date")
    assert a.height == b.height
    for col in FEATURE_COLUMNS:
        x, y = a[col].to_numpy().astype(float), b[col].to_numpy().astype(float)
        assert np.allclose(x, y, equal_nan=True), col


def test_values_match_hand_calculation():
    bars = make_bars(300, ("AAA",))
    f = compute_features(bars).sort("date")
    c = bars.sort("date")["close"].to_numpy()
    i = 280
    assert f["ret_21d"][i] == pytest.approx(c[i] / c[i - 21] - 1)
    assert f["mom_12_1"][i] == pytest.approx(c[i - 21] / c[i - 252] - 1)
    assert f["sma_200"][i] == pytest.approx(c[i - 199 : i + 1].mean())
    assert f["dist_high_252"][i] == pytest.approx(c[i] / c[i - 251 : i + 1].max() - 1)
    r = np.diff(c) / c[:-1]
    assert f["vol_20d"][i] == pytest.approx(r[i - 20 : i].std(ddof=1) * 252**0.5)
    assert f["history_days"][i] == i + 1


def test_rsi_bounds_and_extremes():
    up = pl.DataFrame(
        {
            "symbol": "U",
            "date": [date(2021, 1, 1) + timedelta(days=i) for i in range(60)],
            "high": [101.0 + i for i in range(60)],
            "low": [99.0 + i for i in range(60)],
            "close": [100.0 + i for i in range(60)],
            "volume": [1000] * 60,
        }
    )
    f = compute_features(up)
    assert f["rsi_14"][-1] == pytest.approx(100.0)
    rsi = compute_features(make_bars())["rsi_2"].drop_nulls()
    r = rsi.to_numpy()
    assert r.min() >= 0 and r.max() <= 100


def test_features_are_per_symbol():
    """A second symbol must not change the first symbol's features."""
    bars = make_bars()
    solo = compute_features(bars.filter(pl.col("symbol") == "AAA")).sort("date")
    both = compute_features(bars).filter(pl.col("symbol") == "AAA").sort("date")
    for col in FEATURE_COLUMNS:
        assert np.allclose(
            solo[col].to_numpy().astype(float), both[col].to_numpy().astype(float), equal_nan=True
        ), col


def test_stale_and_zero_volume_are_not_tradable():
    bars = make_bars(50, ("AAA",)).with_columns(
        (pl.col("date") == date(2020, 1, 10)).alias("is_stale")
    )
    bars = bars.with_columns(
        pl.when(pl.col("date") == date(2020, 1, 20))
        .then(0)
        .otherwise(pl.col("volume"))
        .alias("volume")
    )
    f = compute_features(bars)
    flagged = f.filter(~pl.col("tradable"))["date"].to_list()
    assert sorted(flagged) == [date(2020, 1, 10), date(2020, 1, 20)]


def test_month_end_dates():
    days = pl.Series([date(2021, 1, 28), date(2021, 1, 29), date(2021, 2, 1), date(2021, 2, 26)])
    assert month_end_dates(days) == [date(2021, 1, 29), date(2021, 2, 26)]


def _feats():
    return compute_features(make_bars(450, tuple("ABCDEF")))


def test_strategies_respect_weight_limits_and_history():
    feats = _feats().with_columns(pl.lit(1e9).alias("median_value_20d"))
    dates = month_end_dates(feats["date"])
    for t in (
        momentum_topn(feats, dates, n=3),
        low_volatility_topn(feats, dates, n=3),
        trend_following(feats, dates, max_positions=4),
    ):
        assert t.height > 0
        assert (t["weight"] > 0).all()
        assert t.group_by("date").agg(pl.col("weight").sum())["weight"].to_numpy().max() <= 1 + 1e-9
        assert t.group_by("date", "symbol").len()["len"].max() == 1
        # nothing before enough history exists
        joined = t.join(feats.select("date", "symbol", "history_days"), on=["date", "symbol"])
        assert (joined["history_days"] >= MIN_HISTORY).all()


def test_momentum_picks_the_top_ranked():
    feats = _feats().with_columns(pl.lit(1e9).alias("median_value_20d"))
    d = month_end_dates(feats["date"])[-1]
    t = momentum_topn(feats, [d], n=2)
    row = feats.filter((pl.col("date") == d) & pl.col("tradable"))
    top = row.sort("mom_12_1", descending=True)["symbol"].head(2).to_list()
    assert sorted(t["symbol"].to_list()) == sorted(top)


def test_regime_filter_goes_to_cash_when_risk_off():
    feats = _feats().with_columns(pl.lit(1e9).alias("median_value_20d"))
    dates = month_end_dates(feats["date"])
    off = feats.select("date").unique().with_columns(pl.lit(False).alias("risk_on"))
    assert momentum_topn(feats, dates, n=3, regime=off).is_empty()


def test_illiquid_stocks_are_excluded():
    feats = _feats().with_columns(pl.lit(1.0).alias("median_value_20d"))
    assert momentum_topn(feats, month_end_dates(feats["date"]), n=3).is_empty()
