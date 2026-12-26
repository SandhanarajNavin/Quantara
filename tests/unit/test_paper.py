from __future__ import annotations

from datetime import datetime

import pytest

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.core.paths import CONFIG_DIR
from quantara.paper import Bar, OrderStatus, PaperBroker, PaperExecutor, PaperJournal
from quantara.risk import RiskEngine, Side, load_limits

TS = datetime(2026, 12, 28, 10, 0)


def cost_model() -> CncCostModel:
    return CncCostModel(load_cost_schedule(CONFIG_DIR / "costs" / "mis_charges.yaml"))


def broker(cash=1_000_000.0, **kw) -> PaperBroker:
    return PaperBroker(cash, cost_model(), **kw)


def executor(cash=1_000_000.0, **kw) -> PaperExecutor:
    risk = RiskEngine(load_limits(), cash, datetime(2026, 12, 28, 9, 15))
    return PaperExecutor(broker(cash, **kw), risk, PaperJournal())


def test_buy_applies_slippage_costs_and_updates_cash():
    b = broker()
    r = b.execute("AAA", Side.BUY, 100, 100.0, TS)
    assert r.status == OrderStatus.FILLED and r.qty == 100
    assert r.price == pytest.approx(100.0 * (1 + b.cost_model.slippage))
    assert b.cash == pytest.approx(1_000_000.0 - r.qty * r.price - r.cost)
    assert b.holdings == {"AAA": 100} and r.cost > 0


def test_sell_round_trip_loses_exactly_costs_and_slippage_on_flat_price():
    b = broker()
    b.execute("AAA", Side.BUY, 100, 100.0, TS)
    b.execute("AAA", Side.SELL, 100, 100.0, TS)
    assert b.holdings == {}
    assert b.cash < 1_000_000.0
    assert b.cash == pytest.approx(
        1_000_000.0 - 100 * 100.0 * 2 * b.cost_model.slippage - b.total_costs, rel=1e-9
    )


def test_volume_cap_gives_partial_fill():
    b = broker(max_participation=0.10)
    r = b.execute("AAA", Side.BUY, 500, 100.0, TS, bar_volume=1000)
    assert r.status == OrderStatus.PARTIAL and r.qty == 100 and r.reason == "volume_cap"
    assert b.execute("AAA", Side.BUY, 5, 100.0, TS, bar_volume=0).reason == "no_volume"


def test_insufficient_cash_reduces_or_rejects():
    b = broker(cash=10_050.0)
    r = b.execute("AAA", Side.BUY, 200, 100.0, TS)
    assert (
        r.status == OrderStatus.PARTIAL and r.qty == 100 and b.cash >= 0
    )  # 101 shares would cost over 10,106
    poor = broker(cash=50.0)
    assert poor.execute("AAA", Side.BUY, 1, 100.0, TS).reason == "insufficient_cash"


def test_cannot_sell_what_is_not_held_and_is_capped_to_holdings():
    b = broker()
    assert b.execute("AAA", Side.SELL, 5, 100.0, TS).status == OrderStatus.REJECTED
    b.execute("AAA", Side.BUY, 10, 100.0, TS)
    r = b.execute("AAA", Side.SELL, 50, 100.0, TS)
    assert r.qty == 10 and r.reason == "capped_to_holdings" and b.holdings == {}


@pytest.mark.parametrize("qty,price", [(0, 100.0), (-1, 100.0), (5, 0.0), (5, float("nan"))])
def test_invalid_orders_are_rejected(qty, price):
    assert broker().execute("AAA", Side.BUY, qty, price, TS).status == OrderStatus.REJECTED


def test_executor_journals_risk_rejections():
    ex = executor()
    assert ex.submit("AAA", Side.BUY, 5000, 100.0, TS) is None  # 500k > 10% of equity
    rows = ex.journal.rows("orders")
    assert rows[0]["status"] == "REJECTED" and "max_position_size" in rows[0]["reason"]
    assert ex.broker.holdings == {}


def test_executor_fill_updates_broker_risk_and_journal():
    ex = executor()
    r = ex.submit("AAA", Side.BUY, 500, 100.0, TS)
    assert ex.filled(r)
    assert ex.risk.positions["AAA"].qty == 500
    assert ex.journal.rows("fills")[0]["qty"] == 500
    assert ex.journal.rows("orders")[0]["status"] == "FILLED"


def test_stop_loss_inside_a_bar_exits_at_stop_and_gap_exits_at_open():
    ex = executor()
    ex.submit("AAA", Side.BUY, 500, 100.0, TS)
    stop = ex.risk.positions["AAA"].stop_price
    ex.on_bar(datetime(2026, 12, 28, 11, 0), "AAA", Bar(100.0, 100.5, stop - 0.5, 99.2, 10_000))
    assert "AAA" not in ex.broker.holdings
    sell = ex.journal.rows("fills")[0]
    assert sell["side"] == "SELL" and sell["price"] == pytest.approx(
        stop * (1 - ex.broker.cost_model.slippage)
    )

    ex2 = executor()
    ex2.submit("BBB", Side.BUY, 500, 100.0, TS)
    ex2.on_bar(datetime(2026, 12, 28, 11, 0), "BBB", Bar(95.0, 96.0, 94.0, 95.5, 10_000))  # gap
    assert ex2.journal.rows("fills")[0]["price"] == pytest.approx(
        95.0 * (1 - ex2.broker.cost_model.slippage)
    )


def test_square_off_and_halt_liquidate_through_the_executor():
    ex = executor()
    ex.submit("AAA", Side.BUY, 500, 100.0, TS)
    ex.submit("BBB", Side.BUY, 300, 50.0, TS)
    ex.on_time(datetime(2026, 12, 28, 15, 15))
    assert ex.broker.holdings == {} and ex.risk.positions == {}
    srcs = {r["source"] for r in ex.journal.rows("orders") if r["side"] == "SELL"}
    assert srcs == {"square_off"}


def test_daily_loss_halt_liquidates_and_blocks_reentry():
    ex = executor()
    ex.submit("AAA", Side.BUY, 1000, 100.0, TS)  # 100k position
    ex.prices["AAA"] = 70.0  # -30k on 1M equity = -3% (limit 2%)
    ex.on_time(datetime(2026, 12, 28, 11, 0))
    assert ex.broker.holdings == {} and ex.risk.halted
    assert ex.submit("BBB", Side.BUY, 10, 100.0, datetime(2026, 12, 28, 11, 5)) is None


def test_rebalance_sells_first_then_buys_whole_shares():
    ex = executor()
    ts = datetime(2026, 12, 28, 9, 20)
    ex.rebalance({"A": 0.1, "B": 0.1}, {"A": 100.0, "B": 250.0}, ts)
    assert ex.broker.holdings["A"] == pytest.approx(1000, abs=5)  # 10% of 1M / 100
    ex.rebalance({"B": 0.1}, {"A": 100.0, "B": 250.0}, ts)
    assert "A" not in ex.broker.holdings and "B" in ex.broker.holdings


def test_equity_snapshot_matches_cash_plus_positions():
    ex = executor()
    ex.submit("AAA", Side.BUY, 500, 100.0, TS)
    ex.prices["AAA"] = 110.0
    ex.snapshot(TS)
    row = ex.journal.rows("equity")[0]
    assert row["equity"] == pytest.approx(row["cash"] + 500 * 110.0)
