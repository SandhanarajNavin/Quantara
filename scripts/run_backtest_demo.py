"""Sanity run of the backtester on real data: equal-weight buy-and-hold vs the index.

This is a plumbing check, not a strategy. The universe is today's NIFTY 50 constituents that
were already listed on the start date, so survivorship bias makes the result look better
than anything investable at the time. Never read it as evidence of an edge.

Usage:
    python scripts/run_backtest_demo.py --start 2016-01-04
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import date

import polars as pl

from quantara.backtest.benchmark import buy_and_hold_equity, buy_and_hold_targets
from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.backtest.engine import run_backtest
from quantara.backtest.metrics import annual_turnover, compute_metrics, round_trip_stats
from quantara.backtest.prices import load_price_panel
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK


def fmt(m) -> str:
    return (
        f"total {m.total_return:+8.1%}  CAGR {m.cagr:+6.1%}  vol {m.annual_volatility:5.1%}  "
        f"Sharpe {m.sharpe:5.2f}  maxDD {m.max_drawdown:6.1%} ({m.max_drawdown_days}d)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2016-01-04", type=date.fromisoformat)
    parser.add_argument("--capital", default=1_000_000.0, type=float)
    args = parser.parse_args()

    store = DataStore()
    all_symbols = [s for s in store.symbols() if s != BENCHMARK.symbol]
    first_dates = {s: store.read_clean(s)["date"].min() for s in all_symbols}
    symbols = sorted(s for s in all_symbols if first_dates[s] <= args.start)
    print(f"{len(symbols)} of {len(all_symbols)} stocks were listed on {args.start}")

    schedule = load_cost_schedule()
    costly = CncCostModel(schedule)
    free = CncCostModel(
        replace(
            schedule,
            slippage=0.0,
            stt_buy=0,
            stt_sell=0,
            exchange_txn=0,
            sebi_fee=0,
            stamp_duty_buy=0,
            dp_charge_per_sell_scrip=0,
            gst=0,
        )
    )

    panel = load_price_panel(store, symbols, start=args.start)
    decision = panel["date"].min()
    targets = buy_and_hold_targets(symbols, decision)
    exec_day = sorted(panel["date"].unique())[1]
    bench_bars = store.read_clean(BENCHMARK.symbol).filter(pl.col("date") >= args.start)

    index_eq = buy_and_hold_equity(bench_bars, args.capital, exec_day)
    index_costly = buy_and_hold_equity(bench_bars, args.capital, exec_day, costly)

    res_free = run_backtest(panel, targets, free, args.capital)
    res = run_backtest(panel, targets, costly, args.capital)

    # independent reconciliation: with no costs, equal-weight buy-and-hold should track the
    # simple average of each stock's price relative (differences come from whole-share rounding)
    opens = panel.filter(pl.col("date") == exec_day).select("symbol", pl.col("open").alias("o"))
    last = panel.filter(pl.col("date") == panel["date"].max()).select(
        "symbol", pl.col("close").alias("c")
    )
    analytic = args.capital * float(
        opens.join(last, on="symbol").select((pl.col("c") / pl.col("o")).mean()).item()
    )
    gap = res_free.final_equity / analytic - 1
    print(
        f"\nreconciliation (zero costs): engine {res_free.final_equity:,.0f} "
        f"vs analytic {analytic:,.0f}  ({gap:+.3%}, whole-share rounding)"
    )

    idx_m = compute_metrics(index_eq, args.capital)
    print(
        f"\nperiod {idx_m.start} -> {idx_m.end}  ({idx_m.years:.1f} years), "
        f"start capital Rs {args.capital:,.0f}"
    )
    print(f"NIFTY 50 index, no costs      {fmt(idx_m)}")
    print(f"NIFTY 50 index, ETF-like cost {fmt(compute_metrics(index_costly, args.capital))}")
    print(f"EW basket, costs+slippage     {fmt(compute_metrics(res.equity, args.capital))}")

    st = round_trip_stats(res.trades)
    print(
        f"\ntrades: {len(res.trades)}  total costs Rs {res.total_costs:,.0f} "
        f"({res.total_costs / args.capital:.2%} of capital)  unfilled orders: {len(res.unfilled)}"
    )
    print(
        f"turnover/yr {annual_turnover(res.trades, res.equity, idx_m.years):.2f}x  "
        f"peak share of a day's volume: {res.max_volume_participation:.4%}"
    )
    print(f"round trips closed: {st.round_trips} (buy-and-hold never sells)")
    print(
        "\nNOTE: price-return comparison; the index excludes dividends (~1-1.5%/yr) and the"
        "\nbasket is survivorship-biased. Differences here say nothing about strategy skill."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
