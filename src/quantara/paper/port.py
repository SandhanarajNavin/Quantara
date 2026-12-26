"""Broker port: the one interface order execution goes through.

Two adapters exist. `PaperBrokerAdapter` simulates fills. `KiteBrokerAdapter` is a deliberate
dead end: every call raises `LiveTradingDisabled`. There is no code path in this repository that
sends an order to a real broker, and `tests/unit/test_broker_port.py` fails if one appears
(a `kiteconnect` import, or a call to a Kite order endpoint).

Wiring real trading would need new code, a SEBI-compliance review and an explicit decision by
the owner. This module exists so the executor depends on an interface, not on a simulator.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from quantara.paper.broker import FillResult, PaperBroker
from quantara.risk.engine import Side


class LiveTradingDisabled(RuntimeError):
    """Raised by any adapter that would reach a real broker."""


class BrokerPort(Protocol):
    @property
    def is_live(self) -> bool: ...

    def place_order(
        self,
        symbol: str,
        side: Side,
        qty: int,
        ref_price: float,
        ts: datetime,
        bar_volume: int | None = None,
    ) -> FillResult: ...


class PaperBrokerAdapter:
    is_live = False

    def __init__(self, broker: PaperBroker) -> None:
        self.broker = broker

    def place_order(
        self,
        symbol: str,
        side: Side,
        qty: int,
        ref_price: float,
        ts: datetime,
        bar_volume: int | None = None,
    ) -> FillResult:
        return self.broker.execute(symbol, side, qty, ref_price, ts, bar_volume)


class KiteBrokerAdapter:
    """Placeholder for a Zerodha adapter. Intentionally cannot place an order."""

    is_live = True

    def place_order(
        self,
        symbol: str,
        side: Side,
        qty: int,
        ref_price: float,
        ts: datetime,
        bar_volume: int | None = None,
    ) -> FillResult:
        raise LiveTradingDisabled(
            "Live order placement is not implemented and is disabled by design."
        )


def require_paper(port: BrokerPort) -> BrokerPort:
    """Guard for entry points: refuse any adapter that reaches a real broker."""
    if port.is_live:
        raise LiveTradingDisabled("Refusing to run with a live broker adapter.")
    return port
