"""Simulated broker: cash, holdings, fills with slippage, costs and volume-limited partial fills.

It never talks to a real exchange. A real broker adapter would implement the same `execute`
contract, so the executor does not change when one is added.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from quantara.backtest.costs import CncCostModel
from quantara.backtest.engine import max_affordable_shares
from quantara.risk.engine import Side


class OrderStatus(StrEnum):
    FILLED = "FILLED"
    PARTIAL = "PARTIAL"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class FillResult:
    status: OrderStatus
    symbol: str
    side: Side
    requested: int
    qty: int  # shares actually filled (0 when rejected)
    price: float
    cost: float
    ts: datetime
    reason: str = ""


class PaperBroker:
    def __init__(
        self,
        cash: float,
        cost_model: CncCostModel,
        max_participation: float | None = 0.10,
    ) -> None:
        if cash <= 0:
            raise ValueError("starting cash must be positive")
        self.cash = cash
        self.cost_model = cost_model
        self.max_participation = max_participation
        self.holdings: dict[str, int] = {}
        self.avg_cost: dict[str, float] = {}
        self.total_costs = 0.0

    def market_value(self, prices: dict[str, float]) -> float:
        return sum(q * prices.get(s, self.avg_cost.get(s, 0.0)) for s, q in self.holdings.items())

    def execute(
        self,
        symbol: str,
        side: Side,
        qty: int,
        ref_price: float,
        ts: datetime,
        bar_volume: int | None = None,
    ) -> FillResult:
        def reject(reason: str) -> FillResult:
            return FillResult(
                OrderStatus.REJECTED, symbol, side, qty, 0, ref_price, 0.0, ts, reason
            )

        if qty <= 0 or not math.isfinite(ref_price) or ref_price <= 0:
            return reject("invalid_order")
        slip = self.cost_model.slippage
        price = ref_price * (1 + slip if side == Side.BUY else 1 - slip)
        fill_qty = qty
        reason = ""
        if self.max_participation is not None and bar_volume is not None:
            cap = int(bar_volume * self.max_participation)
            if cap <= 0:
                return reject("no_volume")
            if fill_qty > cap:
                fill_qty, reason = cap, "volume_cap"
        if side == Side.SELL:
            have = self.holdings.get(symbol, 0)
            if have <= 0:
                return reject("nothing_to_sell")
            if fill_qty > have:
                fill_qty, reason = have, "capped_to_holdings"
            value = fill_qty * price
            cost = self.cost_model.sell_cost(value).total
            self.cash += value - cost
            self.holdings[symbol] = have - fill_qty
            if self.holdings[symbol] == 0:
                del self.holdings[symbol]
                self.avg_cost.pop(symbol, None)
        else:
            affordable = max_affordable_shares(fill_qty, price, self.cash, self.cost_model)
            if affordable <= 0:
                return reject("insufficient_cash")
            if affordable < fill_qty:
                fill_qty, reason = affordable, "insufficient_cash"
            value = fill_qty * price
            cost = self.cost_model.buy_cost(value).total
            self.cash -= value + cost
            have = self.holdings.get(symbol, 0)
            old = self.avg_cost.get(symbol, 0.0)
            self.holdings[symbol] = have + fill_qty
            self.avg_cost[symbol] = (old * have + price * fill_qty) / (have + fill_qty)
        self.total_costs += cost
        status = OrderStatus.FILLED if fill_qty == qty else OrderStatus.PARTIAL
        return FillResult(status, symbol, side, qty, fill_qty, price, cost, ts, reason)
