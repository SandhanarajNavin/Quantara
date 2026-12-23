"""Daily, long-only, cost-aware backtest engine for Indian delivery (CNC) trading.

Timing rule (no lookahead): a target portfolio decided with data up to the close of day D is
executed at the OPEN of the next trading day. Equity is marked at each day's close.

Inputs
    panel    one row per (date, symbol): open, close, volume, tradable   (see prices.py)
    targets  one row per (decision date, symbol, weight). Weights are fractions of equity,
             must be >= 0 and sum to at most 1 per date. A symbol missing from a decision
             date's targets is sold. Between decision dates the portfolio just drifts.

Fills
    Buys fill at open * (1 + slippage), sells at open * (1 - slippage), whole shares only,
    charged the CNC cost schedule. Sells run before buys so proceeds fund the buys, and a
    buy is shrunk until price + all costs fit in cash, so cash never goes negative.
    Nothing executes on a day where the symbol is not tradable (stale/zero-volume bar).

Not modelled: partial fills, volume caps (capacity is reported instead), intraday stops,
margin, shorting, taxes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import polars as pl

from quantara.backtest.costs import CncCostModel, TradeCost

_TOL = 1e-9


@dataclass
class UnfilledOrder:
    date: date
    symbol: str
    side: str
    wanted_qty: int
    reason: str


@dataclass
class BacktestResult:
    equity: pl.DataFrame  # date, cash, positions_value, equity
    trades: pl.DataFrame
    unfilled: list[UnfilledOrder] = field(default_factory=list)
    unexecuted_decision_dates: list[date] = field(default_factory=list)
    initial_capital: float = 0.0
    max_volume_participation: float = 0.0  # largest traded qty / that day's volume

    @property
    def total_costs(self) -> float:
        return float(self.trades["costs"].sum()) if not self.trades.is_empty() else 0.0

    @property
    def final_equity(self) -> float:
        return float(self.equity["equity"][-1])


def max_affordable_shares(n: int, price: float, cash: float, cost_model: CncCostModel) -> int:
    """Largest share count <= n whose price plus buy costs fit in `cash`.

    Total outlay only grows with quantity, so a binary search finds the exact answer.
    """

    def fits(k: int) -> bool:
        return k * price + cost_model.buy_cost(k * price).total <= cash + _TOL

    if fits(n):
        return n
    lo, hi = 0, n  # fits(lo) is always true (zero shares cost nothing); fits(hi) is false
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if fits(mid):
            lo = mid
        else:
            hi = mid
    return lo


def _validate_targets(targets: pl.DataFrame, panel_symbols: set[str]) -> None:
    missing = {"date", "symbol", "weight"} - set(targets.columns)
    if missing:
        raise ValueError(f"targets is missing columns: {sorted(missing)}")
    if targets.is_empty():
        return
    if targets["weight"].min() < 0:  # type: ignore[operator]
        raise ValueError("negative weight: this engine is long-only")
    sums = targets.group_by("date").agg(pl.col("weight").sum().alias("total"))
    over = sums.filter(pl.col("total") > 1 + _TOL)
    if not over.is_empty():
        raise ValueError(f"weights exceed 100% on {over['date'].to_list()[:3]}")
    unknown = set(targets["symbol"].to_list()) - panel_symbols
    if unknown:
        raise ValueError(f"targets reference symbols not in the price panel: {sorted(unknown)[:5]}")
    if targets.select(pl.struct("date", "symbol").is_duplicated().any()).item():
        raise ValueError("duplicate (date, symbol) rows in targets")


def run_backtest(
    panel: pl.DataFrame,
    targets: pl.DataFrame,
    cost_model: CncCostModel,
    initial_capital: float = 1_000_000.0,
) -> BacktestResult:
    if initial_capital <= 0:
        raise ValueError("initial_capital must be positive")
    _validate_targets(targets, set(panel["symbol"].unique().to_list()))

    # bars[date][symbol] = (open, close, volume, tradable)
    bars: dict[date, dict[str, tuple[float, float, int, bool]]] = {}
    for d, sym, o, c, v, t in panel.select(
        "date", "symbol", "open", "close", "volume", "tradable"
    ).iter_rows():
        bars.setdefault(d, {})[sym] = (o, c, v, t)
    dates = sorted(bars)
    date_index = {d: i for i, d in enumerate(dates)}

    # decision date -> execution date (next trading day), and the weights to reach
    unexecuted: list[date] = []
    by_decision: dict[date, dict[str, float]] = {}
    for d, sym, w in targets.select("date", "symbol", "weight").iter_rows():
        by_decision.setdefault(d, {})[sym] = w
    exec_plan: dict[date, tuple[date, dict[str, float]]] = {}
    for d, weights in by_decision.items():
        if d not in date_index:
            raise ValueError(f"decision date {d} is not a trading day in the price panel")
        nxt = date_index[d] + 1
        if nxt >= len(dates):
            unexecuted.append(d)
            continue
        exec_plan[dates[nxt]] = (d, weights)

    cash = float(initial_capital)
    qty: dict[str, int] = {}
    last_close: dict[str, float] = {}
    cost_basis: dict[str, float] = {}  # total rupees paid (incl. costs) for current holding

    trade_rows: list[dict] = []
    equity_rows: list[dict] = []
    unfilled: list[UnfilledOrder] = []
    max_part = 0.0

    def record_trade(
        day: date,
        signal_day: date,
        sym: str,
        side: str,
        n: int,
        price: float,
        vol: int,
        c: TradeCost,
    ) -> None:
        nonlocal max_part
        value = n * price
        if vol > 0:
            max_part = max(max_part, n / vol)
        trade_rows.append(
            {
                "date": day,
                "signal_date": signal_day,
                "symbol": sym,
                "side": side,
                "qty": n,
                "price": price,
                "value": value,
                "brokerage": c.brokerage,
                "stt": c.stt,
                "exchange": c.exchange,
                "sebi": c.sebi,
                "stamp": c.stamp,
                "gst": c.gst,
                "dp": c.dp,
                "costs": c.total,
            }
        )

    for day in dates:
        today = bars[day]
        # carry prices forward so a symbol with no bar today is still valued
        for sym, (_, close, _, _) in today.items():
            last_close[sym] = close

        if day in exec_plan:
            signal_day, weights = exec_plan[day]

            # value holdings at today's open (or the last known close if no bar today)
            held_value = sum(
                n * (today[s][0] if s in today else last_close.get(s, 0.0)) for s, n in qty.items()
            )
            equity_open = cash + held_value
            symbols = sorted(set(qty) | set(weights))
            wanted = {}
            for sym in symbols:
                px = today[sym][0] if sym in today else 0.0
                wanted[sym] = (
                    math.floor(weights.get(sym, 0.0) * equity_open / px + _TOL)
                    if px > 0
                    else qty.get(sym, 0)
                )

            # 1) sells
            for sym in symbols:
                have = qty.get(sym, 0)
                if wanted[sym] >= have:
                    continue
                n = have - wanted[sym]
                if sym not in today or not today[sym][3]:
                    unfilled.append(UnfilledOrder(day, sym, "SELL", n, "not tradable"))
                    continue
                open_px, _, vol, _ = today[sym]
                price = open_px * (1 - cost_model.slippage)
                cost = cost_model.sell_cost(n * price)
                proceeds = n * price - cost.total
                cash += proceeds
                avg_basis = cost_basis.get(sym, 0.0) / have
                cost_basis[sym] = cost_basis.get(sym, 0.0) - avg_basis * n
                qty[sym] = have - n
                if qty[sym] == 0:
                    del qty[sym]
                    cost_basis.pop(sym, None)
                record_trade(day, signal_day, sym, "SELL", n, price, vol, cost)

            # 2) buys, shrunk until price + costs fit in cash
            for sym in symbols:
                have = qty.get(sym, 0)
                if wanted[sym] <= have:
                    continue
                n = wanted[sym] - have
                if sym not in today or not today[sym][3]:
                    unfilled.append(UnfilledOrder(day, sym, "BUY", n, "not tradable"))
                    continue
                open_px, _, vol, _ = today[sym]
                price = open_px * (1 + cost_model.slippage)
                # The weight gives a rupee budget for this stock; costs and slippage come out
                # of it, so the intended quantity is what the budget buys, not n. Only a
                # genuine shortage of cash below that is reported as unfilled.
                budget = weights.get(sym, 0.0) * equity_open - have * open_px
                intended = max_affordable_shares(n, price, max(budget, 0.0), cost_model)
                affordable = max_affordable_shares(intended, price, cash, cost_model)
                if affordable < intended:
                    unfilled.append(
                        UnfilledOrder(day, sym, "BUY", intended - affordable, "insufficient cash")
                    )
                if affordable <= 0:
                    continue
                cost = cost_model.buy_cost(affordable * price)
                cash -= affordable * price + cost.total
                cost_basis[sym] = cost_basis.get(sym, 0.0) + affordable * price + cost.total
                qty[sym] = have + affordable
                record_trade(day, signal_day, sym, "BUY", affordable, price, vol, cost)

        positions_value = sum(n * last_close.get(s, 0.0) for s, n in qty.items())
        equity_rows.append(
            {
                "date": day,
                "cash": cash,
                "positions_value": positions_value,
                "equity": cash + positions_value,
            }
        )

    trades = (
        pl.DataFrame(trade_rows, schema=_TRADE_SCHEMA)
        if trade_rows
        else pl.DataFrame(schema=_TRADE_SCHEMA)
    )
    return BacktestResult(
        equity=pl.DataFrame(equity_rows),
        trades=trades,
        unfilled=unfilled,
        unexecuted_decision_dates=unexecuted,
        initial_capital=initial_capital,
        max_volume_participation=max_part,
    )


_TRADE_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "date": pl.Date,
    "signal_date": pl.Date,
    "symbol": pl.String,
    "side": pl.String,
    "qty": pl.Int64,
    "price": pl.Float64,
    "value": pl.Float64,
    "brokerage": pl.Float64,
    "stt": pl.Float64,
    "exchange": pl.Float64,
    "sebi": pl.Float64,
    "stamp": pl.Float64,
    "gst": pl.Float64,
    "dp": pl.Float64,
    "costs": pl.Float64,
}
