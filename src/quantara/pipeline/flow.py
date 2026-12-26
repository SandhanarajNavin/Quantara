"""Prefect flow wrapping the daily step. All logic lives in `daily.py`; this adds scheduling,
retries and run history only, so the core stays testable without Prefect."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from quantara.core.paths import DATA_DIR

os.environ.setdefault("PREFECT_HOME", str(DATA_DIR / ".prefect"))

from prefect import flow, task

from quantara.data.ingest import backfill
from quantara.data.store import DataStore
from quantara.data.universe import load_universe
from quantara.paper import PaperJournal
from quantara.pipeline.daily import DailyReport, run_daily

LIVE_JOURNAL = DATA_DIR / "paper" / "live.sqlite"


@task(retries=2, retry_delay_seconds=60)
def refresh_data(start: date = date(2016, 1, 1)) -> int:
    total = 0
    for universe in ("nifty50", "nifty50_pit_extra"):
        report = backfill(load_universe(universe), start)
        report.write()
        total += len(report.clean_symbols)
    return total


@task
def daily_step(asof: date, journal_path: Path) -> DailyReport:
    journal = PaperJournal(journal_path)
    journal.set_meta("mode", "live_paper")
    try:
        return run_daily(DataStore(), journal, asof)
    finally:
        journal.close()


@flow(name="quantara-daily-paper")
def daily_flow(asof: date | None = None, refresh: bool = True, journal_path: Path = LIVE_JOURNAL):
    store = DataStore()
    if refresh:
        refresh_data()
    day = asof or max(store.read_clean("NIFTY50")["date"].to_list())
    return daily_step(day, journal_path)
