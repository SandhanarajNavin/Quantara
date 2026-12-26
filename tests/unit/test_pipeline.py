from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.data.schema import OHLCV_SCHEMA
from quantara.data.store import DataStore
from quantara.paper import PaperJournal
from quantara.pipeline.daily import next_weekday, run_daily, should_decide
from quantara.pipeline.decision import Decision
from quantara.pipeline.state import restore_executor
from quantara.risk import Side, load_limits


def test_should_decide_month_end_and_catch_up():
    assert should_decide(date(2026, 3, 10), None)  # first ever run
    last = date(2026, 1, 30)
    assert not should_decide(date(2026, 2, 20), last)  # mid-month
    assert should_decide(date(2026, 2, 27), last)  # Friday before a weekend month change
    assert not should_decide(date(2026, 1, 30), date(2026, 1, 30))
    assert should_decide(date(2026, 3, 3), last)  # a month was missed: catch up
    assert next_weekday(date(2026, 2, 27)) == date(2026, 3, 2)  # Fri -> Mon


def _bars(symbol: str, days: list[date], rows: list[tuple]) -> pl.DataFrame:
    n = len(days)
    cols = {
        "symbol": [symbol] * n,
        "date": days,
        "open": [float(r[0]) for r in rows],
        "high": [float(r[1]) for r in rows],
        "low": [float(r[2]) for r in rows],
        "close": [float(r[3]) for r in rows],
        "adj_close": [float(r[3]) for r in rows],
        "volume": [1_000_000] * n,
        "dividends": [0.0] * n,
        "splits": [0.0] * n,
    }
    return pl.DataFrame(cols).cast(OHLCV_SCHEMA)  # type: ignore[arg-type]


@pytest.fixture
def store(tmp_path: Path) -> DataStore:
    s = DataStore(tmp_path)
    days = [date(2026, 12, 21) + timedelta(days=i) for i in range(5)]  # Mon..Fri
    rows = [
        (100, 101, 99, 100),  # Mon: decision day
        (100, 101, 99.5, 100.5),  # Tue: fill at the open (100)
        (100.5, 101, 100, 100.8),  # Wed
        (100.8, 101, 80, 85),  # Thu: crashes through the 12% stop (88)
        (85, 86, 84, 85),  # Fri
    ]
    s.write_clean("AAA", _bars("AAA", days, rows))
    return s


def fake_decision(store, asof, n=10):
    return Decision(
        asof=asof, targets={"AAA": 0.10}, scores={"AAA": 1.0}, n_train_rows=1, n_candidates=1
    )


def test_restore_reproduces_the_live_account(tmp_path: Path):
    j = PaperJournal(tmp_path / "a.sqlite")
    cost = CncCostModel(load_cost_schedule())
    limits = load_limits(Path(__file__).parents[2] / "config" / "risk" / "swing.yaml")
    ex = restore_executor(j, limits, cost, 1_000_000.0, datetime(2026, 12, 22, 9, 20))
    ex.submit("AAA", Side.BUY, 500, 100.0, datetime(2026, 12, 22, 9, 20))
    ex.submit("BBB", Side.BUY, 300, 50.0, datetime(2026, 12, 22, 9, 21))
    ex.submit("AAA", Side.SELL, 200, 105.0, datetime(2026, 12, 23, 9, 21))
    again = restore_executor(j, limits, cost, 1_000_000.0, datetime(2026, 12, 24, 9, 0))
    assert again.broker.holdings == ex.broker.holdings
    assert again.broker.cash == pytest.approx(ex.broker.cash)
    assert {s: p.qty for s, p in again.risk.positions.items()} == ex.broker.holdings
    assert again.risk.realized_pnl == pytest.approx(ex.risk.realized_pnl)


def test_daily_cycle_decide_then_fill_next_open_then_stop_out(store: DataStore, tmp_path: Path):
    j = PaperJournal(tmp_path / "b.sqlite")
    kw = {"decision_fn": fake_decision, "report_dir": None}
    r1 = run_daily(store, j, date(2026, 12, 21), **kw)
    assert r1.new_targets == {"AAA": 0.10} and r1.positions == {}  # decided, nothing bought yet

    r2 = run_daily(store, j, date(2026, 12, 22), decide=False, **kw)
    assert r2.executed_targets_from == "2026-12-21" and r2.positions["AAA"] > 0
    fill = j.fills_in_order()[0]
    slip = CncCostModel(load_cost_schedule()).slippage
    assert fill["price"] == pytest.approx(100.0 * (1 + slip))  # next day's open, plus slippage
    assert fill["ts"].startswith("2026-12-22T09:20")

    again = run_daily(store, j, date(2026, 12, 22), decide=False, **kw)
    assert again.skipped  # re-running a processed day does nothing
    assert len(j.fills_in_order()) == 1

    run_daily(store, j, date(2026, 12, 23), decide=False, **kw)
    r4 = run_daily(store, j, date(2026, 12, 24), decide=False, **kw)
    assert r4.positions == {}  # stopped out inside Thursday's bar
    sell = j.fills_in_order()[-1]
    assert sell["side"] == "SELL" and sell["price"] < 89.0
    assert j.rows("orders", 10)[0]["source"] == "stop_loss"


def test_equity_never_includes_unfilled_targets(store: DataStore, tmp_path: Path):
    j = PaperJournal(tmp_path / "c.sqlite")
    r = run_daily(store, j, date(2026, 12, 21), decision_fn=fake_decision, report_dir=None)
    assert r.equity == pytest.approx(1_000_000.0) and r.cash == pytest.approx(1_000_000.0)


def test_stale_partial_data_is_refused(tmp_path: Path):
    from quantara.pipeline.daily import StaleDataError, check_data_fresh

    s = DataStore(tmp_path)
    days = [date(2026, 12, 21), date(2026, 12, 22)]
    rows = [(100, 101, 99, 100), (100, 101, 99, 100)]
    s.write_clean("AAA", _bars("AAA", days, rows))
    s.write_clean("BBB", _bars("BBB", days[:1], rows[:1]))  # BBB has no bar on the 22nd
    check_data_fresh(s, days[0], ["AAA", "BBB"])
    with pytest.raises(StaleDataError):
        check_data_fresh(s, days[1], ["AAA", "BBB"])  # only 50% covered
    check_data_fresh(s, days[1], ["AAA", "BBB"], min_coverage=0.4)
