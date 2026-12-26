from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import polars as pl
import pytest

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.backtest.intraday import run_intraday
from quantara.core.paths import CONFIG_DIR
from quantara.risk import load_limits

SCHED = load_cost_schedule(CONFIG_DIR / "costs" / "mis_charges.yaml")
FREE = CncCostModel(
    replace(
        SCHED,
        brokerage_pct=0,
        brokerage_flat_per_order=0,
        stt_buy=0,
        stt_sell=0,
        exchange_txn=0,
        sebi_fee=0,
        stamp_duty_buy=0,
        gst=0,
        slippage=0,
    )
)
NET = CncCostModel(SCHED)


def day_bars(
    day: tuple[int, int, int] = (2026, 12, 28),
    closes: list[float] | None = None,
    symbol: str = "AAA",
    vol: int = 1_000_000,
):
    """Seven hourly bars 09:15..15:15; open of each bar = previous close."""
    closes = closes or [100.0] * 7
    out, prev = [], closes[0]
    for i, c in enumerate(closes):
        ts = datetime(*day, 9, 15) + timedelta(hours=i)
        out.append((symbol, ts, prev, max(prev, c), min(prev, c), c, vol))
        prev = c
    return pl.DataFrame(
        out, schema=["symbol", "ts", "open", "high", "low", "close", "volume"], orient="row"
    )


def signal(ts, symbol="AAA"):
    return pl.DataFrame({"symbol": [symbol], "ts": [ts], "strength": [0.01]})


NO_SIGNALS = pl.DataFrame(
    schema={"symbol": pl.String, "ts": pl.Datetime("us"), "strength": pl.Float64}
)


def test_no_signals_means_no_trades_and_flat_equity():
    r = run_intraday(day_bars(), NO_SIGNALS, load_limits(), NET, 1_000_000.0)
    assert r.fills == [] and r.final_equity == pytest.approx(1_000_000.0)


def test_entry_is_at_next_bar_open_and_square_off_closes_at_1515_open():
    closes = [100.0, 100.0, 101.0, 101.2, 101.4, 101.5, 101.5]
    bars = day_bars(closes=closes)
    r = run_intraday(bars, signal(datetime(2026, 12, 28, 10, 15)), load_limits(), FREE, 1_000_000.0)
    buys = [f for f in r.fills if f["side"] == "BUY"]
    sells = [f for f in r.fills if f["side"] == "SELL"]
    assert len(buys) == 1 and len(sells) == 1
    assert buys[0]["ts"].startswith("2026-12-28T11:15")  # signal at 10:15 bar -> 11:15 open
    assert buys[0]["price"] == pytest.approx(100.0)  # 11:15 bar open = 10:15 close
    assert sells[0]["ts"].startswith("2026-12-28T15:15")  # forced square-off at the open
    qty = buys[0]["qty"]
    assert qty == 1000  # 10% of 1,000,000 at Rs 100
    assert r.final_equity == pytest.approx(
        1_000_000.0 + qty * (101.5 - 100.0)
    )  # opens: 15:15 bar open


def test_stop_loss_inside_the_bar_is_taken_at_the_stop():
    closes = [100.0, 100.0, 100.0, 98.0, 98.0, 98.0, 98.0]  # 12:15 bar drops through -1% stop
    bars = day_bars(closes=closes)
    r = run_intraday(bars, signal(datetime(2026, 12, 28, 10, 15)), load_limits(), FREE, 1_000_000.0)
    sell = next(f for f in r.fills if f["side"] == "SELL")
    assert sell["price"] == pytest.approx(99.0)
    assert r.final_equity == pytest.approx(1_000_000.0 - 1000 * 1.0)


def test_costs_make_a_flat_round_trip_lose_money():
    bars = day_bars()
    r = run_intraday(bars, signal(datetime(2026, 12, 28, 10, 15)), load_limits(), NET, 1_000_000.0)
    assert r.total_costs > 0 and r.final_equity < 1_000_000.0
    assert r.final_equity == pytest.approx(
        1_000_000.0 - r.total_costs - 1000 * 100 * 2 * NET.slippage, rel=1e-6
    )


def test_late_signal_cannot_enter_after_the_cutoff_and_positions_are_flat_each_night():
    r = run_intraday(
        day_bars(), signal(datetime(2026, 12, 28, 14, 15)), load_limits(), NET, 1_000_000.0
    )
    assert r.fills == []  # next bar is 15:15, after the 15:00 entry cutoff
    two = pl.concat([day_bars(), day_bars(day=(2026, 12, 29))])
    sig = pl.concat([signal(datetime(2026, 12, 28, 9, 15)), signal(datetime(2026, 12, 29, 9, 15))])
    r2 = run_intraday(two, sig, load_limits(), NET, 1_000_000.0)
    assert float(r2.equity["positions_value"][-1]) == 0.0 and r2.equity.height == 2
