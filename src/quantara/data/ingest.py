"""Backfill and refresh of daily bars: fetch, store raw, clean, validate, store clean."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path

import polars as pl

from quantara.core.clock import IST, now_ist
from quantara.core.paths import RUNS_DIR
from quantara.data.calendar import TradingCalendar
from quantara.data.cleaning import drop_stale_non_trading_bars, flag_stale_bars
from quantara.data.corporate_actions import add_adj_factor
from quantara.data.manual_adjustments import (
    ManualAdjustment,
    apply_manual_adjustments,
    load_manual_adjustments,
)
from quantara.data.sources.yahoo import fetch_daily
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK, Instrument
from quantara.data.validation import Issue, load_confirmed_real_moves, validate_symbol

log = logging.getLogger(__name__)

# Yahoo can still revise a day's bar for a while after the close, so treat a bar as final
# only after this time.
FINALIZE_AFTER = time(18, 0)

Fetcher = Callable[[str, str, date, date | None], pl.DataFrame]


def default_fetcher(yahoo_symbol: str, symbol: str, start: date, end: date | None) -> pl.DataFrame:
    return fetch_daily(yahoo_symbol, symbol, start, end)


def drop_unfinalized_bar(df: pl.DataFrame, now: datetime | None = None) -> pl.DataFrame:
    """Remove today's bar if the session is not yet finalized (it would be partial)."""
    now = now or now_ist()
    local = now.astimezone(IST)
    if df.is_empty() or local.time() >= FINALIZE_AFTER:
        return df
    return df.filter(pl.col("date") < local.date())


@dataclass
class SymbolResult:
    symbol: str
    rows: int = 0
    first: str | None = None
    last: str | None = None
    fetch_error: str | None = None
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "rows": self.rows,
            "first": self.first,
            "last": self.last,
            "fetch_error": self.fetch_error,
            "issues": [i.to_dict() for i in self.issues],
        }


@dataclass
class IngestReport:
    start: str
    results: list[SymbolResult]

    @property
    def clean_symbols(self) -> list[str]:
        return [r.symbol for r in self.results if not r.fetch_error and not r.errors]

    def to_dict(self) -> dict[str, object]:
        return {
            "start": self.start,
            "generated_at": now_ist().isoformat(),
            "symbols": [r.to_dict() for r in self.results],
        }

    def write(self, path: Path | None = None) -> Path:
        path = path or RUNS_DIR / "validation_report.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path


def _fetch_one(
    inst: Instrument, start: date, store: DataStore, fetcher: Fetcher, now: datetime | None
) -> tuple[pl.DataFrame, str | None]:
    """Download one instrument and store the raw payload. Returns (bars, error)."""
    try:
        raw = fetcher(inst.yahoo_symbol, inst.symbol, start, None)
    except Exception as exc:
        log.error("fetch failed for %s: %s", inst.symbol, exc)
        return pl.DataFrame(), str(exc)
    store.write_raw(inst.symbol, raw)
    return add_adj_factor(drop_unfinalized_bar(raw, now)), None


def _validate_and_store(
    inst: Instrument,
    bars: pl.DataFrame,
    fetch_error: str | None,
    store: DataStore,
    calendar: TradingCalendar,
    adjustments: list[ManualAdjustment],
    *,
    is_benchmark: bool = False,
) -> SymbolResult:
    result = SymbolResult(symbol=inst.symbol, fetch_error=fetch_error)
    if fetch_error:
        return result
    dropped = 0
    adjustment_issues: list[Issue] = []
    if not bars.is_empty():
        bars, outcomes = apply_manual_adjustments(bars, adjustments)
        for outcome in outcomes:
            adjustment_issues.append(
                Issue(
                    inst.symbol,
                    "manual_adjustment" if outcome.applied else "manual_adjustment_skipped",
                    "warning",
                    1,
                    (outcome.adjustment.adjust_before.isoformat(),),
                    detail=outcome.detail[:300],
                )
            )
        bars, dropped = drop_stale_non_trading_bars(flag_stale_bars(bars), calendar)
    result.rows = len(bars)
    if not bars.is_empty():
        result.first = bars["date"].min().isoformat()  # type: ignore[union-attr]
        result.last = bars["date"].max().isoformat()  # type: ignore[union-attr]
    result.issues = validate_symbol(
        bars,
        inst.symbol,
        calendar,
        expected_last=calendar.last,
        gaps_are_errors=not is_benchmark,
        confirmed_real_moves=load_confirmed_real_moves().get(inst.symbol, frozenset()),
    )
    result.issues.extend(adjustment_issues)
    if dropped:
        result.issues.append(
            Issue(
                inst.symbol,
                "dropped_stale_bar",
                "warning",
                dropped,
                detail="stale placeholder bars on non-trading days removed",
            )
        )
    # Only data without errors reaches the clean zone that models read from.
    if not bars.is_empty() and not result.errors:
        store.write_clean(inst.symbol, bars)
    return result


def backfill(
    instruments: list[Instrument],
    start: date,
    store: DataStore | None = None,
    fetcher: Fetcher = default_fetcher,
    now: datetime | None = None,
    adjustments: list[ManualAdjustment] | None = None,
) -> IngestReport:
    """Download, validate and store history for the benchmark and every instrument.

    Pass 1 downloads everything. The trading calendar is then built from the benchmark
    plus a consensus of the stocks (see TradingCalendar.from_panel), and pass 2 validates
    each symbol against it and writes the ones without errors to the clean store.
    """
    store = store or DataStore()

    bench, bench_error = _fetch_one(BENCHMARK, start, store, fetcher, now)
    if bench_error or bench.is_empty():
        raise RuntimeError(f"benchmark unavailable ({bench_error or 'no rows'}); cannot continue")

    fetched = [(inst, *_fetch_one(inst, start, store, fetcher, now)) for inst in instruments]

    calendar = TradingCalendar.from_panel(
        bench["date"].to_list(), [bars for _, bars, err in fetched if not err]
    )

    adjustments = load_manual_adjustments() if adjustments is None else adjustments
    results = [
        _validate_and_store(BENCHMARK, bench, None, store, calendar, adjustments, is_benchmark=True)
    ]
    for inst, bars, err in fetched:
        results.append(_validate_and_store(inst, bars, err, store, calendar, adjustments))
        log.info(
            "ingested %s: %d rows, %d issues",
            inst.symbol,
            results[-1].rows,
            len(results[-1].issues),
        )
    return IngestReport(start=start.isoformat(), results=results)
