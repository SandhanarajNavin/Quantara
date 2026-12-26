from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.paper.broker import OrderStatus, PaperBroker
from quantara.paper.port import (
    BrokerPort,
    KiteBrokerAdapter,
    LiveTradingDisabled,
    PaperBrokerAdapter,
    require_paper,
)
from quantara.risk.engine import Side

SRC = Path(__file__).resolve().parents[2] / "src" / "quantara"
TS = datetime(2026, 1, 5, 10, 0)


def test_paper_adapter_fills_and_is_not_live() -> None:
    port: BrokerPort = PaperBrokerAdapter(
        PaperBroker(1_000_000.0, CncCostModel(load_cost_schedule()))
    )
    assert require_paper(port) is port
    res = port.place_order("TCS", Side.BUY, 10, 100.0, TS)
    assert res.status in (OrderStatus.FILLED, OrderStatus.PARTIAL)
    assert res.qty > 0


def test_kite_adapter_cannot_place_orders() -> None:
    kite = KiteBrokerAdapter()
    with pytest.raises(LiveTradingDisabled):
        kite.place_order("TCS", Side.BUY, 1, 100.0, TS)
    with pytest.raises(LiveTradingDisabled):
        require_paper(kite)


def test_no_real_order_path_in_source() -> None:
    """No source file may import the Kite SDK or call a Kite order endpoint."""
    banned = ("kiteconnect", "place_order(variety", "/orders/regular", "/orders/")
    offenders = []
    for path in SRC.rglob("*.py"):
        if path.name == "port.py" or ("intraday" in path.parts and path.name == "kite.py"):
            # kite.py is the read-only data client; checked separately below
            continue
        text = path.read_text(encoding="utf-8")
        offenders += [f"{path.name}: {b}" for b in banned if b in text]
    assert offenders == []


def test_kite_data_client_has_no_order_calls() -> None:
    text = (SRC / "intraday" / "kite.py").read_text(encoding="utf-8").lower()
    for word in ("/orders", "place_order", "kiteconnect", "modify_order", "cancel_order"):
        assert word not in text
