"""Walk-forward ML on the real data: LightGBM vs CatBoost vs the controls.

Models train only on data whose label window ended before each test year (purged, expanding
window, retrained yearly, hyperparameters fixed in advance). Only out-of-sample years are
backtested. Same caveats as every result here: survivorship-biased universe, unverified costs.

Usage:
    python scripts/run_ml.py --first-test-year 2019
"""

from __future__ import annotations

import argparse
from datetime import date

import polars as pl

from quantara.backtest.benchmark import buy_and_hold_equity
from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.backtest.engine import run_backtest
from quantara.backtest.metrics import compute_metrics
from quantara.backtest.prices import load_price_panel
from quantara.data.membership import current_members_only, load_spells, point_in_time
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK
from quantara.features.technical import compute_features
from quantara.ml.dataset import add_forward_labels, build_dataset
from quantara.ml.walkforward import catboost_model, lightgbm_model, rank_ic, walk_forward_scores
from quantara.strategies.baselines import (
    equal_weight_universe,
    momentum_topn,
    month_end_dates,
    score_topn,
)


def line(name: str, m) -> str:
    return (
        f"{name:<26} total {m.total_return:+8.1%}  CAGR {m.cagr:+6.1%}  "
        f"vol {m.annual_volatility:5.1%}  Sharpe {m.sharpe:5.2f}  maxDD {m.max_drawdown:6.1%}"
    )


NOTE = (
    "\nNOTE ({}): unverified cost rates, price-only index. 'current' applies today's NIFTY 50 to "
    "the past (survivorship-biased). 'pit' uses index membership on each date, but HDFC, CAIRN and "
    "LTIM have no Yahoo prices, so about 1 of 50 members per day is missing."
)


def restrict_universe(feats: pl.DataFrame, mode: str, today: date) -> pl.DataFrame:
    """pit = only stocks that were NIFTY 50 members on each date; current = today's 50 always."""
    spells = load_spells()
    out = (
        point_in_time(feats, spells)
        if mode == "pit"
        else current_members_only(feats, spells, today)
    )
    per_day = out.group_by("date").len()["len"].to_numpy()
    print(
        f"universe '{mode}': {out['symbol'].n_unique()} symbols, "
        f"avg {per_day.mean():.1f} stocks with data per day"
    )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-test-year", default=2019, type=int)
    parser.add_argument("--universe", choices=["pit", "current"], default="pit")
    parser.add_argument("--capital", default=1_000_000.0, type=float)
    args = parser.parse_args()

    store = DataStore()
    symbols = [s for s in store.symbols() if s != BENCHMARK.symbol]
    bars = store.read_ohlcv([*symbols, BENCHMARK.symbol])
    feats_all = compute_features(bars)
    index_feats = feats_all.filter(pl.col("symbol") == BENCHMARK.symbol)
    feats = restrict_universe(
        feats_all.filter(pl.col("symbol") != BENCHMARK.symbol), args.universe, date.today()
    )
    stocks = bars.filter(pl.col("symbol") != BENCHMARK.symbol)
    data = build_dataset(feats, index_feats, add_forward_labels(stocks))
    last_year = data["date"].max().year
    print(
        f"dataset {data.height:,} rows, {data['symbol'].n_unique()} symbols; test years "
        f"{args.first_test_year}-{last_year}\n"
    )

    start = date(args.first_test_year, 1, 1)
    panel = load_price_panel(store, symbols, start=start)
    dates = [d for d in month_end_dates(panel["date"]) if d >= start]
    cost = CncCostModel(load_cost_schedule())
    exec_day = sorted(panel["date"].unique())[1]
    index_eq = buy_and_hold_equity(
        store.read_clean(BENCHMARK.symbol).filter(pl.col("date") >= start), args.capital, exec_day
    )
    oos = feats.filter(pl.col("date") >= start)

    runs = {
        "control: equal-weight all": equal_weight_universe(oos, dates),
        "momentum top10 (rule)": momentum_topn(oos, dates, n=10),
    }
    for name, factory in (("LightGBM", lightgbm_model), ("CatBoost", catboost_model)):
        scores = walk_forward_scores(data, factory, args.first_test_year, last_year)
        ic = rank_ic(scores, data)["ic"]
        icir = float(ic.mean() or 0) / float(ic.std() or 1)
        print(
            f"{name}: rank IC mean {float(ic.mean() or 0):+.4f}, IC/std {icir:+.2f}, "
            f"{(ic > 0).mean():.0%} of {len(ic)} days positive"
        )
        runs[f"{name} top10"] = score_topn(scores, dates, n=10)

    print()
    results = {}
    for name, targets in runs.items():
        res = run_backtest(panel, targets, cost, args.capital)
        results[name] = res
        print(line(name, compute_metrics(res.equity, args.capital)))
    print(line("NIFTY 50 index (price)", compute_metrics(index_eq, args.capital)))
    print(NOTE.format(args.universe))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
