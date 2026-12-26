"""Hourly intraday study: does a 'trade only large expected moves' breakout beat costs and chance?

Rules were fixed before looking at results (no tuning): buy when an hourly bar closes above the
highest high of the previous 10 bars, price above its 35-bar average, and ATR(14) >= 0.40% of
price (a large expected move). Executed at the next bar's open, closed by stop (-1%), target (+2%),
the daily loss limit or the 15:15 square-off, all through the same executor as paper trading.

Controls: the same trade with zero costs (is there any gross edge?), and random entries under the
same ATR filter at the same rate (does the breakout add anything beyond being in volatile stocks?).
Data: Yahoo hourly bars, about 2.8 years, so this is a rough check, not validation.

Usage:
    python scripts/run_intraday_study.py
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import time
from pathlib import Path

import numpy as np
import polars as pl

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.backtest.intraday import run_intraday
from quantara.backtest.metrics import compute_metrics
from quantara.core.logging import configure_logging
from quantara.core.paths import CONFIG_DIR, RUNS_DIR
from quantara.data.membership import load_spells, point_in_time
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK
from quantara.intraday.store import IntradayStore
from quantara.risk import load_limits

ATR_MIN = 0.004
CAPITAL = 1_000_000.0


def build_signals(
    bars: pl.DataFrame, atr_min: float = ATR_MIN
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(breakout signals, all filtered candidate bars). Both: symbol, ts, strength."""
    c = pl.col("close")
    prev_c = c.shift(1).over("symbol")
    tr = pl.max_horizontal(
        pl.col("high") - pl.col("low"),
        (pl.col("high") - prev_c).abs(),
        (pl.col("low") - prev_c).abs(),
    )
    f = bars.sort("symbol", "ts").with_columns(
        (tr.rolling_mean(14).over("symbol") / c).alias("atr_pct"),
        pl.col("high").rolling_max(10).shift(1).over("symbol").alias("hh10"),
        c.rolling_mean(35).over("symbol").alias("sma35"),
    )
    t = pl.col("ts").dt.time()
    cand = f.filter(
        (pl.col("atr_pct") >= atr_min)
        & (c > pl.col("sma35"))
        & (t >= time(9, 15))
        & (t <= time(13, 15))
    ).drop_nulls(["hh10", "sma35"])
    cand = cand.with_columns((c / pl.col("hh10") - 1).alias("strength"))
    sig = cand.filter(pl.col("strength") > 0)
    return sig.select("symbol", "ts", "strength"), cand.select("symbol", "ts", "strength")


def stats(res, label: str) -> dict:
    m = compute_metrics(res.equity, CAPITAL)
    trades = len([f for f in res.fills if f["side"] == "SELL"])
    out = {
        "label": label,
        "total_return": m.total_return,
        "cagr": m.cagr,
        "sharpe": m.sharpe,
        "max_drawdown": m.max_drawdown,
        "trades": trades,
        "costs_pct_capital": res.total_costs / CAPITAL,
        "rejected_orders": res.rejected,
    }
    print(
        f"{label:<34} total {m.total_return:+7.1%}  Sharpe {m.sharpe:5.2f}"
        f"  maxDD {m.max_drawdown:6.1%}  trades {trades:5d}"
        f"  costs {res.total_costs / CAPITAL:5.1%} of capital"
    )
    return out


def main() -> int:
    configure_logging("WARNING")
    istore = IntradayStore()
    syms = sorted(p.stem for p in (istore.root / "1h").glob("*.parquet"))
    bars = istore.read("1h", syms)
    spells = load_spells()
    with_date = bars.with_columns(pl.col("ts").dt.date().alias("date"))
    # membership is per day; keep every hourly bar of a (date, symbol) that was a member
    member_days = point_in_time(with_date.select("date", "symbol").unique(), spells)
    bars = with_date.join(member_days, on=["date", "symbol"], how="semi").drop("date")
    n_days = bars["ts"].dt.date().n_unique()
    print(
        f"{len(syms)} symbols, {bars.height:,} hourly bars, {n_days} sessions, "
        f"{bars['ts'].min()} -> {bars['ts'].max()}\n"
    )

    sched = load_cost_schedule(CONFIG_DIR / "costs" / "mis_charges.yaml")
    net = CncCostModel(sched)
    free = CncCostModel(
        replace(
            sched,
            brokerage_pct=0,
            brokerage_flat_per_order=0,
            stt_buy=0,
            stt_sell=0,
            exchange_txn=0,
            sebi_fee=0,
            stamp_duty_buy=0,
            gst=0,
            slippage=0,
        )
    )
    limits = load_limits()
    sig, cand = build_signals(bars)
    rate = sig.height / max(cand.height, 1)
    print(f"candidate bars {cand.height:,}, breakout signals {sig.height:,} ({rate:.1%})\n")

    results = [stats(run_intraday(bars, sig, limits, net, CAPITAL), "breakout, net of costs")]
    results.append(
        stats(run_intraday(bars, sig, limits, free, CAPITAL), "breakout, ZERO costs (gross)")
    )
    rand_totals = []
    for seed in range(5):
        rng = np.random.default_rng(seed)
        pick = cand.filter(pl.Series(rng.random(cand.height) < rate))
        r = run_intraday(bars, pick, limits, net, CAPITAL)
        rand_totals.append(compute_metrics(r.equity, CAPITAL).total_return)
        if seed == 0:
            results.append(stats(r, "random entries (seed 0), net"))
    print(
        f"{'random entries, 5 seeds, total':<34} mean {np.mean(rand_totals):+7.1%}  "
        f"range {min(rand_totals):+.1%} .. {max(rand_totals):+.1%}"
    )
    wide = CncCostModel(replace(sched, slippage=sched.slippage * 2))
    results.append(stats(run_intraday(bars, sig, limits, wide, CAPITAL), "breakout, 2x slippage"))

    idx = (
        DataStore()
        .read_clean(BENCHMARK.symbol)
        .filter(
            pl.col("date") >= bars["ts"].min().date()  # type: ignore[union-attr]
        )
    )
    idx_ret = float(idx["close"][-1] / idx["close"][0] - 1)
    print(f"\nNIFTY 50 index buy-and-hold over the same dates: {idx_ret:+.1%} (price only)")

    out = Path(RUNS_DIR) / "intraday_study.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {"results": results, "index_return": idx_ret, "random_totals": rand_totals}, indent=2
        ),
        encoding="utf-8",
    )
    print(f"saved {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
