"""Rebuild the paper account from its journal (event sourcing).

The journal's fills are the source of truth. Replaying them in order recreates broker cash,
holdings and average costs and the risk engine's positions, so a daily process can stop and
restart without a separate state file that could disagree with the record.
"""

from __future__ import annotations

from datetime import datetime

from quantara.backtest.costs import CncCostModel
from quantara.paper.broker import PaperBroker
from quantara.paper.executor import PaperExecutor
from quantara.paper.journal import PaperJournal
from quantara.risk.engine import RiskEngine, Side
from quantara.risk.limits import RiskLimits


def restore_executor(
    journal: PaperJournal,
    limits: RiskLimits,
    cost_model: CncCostModel,
    start_cash: float,
    now: datetime,
    max_participation: float | None = 0.10,
) -> PaperExecutor:
    stored = journal.get_meta("start_cash")
    if stored is None:
        journal.set_meta("start_cash", repr(start_cash))
    else:
        start_cash = float(stored)
    broker = PaperBroker(start_cash, cost_model, max_participation)
    risk = RiskEngine(limits, start_cash, now)
    for f in journal.fills_in_order():
        side = Side(f["side"])
        qty, price, cost = int(f["qty"]), float(f["price"]), float(f["cost"])
        value = qty * price
        if side == Side.BUY:
            broker.cash -= value + cost
            have = broker.holdings.get(f["symbol"], 0)
            old = broker.avg_cost.get(f["symbol"], 0.0)
            broker.holdings[f["symbol"]] = have + qty
            broker.avg_cost[f["symbol"]] = (old * have + price * qty) / (have + qty)
        else:
            broker.cash += value - cost
            left = broker.holdings.get(f["symbol"], 0) - qty
            if left > 0:
                broker.holdings[f["symbol"]] = left
            else:
                broker.holdings.pop(f["symbol"], None)
                broker.avg_cost.pop(f["symbol"], None)
        broker.total_costs += cost
        risk.record_fill(f["symbol"], side, qty, price, datetime.fromisoformat(f["ts"]))
    ex = PaperExecutor(broker, risk, journal)
    for sym in broker.holdings:
        ex.prices[sym] = risk.last_price.get(sym, broker.avg_cost[sym])
    return ex
