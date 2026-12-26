"""Deterministic risk engine: the last word on every order, independent of any model.

Design rules
- Fail closed: invalid input, unknown state or any internal error rejects the order.
- No wall clock and no I/O except the injected kill-switch callable; time comes from the caller,
  so every decision replays identically in a backtest and in live trading.
- Halts latch. After a halt only orders that reduce an existing position are approved.
- Exits are signals; the executor places them. Stop and target prices are fixed at entry.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

import structlog

from quantara.risk.limits import RiskLimits

log = structlog.get_logger("risk")


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


@dataclass(frozen=True)
class OrderIntent:
    symbol: str
    side: Side
    qty: int
    price: float  # price used to value the order (limit price or last trade)
    ts: datetime


@dataclass(frozen=True)
class Decision:
    approved: bool
    reasons: tuple[str, ...] = ()
    reduce_only: bool = False


@dataclass(frozen=True)
class ExitSignal:
    symbol: str
    reason: str
    trigger_price: float
    qty: int  # signed position size to close (positive = sell to close a long)


@dataclass
class Position:
    symbol: str
    qty: int  # signed: positive long, negative short
    avg_price: float
    entry_ts: datetime
    stop_price: float
    target_price: float


class RiskEngine:
    def __init__(
        self,
        limits: RiskLimits,
        start_equity: float,
        started_at: datetime,
        kill_switch: Callable[[], bool] | None = None,
    ) -> None:
        if start_equity <= 0:
            raise ValueError("start_equity must be positive")
        self.limits = limits
        self.start_equity = start_equity
        self.started_at = started_at
        self._kill_switch = kill_switch or (lambda: False)
        self.positions: dict[str, Position] = {}
        self.last_price: dict[str, float] = {}
        self.realized_pnl = 0.0
        self.orders_approved = 0
        self.halt_reason: str | None = None
        self._kill_latched = False

    # ----- state -----
    @property
    def halted(self) -> bool:
        return self.halt_reason is not None

    def _halt(self, reason: str, ts: datetime) -> None:
        if self.halt_reason is None:
            self.halt_reason = reason
            log.warning("risk_halt", reason=reason, ts=ts.isoformat())

    def _poll_kill_switch(self, ts: datetime) -> None:
        if not self._kill_latched:
            try:
                tripped = self._kill_switch()
            except Exception:  # an unreadable kill switch must stop trading, not allow it
                tripped = True
            if tripped:
                self._kill_latched = True
        if self._kill_latched:
            self._halt("kill_switch", ts)

    def clear_kill_switch(self) -> None:
        """Explicit human action. Refuses while the switch itself is still on."""
        if self._kill_switch():
            raise RuntimeError("kill switch is still active")
        self._kill_latched = False
        if self.halt_reason == "kill_switch":
            self.halt_reason = None

    def new_day(self, equity: float) -> None:
        """Reset day counters and day halts. A tripped kill switch stays latched."""
        if equity <= 0:
            raise ValueError("equity must be positive")
        self.start_equity = equity
        self.realized_pnl = 0.0
        self.orders_approved = 0
        if not self._kill_latched:
            self.halt_reason = None

    def _value(self, symbol: str, pos: Position) -> float:
        return abs(pos.qty) * self.last_price.get(symbol, pos.avg_price)

    def gross_exposure(self) -> float:
        return sum(self._value(s, p) for s, p in self.positions.items())

    # ----- pre-trade checks -----
    def check_order(self, intent: OrderIntent, equity: float) -> Decision:
        try:
            decision = self._check_order(intent, equity)
        except Exception as exc:  # fail closed
            log.error("risk_check_error", error=repr(exc), symbol=intent.symbol)
            return Decision(False, (f"internal_error:{type(exc).__name__}",))
        if decision.approved:
            self.orders_approved += 1
        else:
            log.info("order_rejected", symbol=intent.symbol, reasons=decision.reasons)
        return decision

    def _check_order(self, o: OrderIntent, equity: float) -> Decision:
        bad = []
        if not isinstance(o.qty, int) or o.qty <= 0:
            bad.append("invalid_qty")
        if not (isinstance(o.price, (int, float)) and math.isfinite(o.price) and o.price > 0):
            bad.append("invalid_price")
        if not (math.isfinite(equity) and equity > 0):
            bad.append("invalid_equity")
        if bad:
            return Decision(False, tuple(bad))

        self._poll_kill_switch(o.ts)
        signed = o.qty if o.side == Side.BUY else -o.qty
        pos = self.positions.get(o.symbol)
        cur = pos.qty if pos else 0
        new = cur + signed

        # an order that only shrinks an existing position is always allowed: it lowers risk
        if cur != 0 and abs(new) < abs(cur) and (new == 0 or (new > 0) == (cur > 0)):
            return Decision(True, reduce_only=True)

        reasons: list[str] = []
        lim = self.limits
        if self.halted:
            reasons.append(f"halted:{self.halt_reason}")
        t = o.ts.time()
        if not lim.session_open <= t < lim.entry_cutoff:
            reasons.append("outside_entry_window")
        if new < 0 and not lim.allow_short:
            reasons.append("short_not_allowed")
        band = lim.price_bands.get(o.symbol)
        if band and not band[0] <= o.price <= band[1]:
            reasons.append("price_outside_band")
        if self.orders_approved >= lim.max_orders_per_day:
            reasons.append("max_orders_per_day")
        if cur == 0 and len(self.positions) >= lim.max_open_positions:
            reasons.append("max_open_positions")
        if abs(new) * o.price > lim.max_position_pct * equity:
            reasons.append("max_position_size")
        others = sum(self._value(s, p) for s, p in self.positions.items() if s != o.symbol)
        if others + abs(new) * o.price > lim.max_gross_exposure_pct * equity:
            reasons.append("max_gross_exposure")
        return Decision(not reasons, tuple(reasons))

    # ----- fills -----
    def record_fill(self, symbol: str, side: Side, qty: int, price: float, ts: datetime) -> None:
        if qty <= 0 or not math.isfinite(price) or price <= 0:
            raise ValueError("fill needs a positive qty and a finite positive price")
        self.last_price[symbol] = price
        signed = qty if side == Side.BUY else -qty
        pos = self.positions.get(symbol)
        if pos is None:
            self._open(symbol, signed, price, ts)
            return
        cur = pos.qty
        if (cur > 0) == (signed > 0):  # adding: average the price, re-derive stop and target
            total = cur + signed
            avg = (pos.avg_price * abs(cur) + price * abs(signed)) / abs(total)
            self._open(symbol, total, avg, pos.entry_ts)
            return
        closing = min(abs(signed), abs(cur))
        direction = 1 if cur > 0 else -1
        self.realized_pnl += direction * (price - pos.avg_price) * closing
        remaining = cur + signed
        if remaining == 0:
            del self.positions[symbol]
        elif (remaining > 0) == (cur > 0):
            pos.qty = remaining
        else:  # flipped through zero: the excess opens a new position the other way
            self._open(symbol, remaining, price, ts)

    def _open(self, symbol: str, qty: int, avg: float, ts: datetime) -> None:
        lim = self.limits
        if qty > 0:
            stop, target = avg * (1 - lim.stop_loss_pct), avg * (1 + lim.take_profit_pct)
        else:
            stop, target = avg * (1 + lim.stop_loss_pct), avg * (1 - lim.take_profit_pct)
        self.positions[symbol] = Position(symbol, qty, avg, ts, stop, target)

    # ----- monitoring -----
    def on_tick(self, symbol: str, price: float, ts: datetime) -> list[ExitSignal]:
        """Feed every price update. Returns exits for stop, target and band breaches."""
        if not (math.isfinite(price) and price > 0):
            return []  # ignore garbage ticks; time-based checks still run in on_time
        self.last_price[symbol] = price
        pos = self.positions.get(symbol)
        if pos is None:
            return []
        long = pos.qty > 0
        reason = None
        if (long and price <= pos.stop_price) or (not long and price >= pos.stop_price):
            reason = "stop_loss"
        else:
            band = self.limits.price_bands.get(symbol)
            if band and not band[0] <= price <= band[1]:
                reason = "band_breach"
            elif (long and price >= pos.target_price) or (not long and price <= pos.target_price):
                reason = "take_profit"
        if reason is None:
            return []
        log.info("exit_signal", symbol=symbol, reason=reason, price=price)
        return [ExitSignal(symbol, reason, price, pos.qty)]

    def on_time(self, ts: datetime, equity: float) -> list[ExitSignal]:
        """Call regularly (each bar or tick batch). Applies halts and the 15:15 square-off.

        Returns liquidation signals for every open position once the engine is halted or the
        square-off time has passed. The signals repeat on every call until positions are closed.
        """
        self._poll_kill_switch(ts)
        lim = self.limits
        if math.isfinite(equity) and equity > 0:
            day_pnl = equity - self.start_equity
            if day_pnl <= -lim.daily_loss_limit_pct * self.start_equity:
                self._halt("daily_loss_limit", ts)
            elif (
                lim.daily_profit_target_pct is not None
                and day_pnl >= lim.daily_profit_target_pct * self.start_equity
            ):
                self._halt("daily_profit_target", ts)
        else:
            self._halt("invalid_equity", ts)
        if lim.time_limit_minutes is not None and ts - self.started_at >= timedelta(
            minutes=lim.time_limit_minutes
        ):
            self._halt("time_limit", ts)
        reason = self.halt_reason
        if reason is None and ts.time() >= lim.square_off:
            reason = "square_off"
        if reason is None:
            return []
        return [
            ExitSignal(s, reason, self.last_price.get(s, p.avg_price), p.qty)
            for s, p in self.positions.items()
        ]


def bar_exit(
    qty: int, stop: float, target: float, o: float, h: float, low: float
) -> tuple[str, float] | None:
    """Exit for a position inside one OHLC bar: (reason, fill price) or None.

    Conservative on purpose: a gap through the stop fills at the open (worse than the stop),
    and if a bar touches both stop and target the stop is assumed to have come first.
    """
    if qty > 0:
        if o <= stop:
            return "stop_loss", o
        if o >= target:
            return "take_profit", o
        if low <= stop:
            return "stop_loss", stop
        if h >= target:
            return "take_profit", target
    elif qty < 0:
        if o >= stop:
            return "stop_loss", o
        if o <= target:
            return "take_profit", o
        if h >= stop:
            return "stop_loss", stop
        if low <= target:
            return "take_profit", target
    return None
