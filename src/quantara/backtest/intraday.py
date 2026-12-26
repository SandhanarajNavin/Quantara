"""Intraday bar-replay backtest driven by the same paper executor and risk engine as live paper.

Signals are decided at the CLOSE of a bar and executed at the OPEN of the next bar of the same
session. Per bar, in order: mark open prices, apply halts and the 15:15 square-off at the open,
place pending entries at the open, then process stops/targets inside the bar and mark the close.
Whatever the risk engine does in paper trading it does here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import polars as pl

from quantara.backtest.costs import CncCostModel
from quantara.paper import Bar, PaperBroker, PaperExecutor, PaperJournal
from quantara.risk import RiskEngine, RiskLimits, Side


@dataclass
class IntradayResult:
    equity: pl.DataFrame  # date, cash, positions_value, equity (end of each session)
    orders: list[dict]
    fills: list[dict]
    total_costs: float
    rejected: int

    @property
    def final_equity(self) -> float:
        return float(self.equity["equity"][-1])


def run_intraday(
    bars: pl.DataFrame,
    signals: pl.DataFrame,
    limits: RiskLimits,
    cost_model: CncCostModel,
    initial_capital: float = 1_000_000.0,
    bar_minutes: int = 60,
    max_participation: float | None = 0.10,
) -> IntradayResult:
    """bars: symbol, ts, open, high, low, close, volume. signals: symbol, ts, strength where
    `ts` is the bar whose close triggers a BUY at the next bar's open (strength orders ties)."""
    bars = bars.sort("ts", "symbol")
    sig_by_ts: dict[datetime, list[tuple[float, str]]] = {}
    for sym, ts, strength in signals.select("symbol", "ts", "strength").iter_rows():
        sig_by_ts.setdefault(ts, []).append((strength, sym))

    first_ts = bars["ts"].min()
    assert isinstance(first_ts, datetime)
    journal = PaperJournal()
    ex = PaperExecutor(
        PaperBroker(initial_capital, cost_model, max_participation),
        RiskEngine(limits, initial_capital, first_ts),
        journal,
    )
    pending: list[str] = []
    day_equity: list[tuple[date, float, float]] = []
    current_day: date | None = None
    last_snap_ts: datetime | None = None

    for ts, group in bars.group_by("ts", maintain_order=True):
        ts = ts[0]
        d = ts.date()
        if d != current_day:
            if current_day is not None and last_snap_ts is not None:
                day_equity.append((current_day, ex.broker.cash, ex.broker.market_value(ex.prices)))
            current_day = d
            pending = []
            ex.risk.new_day(ex.equity())
        rows = {r["symbol"]: r for r in group.iter_rows(named=True)}
        vols = {s: r["volume"] for s, r in rows.items()}
        for s, r in rows.items():
            ex.prices[s] = r["open"]
            ex.risk.last_price[s] = r["open"]
        ex.on_time(ts, vols)  # halts and the 15:15 square-off happen at the bar open
        for sym in pending:
            if sym in rows and sym not in ex.risk.positions:
                r = rows[sym]
                budget = limits.max_position_pct * ex.equity()
                qty = int(budget // r["open"])
                if qty > 0:
                    ex.submit(sym, Side.BUY, qty, r["open"], ts, r["volume"], "signal")
        pending = []
        for s, r in rows.items():
            ex.on_bar(ts, s, Bar(r["open"], r["high"], r["low"], r["close"], r["volume"]))
        end = ts + timedelta(minutes=bar_minutes)
        ex.snapshot(end)
        last_snap_ts = end
        pending = [s for _, s in sorted(sig_by_ts.get(ts, []), reverse=True)]

    if current_day is not None:
        day_equity.append((current_day, ex.broker.cash, ex.broker.market_value(ex.prices)))
    eq = pl.DataFrame(
        {
            "date": [d for d, _, _ in day_equity],
            "cash": [float(c) for _, c, _ in day_equity],
            "positions_value": [float(p) for _, _, p in day_equity],
        }
    ).with_columns((pl.col("cash") + pl.col("positions_value")).alias("equity"))
    orders = journal.rows("orders", 10**7)
    return IntradayResult(
        equity=eq,
        orders=orders,
        fills=journal.rows("fills", 10**7),
        total_costs=ex.broker.total_costs,
        rejected=sum(1 for o in orders if o["status"] == "REJECTED"),
    )
