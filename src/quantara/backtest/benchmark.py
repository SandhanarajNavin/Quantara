"""Buy-and-hold benchmark and target-portfolio helpers."""

from __future__ import annotations

from datetime import date

import polars as pl

from quantara.backtest.costs import CncCostModel


def buy_and_hold_equity(
    bars: pl.DataFrame,
    initial_capital: float,
    start: date,
    cost_model: CncCostModel | None = None,
) -> pl.DataFrame:
    """Equity of buying one instrument at the open of `start` and holding.

    `bars` has columns date, open, close for a single instrument (for example the index).
    Without a cost model there are no costs, which is the usual way an index is quoted. With
    one, the single purchase pays slippage and buy-side charges, as an ETF buyer would; no
    sale is simulated because the position is never closed.
    """
    window = bars.filter(pl.col("date") >= start).sort("date")
    if window.is_empty() or window["date"][0] != start:
        raise ValueError(f"benchmark has no bar on start date {start}")
    open_px = float(window["open"][0])
    capital = initial_capital
    if cost_model is not None:
        open_px *= 1 + cost_model.slippage
        # spend as much as possible after paying costs on the purchase
        capital = initial_capital - cost_model.buy_cost(initial_capital).total
    units = capital / open_px
    return window.select("date", (pl.col("close") * units).alias("equity"))


def buy_and_hold_targets(
    symbols: list[str], decision_date: date, weights: dict[str, float] | None = None
) -> pl.DataFrame:
    """Targets that buy `symbols` (equal weight unless `weights` is given) and never change.

    The order executes at the open of the trading day after `decision_date`.
    """
    w = weights or {s: 1.0 / len(symbols) for s in symbols}
    return pl.DataFrame(
        {"date": [decision_date] * len(w), "symbol": list(w), "weight": list(w.values())},
        schema={"date": pl.Date, "symbol": pl.String, "weight": pl.Float64},
    )
