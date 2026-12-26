"""Run the baseline strategies on the real data and compare them with the index.

Parameters are fixed in advance (below) and NOT tuned on these results. Caveats that apply
to every number printed: today's NIFTY 50 constituents applied to the past (survivorship
bias), unverified cost rates, price-return benchmark. Use for plumbing and relative sanity,
not as evidence of an edge.

Usage:
    python scripts/run_strategies.py --start 2016-01-04
"""

from __future__ import annotations

import argparse
from datetime import date

import polars as pl

from quantara.backtest.benchmark import buy_and_hold_equity
from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.backtest.engine import run_backtest
from quantara.backtest.metrics import annual_turnover, compute_metrics
from quantara.backtest.prices import load_price_panel
from quantara.data.membership import current_members_only, load_spells, point_in_time
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK
from quantara.features.technical import compute_features
from quantara.strategies.baselines import (
    equal_weight_universe,
    low_volatility_topn,
    market_regime_on,
    momentum_topn,
    month_end_dates,
    trend_following,
)

PERIODS = [
    ("2016-2019", date(2016, 1, 1), date(2019, 12, 31)),
    ("2020-2022", date(2020, 1, 1), date(2022, 12, 31)),
    ("2023-now", date(2023, 1, 1), date(2100, 1, 1)),
]


def line(name: str, m) -> str:
    return (
        f"{name:<26} total {m.total_return:+8.1%}  CAGR {m.cagr:+6.1%}"
        f"  vol {m.annual_volatility:5.1%}"
        f"  Sharpe {m.sharpe:5.2f}  maxDD {m.max_drawdown:6.1%}"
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
    parser.add_argument("--start", default="2016-01-04", type=date.fromisoformat)
    parser.add_argument("--universe", choices=["pit", "current"], default="pit")
    parser.add_argument("--capital", default=1_000_000.0, type=float)
    args = parser.parse_args()

    store = DataStore()
    symbols = [s for s in store.symbols() if s != BENCHMARK.symbol]
    # load extra history before --start so 12-1 momentum and the 200d average are defined
    bars = store.read_ohlcv([*symbols, BENCHMARK.symbol])
    feats_all = compute_features(bars)
    index_feats = feats_all.filter(pl.col("symbol") == BENCHMARK.symbol)
    regime = market_regime_on(index_feats)

    panel = load_price_panel(store, symbols, start=args.start)
    dates = [d for d in month_end_dates(panel["date"]) if d >= args.start]
    # features were computed on full history; only then cut to the backtest window
    full_hist = restrict_universe(
        feats_all.filter((pl.col("symbol") != BENCHMARK.symbol) & (pl.col("date") >= args.start)),
        args.universe,
        date.today(),
    )

    strategies = {
        "control: equal-weight all": equal_weight_universe(full_hist, dates),
        "momentum top10": momentum_topn(full_hist, dates, n=10),
        "momentum top10 + regime": momentum_topn(full_hist, dates, n=10, regime=regime),
        "low-vol top10": low_volatility_topn(full_hist, dates, n=10),
        "trend (>200d, max 20)": trend_following(full_hist, dates, max_positions=20),
    }

    cost = CncCostModel(load_cost_schedule())
    exec_day = sorted(panel["date"].unique())[1]
    bench_bars = store.read_clean(BENCHMARK.symbol).filter(pl.col("date") >= args.start)
    index_eq = buy_and_hold_equity(bench_bars, args.capital, exec_day)

    results = {"NIFTY 50 index": index_eq}
    print(f"decisions at {len(dates)} month-ends from {dates[0]}; capital Rs {args.capital:,.0f}\n")
    for name, targets in strategies.items():
        res = run_backtest(panel, targets, cost, args.capital)
        results[name] = res.equity
        m = compute_metrics(res.equity, args.capital)
        print(line(name, m))
        drag = res.total_costs / float(res.equity["equity"].mean()) / m.years
        print(
            f"{'':<26} trades {len(res.trades):4d}  cost drag {drag:5.2%}/yr"
            f"  turnover {annual_turnover(res.trades, res.equity, m.years):4.1f}x/yr"
            f"  unfilled {len(res.unfilled)}"
        )
    print(line("NIFTY 50 index (price)", compute_metrics(index_eq, args.capital)))

    print("\nsub-period CAGR / maxDD (each period restarted from its first equity value)")
    for label, lo, hi in PERIODS:
        cells = []
        for name, eq in results.items():
            sub = eq.filter((pl.col("date") >= lo) & (pl.col("date") <= hi))
            if sub.height < 60:
                cells.append(f"{name}: n/a")
                continue
            base = float(sub["equity"][0])
            sub = sub.with_columns(pl.col("equity") / base * args.capital)
            sm = compute_metrics(sub, args.capital)
            cells.append(f"{name}: {sm.cagr:+.1%}/{sm.max_drawdown:.0%}")
        print(f"{label:<10} " + " | ".join(cells))
    print(NOTE.format(args.universe))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
