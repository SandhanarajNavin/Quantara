"""Paper executor: ties the risk engine, the simulated broker and the journal together.

Every order goes risk check -> broker -> journal. Exits requested by the risk engine (stops,
targets, halts, square-off) are executed here as market orders. Replaying historical bars through
`on_bar` makes this the same code path for backtests, paper trading and (later) a real broker.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

import structlog

from quantara.paper.broker import FillResult, OrderStatus, PaperBroker
from quantara.paper.journal import PaperJournal
from quantara.risk.engine import ExitSignal, OrderIntent, RiskEngine, Side, bar_exit

log = structlog.get_logger("paper")


@dataclass(frozen=True)
class Bar:
    open: float
    high: float
    low: float
    close: float
    volume: int


class PaperExecutor:
    def __init__(self, broker: PaperBroker, risk: RiskEngine, journal: PaperJournal) -> None:
        self.broker = broker
        self.risk = risk
        self.journal = journal
        self.prices: dict[str, float] = {}

    # ----- state -----
    def equity(self) -> float:
        return self.broker.cash + self.broker.market_value(self.prices)

    def snapshot(self, ts: datetime) -> None:
        mv = self.broker.market_value(self.prices)
        self.journal.equity(ts, self.broker.cash, mv)

    # ----- orders -----
    def submit(
        self,
        symbol: str,
        side: Side,
        qty: int,
        ref_price: float,
        ts: datetime,
        bar_volume: int | None = None,
        source: str = "strategy",
    ) -> FillResult | None:
        """Risk-check then execute. Returns the fill, or None if the risk engine refused."""
        self.prices.setdefault(symbol, ref_price)
        intent = OrderIntent(symbol, side, qty, ref_price, ts)
        decision = self.risk.check_order(intent, self.equity())
        if not decision.approved:
            self.journal.order(
                ts,
                symbol,
                side.value,
                qty,
                ref_price,
                "REJECTED",
                ",".join(decision.reasons),
                source,
            )
            return None
        result = self.broker.execute(symbol, side, qty, ref_price, ts, bar_volume)
        oid = self.journal.order(
            ts, symbol, side.value, qty, ref_price, result.status.value, result.reason, source
        )
        if result.qty > 0:
            self.journal.fill(oid, ts, symbol, side.value, result.qty, result.price, result.cost)
            self.risk.record_fill(symbol, side, result.qty, result.price, ts)
            log.info(
                "paper_fill", symbol=symbol, side=side.value, qty=result.qty, price=result.price
            )
        return result

    def _close(self, sig: ExitSignal, ref_price: float, ts: datetime, volume: int | None) -> None:
        side = Side.SELL if sig.qty > 0 else Side.BUY
        pos = self.risk.positions.get(sig.symbol)
        qty = abs(pos.qty) if pos else abs(sig.qty)
        self.journal.event(ts, "exit", f"{sig.symbol} {sig.reason}")
        self.submit(sig.symbol, side, qty, ref_price, ts, volume, source=sig.reason)

    # ----- time and price handling -----
    def on_time(self, ts: datetime, volumes: dict[str, int] | None = None) -> None:
        """Apply halts and square-off: liquidate whatever the risk engine asks to close."""
        for sig in self.risk.on_time(ts, self.equity()):
            if sig.symbol in self.risk.positions:
                price = self.prices.get(sig.symbol, sig.trigger_price)
                self._close(sig, price, ts, (volumes or {}).get(sig.symbol))

    def on_bar(self, ts: datetime, symbol: str, bar: Bar) -> None:
        """Process one OHLC bar for a symbol: stops/targets inside the bar, then the close mark."""
        pos = self.risk.positions.get(symbol)
        if pos is not None:
            hit = bar_exit(pos.qty, pos.stop_price, pos.target_price, bar.open, bar.high, bar.low)
            if hit is not None:
                reason, price = hit
                sig = ExitSignal(symbol, reason, price, pos.qty)
                self.prices[symbol] = price
                self._close(sig, price, ts, bar.volume)
        if math.isfinite(bar.close) and bar.close > 0:
            self.prices[symbol] = bar.close
            self.risk.last_price[symbol] = bar.close

    # ----- portfolio helpers -----
    def rebalance(
        self,
        targets: dict[str, float],
        prices: dict[str, float],
        ts: datetime,
        volumes: dict[str, int] | None = None,
    ) -> None:
        """Move holdings toward target weights: sells first, then buys (whole shares)."""
        equity = self.equity()
        want = {
            s: int(w * equity // prices[s]) for s, w in targets.items() if s in prices and w > 0
        }
        held = {s: p.qty for s, p in self.risk.positions.items()}
        for sym, qty in held.items():
            delta = want.get(sym, 0) - qty
            if delta < 0 and sym in prices:
                self.submit(
                    sym, Side.SELL, -delta, prices[sym], ts, (volumes or {}).get(sym), "rebalance"
                )
        for sym, target in want.items():
            delta = target - self.risk.positions[sym].qty if sym in self.risk.positions else target
            if delta > 0:
                self.submit(
                    sym, Side.BUY, delta, prices[sym], ts, (volumes or {}).get(sym), "rebalance"
                )

    def filled(self, result: FillResult | None) -> bool:
        return result is not None and result.status in (OrderStatus.FILLED, OrderStatus.PARTIAL)
