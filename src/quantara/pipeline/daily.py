"""One daily step of the swing paper-trading account. Plain functions; Prefect only schedules them.

Per trading day D (run after the close, once data for D is in the store):
  1. rebuild the account from the journal and mark it at the previous close,
  2. execute the targets decided on an earlier day at D's open (decide at close, fill next open),
  3. apply stops against D's bar, then daily halts, then snapshot equity,
  4. at month end, train on purged data, score the point-in-time universe, store new targets.
Re-running a day that was already processed does nothing.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import structlog

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.core.paths import CONFIG_DIR, RUNS_DIR
from quantara.data.membership import load_spells, members_on
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK
from quantara.paper import Bar, PaperJournal
from quantara.pipeline.decision import Decision, compute_targets
from quantara.pipeline.state import restore_executor
from quantara.risk import load_limits

log = structlog.get_logger("pipeline")

START_CASH = 1_000_000.0


@dataclass
class DailyReport:
    asof: str
    skipped: bool = False
    equity: float = 0.0
    cash: float = 0.0
    positions: dict[str, int] = field(default_factory=dict)
    executed_targets_from: str | None = None
    new_targets: dict[str, float] = field(default_factory=dict)
    halted: str | None = None
    orders_today: int = 0

    def to_json(self) -> str:
        return json.dumps(self.__dict__, indent=2)


def next_weekday(d: date) -> date:
    n = d + timedelta(days=1)
    while n.weekday() >= 5:
        n += timedelta(days=1)
    return n


def should_decide(day: date, last_decision: date | None) -> bool:
    """Month-end decision, with a catch-up if a month was missed (holidays, downtime)."""
    if last_decision is None:
        return True
    months = (day.year * 12 + day.month) - (last_decision.year * 12 + last_decision.month)
    if months >= 2:
        return True
    return months == 1 and next_weekday(day).month != day.month


def _bars_for(store: DataStore, symbols: list[str], day: date) -> dict[str, dict]:
    if not symbols:
        return {}
    df = store.read_ohlcv(symbols, start=day, end=day)
    return {r["symbol"]: r for r in df.iter_rows(named=True)}


def _prev_close(store: DataStore, symbols: list[str], day: date) -> dict[str, float]:
    if not symbols:
        return {}
    df = store.read_ohlcv(symbols, start=day - timedelta(days=10), end=day - timedelta(days=1))
    if df.is_empty():
        return {}
    last = df.sort("date").group_by("symbol").agg(pl.col("close").last())
    return dict(zip(last["symbol"].to_list(), last["close"].to_list(), strict=True))


class StaleDataError(RuntimeError):
    """The store does not hold a full set of bars for the requested day."""


def check_data_fresh(
    store: DataStore, asof: date, held: list[str], min_coverage: float = 0.9
) -> None:
    """Refuse to trade on a day where many relevant symbols have no bar (partial refresh)."""
    expected = (members_on(load_spells(), asof) & set(store.symbols())) | set(held)
    if not expected:
        return
    have = set(store.read_ohlcv(sorted(expected), start=asof, end=asof)["symbol"].to_list())
    coverage = len(have & expected) / len(expected)
    if coverage < min_coverage:
        missing = sorted(expected - have)
        raise StaleDataError(
            f"only {coverage:.0%} of {len(expected)} relevant symbols have a bar on {asof}; "
            f"missing e.g. {missing[:5]}. Refresh the data first."
        )


def run_daily(
    store: DataStore,
    journal: PaperJournal,
    asof: date,
    *,
    n_positions: int = 10,
    cost_model: CncCostModel | None = None,
    start_cash: float = START_CASH,
    decide: bool = True,
    decision_fn=compute_targets,
    reviewer: Callable[[Decision], tuple[Decision, dict[str, str]]] | None = None,
    report_dir: Path | None = RUNS_DIR,
) -> DailyReport:
    last_run = journal.get_meta("last_run_date")
    if last_run is not None and date.fromisoformat(last_run) >= asof:
        return DailyReport(asof=asof.isoformat(), skipped=True)

    cost_model = cost_model or CncCostModel(load_cost_schedule())
    limits = load_limits(CONFIG_DIR / "risk" / "swing.yaml")
    ex = restore_executor(
        journal, limits, cost_model, start_cash, datetime.combine(asof, datetime.min.time())
    )
    report = DailyReport(asof=asof.isoformat())

    held = sorted(ex.broker.holdings)
    check_data_fresh(store, asof, held)
    pending_raw = journal.get_meta("pending_targets")
    pending = json.loads(pending_raw) if pending_raw else None
    want = sorted(set(held) | set(pending["targets"] if pending else []))
    bars = _bars_for(store, want, asof)
    for sym, close in _prev_close(store, held, asof).items():
        ex.prices[sym] = close
        ex.risk.last_price[sym] = close
    ex.risk.new_day(ex.equity())
    orders_before = len(journal.rows("orders", 10**7))

    # 2. execute earlier decisions at today's open
    if pending and date.fromisoformat(pending["decision_date"]) < asof:
        ts_open = datetime.combine(asof, datetime.min.time()).replace(hour=9, minute=20)
        px = {s: r["open"] for s, r in bars.items() if r["volume"] > 0}
        vols = {s: r["volume"] for s, r in bars.items()}
        ex.rebalance(pending["targets"], px, ts_open, vols)
        journal.event(ts_open, "rebalance", json.dumps(pending["targets"]))
        journal.set_meta("pending_targets", "")
        report.executed_targets_from = pending["decision_date"]

    # 3. stops against today's bar, then halts and the equity mark
    ts_close = datetime.combine(asof, datetime.min.time()).replace(hour=15, minute=25)
    for sym in sorted(ex.broker.holdings):
        r = bars.get(sym) or _bars_for(store, [sym], asof).get(sym)
        if r is not None:
            ex.on_bar(ts_close, sym, Bar(r["open"], r["high"], r["low"], r["close"], r["volume"]))
    ex.on_time(ts_close)
    ex.snapshot(ts_close.replace(hour=15, minute=30))
    report.halted = ex.risk.halt_reason

    # 4. new decision at month end
    last_dec = journal.get_meta("last_decision_date")
    if decide and should_decide(asof, date.fromisoformat(last_dec) if last_dec else None):
        d: Decision = decision_fn(store, asof, n=n_positions)
        if reviewer is not None:  # veto-only: may remove names, can never add or resize
            d, vetoed = reviewer(d)
            if vetoed:
                journal.event(ts_close, "veto", json.dumps(vetoed))
        journal.set_meta(
            "pending_targets", json.dumps({"decision_date": asof.isoformat(), "targets": d.targets})
        )
        journal.set_meta("last_decision_date", asof.isoformat())
        journal.event(
            ts_close,
            "decision",
            json.dumps(
                {"targets": d.targets, "train_rows": d.n_train_rows, "candidates": d.n_candidates}
            ),
        )
        report.new_targets = d.targets

    journal.set_meta("last_run_date", asof.isoformat())
    report.equity = ex.equity()
    report.cash = ex.broker.cash
    report.positions = dict(ex.broker.holdings)
    report.orders_today = len(journal.rows("orders", 10**7)) - orders_before
    if report_dir is not None:
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / f"daily_report_{asof.isoformat()}.json").write_text(
            report.to_json(), encoding="utf-8"
        )
    log.info("daily_run", asof=asof.isoformat(), equity=report.equity, orders=report.orders_today)
    return report


def trading_days(store: DataStore, start: date, end: date) -> list[date]:
    idx = store.read_clean(BENCHMARK.symbol).filter(pl.col("date").is_between(start, end))
    return idx["date"].to_list()
