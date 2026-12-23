"""Cross-check our clean store against official NSE Bhavcopy.

Yahoo's `close` is adjusted for far more than splits (bonuses, demergers, rights issues),
so absolute price levels cannot be compared with what NSE published. Instead we compare
ONE-DAY RETURNS: Bhavcopy's PREV_CLOSE is adjusted by the exchange itself on ex-dates, so
`close / prev_close - 1` is a clean exchange-side return even on corporate-action days.
Any difference from our own close-to-close return is a real data problem.

NSE's full-Bhavcopy archive only exists from about December 2019, so earlier dates cannot
be checked this way.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import polars as pl
import yaml

from quantara.core.paths import CONFIG_DIR
from quantara.data.manual_adjustments import load_manual_adjustments
from quantara.data.sources.bhavcopy import fetch_bhavcopy
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK

# Earliest date for which the full Bhavcopy file is available.
ARCHIVE_START = date(2019, 12, 1)

# Old NSE symbols, tried when the current symbol is absent from a day's file.
SYMBOL_ALIASES: dict[str, tuple[str, ...]] = {
    "ETERNAL": ("ZOMATO",),
    "TMPV": ("TATAMOTORS",),
    "SHRIRAMFIN": ("SRTRANSFIN",),
    "TATACONSUM": ("TATAGLOBAL",),
}

DEFAULT_TOLERANCE = 0.005  # absolute difference in one-day return (0.5 percentage points)

# Ratios that real splits, bonuses and demergers produce. NSE's PREV_CLOSE in Bhavcopy is
# NOT adjusted on split ex-dates, so on those days NSE's raw return is far from ours and we
# instead require the implied ratio to be one of these (or the ratio we recorded).
CLEAN_RATIOS = (1.1, 1.2, 1.25, 4 / 3, 1.5, 5 / 3, 2.0, 2.5, 3.0, 4.0, 5.0, 10.0, 20.0)
RATIO_TOLERANCE = 0.015


def _is_clean_ratio(implied: float, recorded: float) -> bool:
    candidates = (*CLEAN_RATIOS, recorded)
    return any(abs(implied / k - 1.0) < RATIO_TOLERANCE for k in candidates)


@dataclass(frozen=True)
class Mismatch:
    symbol: str
    date: date
    ours_ret: float
    nse_ret: float

    @property
    def diff(self) -> float:
        return abs(self.ours_ret - self.nse_ret)


@dataclass(frozen=True)
class ExplainedEvent:
    """A split-day difference explained by a clean corporate-action ratio."""

    symbol: str
    date: date
    implied_ratio: float  # ratio the exchange return implies: (1 + ours) / (1 + nse_raw)
    recorded_ratio: float  # ratio Yahoo lists in its `splits` column (may understate it)


def load_known_differences(config_dir: Path = CONFIG_DIR) -> set[tuple[str, date]]:
    path = config_dir / "corporate_actions" / "known_crosscheck_differences.yaml"
    if not path.exists():
        return set()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {(e["symbol"], e["date"]) for e in raw.get("differences", [])}


@dataclass
class CrossCheckReport:
    dates: list[date]
    compared: int = 0
    skipped_stale: int = 0
    not_in_nse: int = 0
    empty_days: list[date] = field(default_factory=list)
    unavailable_days: dict[date, str] = field(default_factory=dict)
    mismatches: list[Mismatch] = field(default_factory=list)
    explained: list[ExplainedEvent] = field(default_factory=list)
    known_differences: list[Mismatch] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.compared > 0 and not self.mismatches


def with_returns(df: pl.DataFrame) -> pl.DataFrame:
    """Add one-day `ret` and `prev_stale` columns (previous bar's stale flag)."""
    return df.sort("date").with_columns(
        (pl.col("close") / pl.col("close").shift(1) - 1).alias("ret"),
        pl.col("is_stale").shift(1).alias("prev_stale"),
    )


def sample_dates(
    store: DataStore,
    n: int,
    seed: int,
    *,
    include_event_dates: bool = True,
    since: date = ARCHIVE_START,
) -> list[date]:
    """Random trading days plus, optionally, every split and manual-adjustment ex-date.

    Corporate-action days are where adjustment mistakes show up, so they are always in.
    """
    eligible = [d for d in store.read_clean(BENCHMARK.symbol)["date"].to_list() if d >= since]
    chosen = set(random.Random(seed).sample(eligible, min(n, len(eligible))))
    if include_event_dates:
        events = store.read_ohlcv().filter((pl.col("splits") > 0) & (pl.col("date") >= since))
        chosen.update(events["date"].to_list())
        for a in load_manual_adjustments():
            # the boundary is where Yahoo's adjustment changes; the day before it is the
            # first adjusted bar, so check both the boundary and any recorded event date
            chosen.update(d for d in (a.adjust_before, a.record_event_on) if d and d >= since)
    return sorted(chosen)


def crosscheck(
    store: DataStore,
    dates: list[date],
    fetch: Callable[[date], pl.DataFrame] = fetch_bhavcopy,
    tolerance: float = DEFAULT_TOLERANCE,
    pause_seconds: float = 0.0,
    known_differences: set[tuple[str, date]] | None = None,
) -> CrossCheckReport:
    report = CrossCheckReport(dates=dates)
    known = load_known_differences() if known_differences is None else known_differences
    ours = {s: with_returns(store.read_clean(s)) for s in store.symbols() if s != BENCHMARK.symbol}

    for day in dates:
        try:
            nse = fetch(day)
        except Exception as exc:  # one bad day must not abort the whole check
            report.unavailable_days[day] = str(exc)[:120]
            continue
        if pause_seconds:
            time.sleep(pause_seconds)
        if nse.is_empty():
            report.empty_days.append(day)
            continue
        nse_ret = {
            r["symbol"]: r["close"] / r["prev_close"] - 1.0
            for r in nse.iter_rows(named=True)
            if r["close"] and r["prev_close"]
        }
        for symbol, df in ours.items():
            row = df.filter(pl.col("date") == day)
            if row.is_empty() or row["ret"][0] is None:
                continue
            if bool(row["is_stale"][0]) or bool(row["prev_stale"][0]):
                report.skipped_stale += 1
                continue
            theirs = next(
                (nse_ret[s] for s in (symbol, *SYMBOL_ALIASES.get(symbol, ())) if s in nse_ret),
                None,
            )
            if theirs is None:
                report.not_in_nse += 1
                continue
            report.compared += 1
            mine = float(row["ret"][0])
            if abs(mine - theirs) <= tolerance:
                continue
            recorded = float(row["splits"][0])
            implied = (1.0 + mine) / (1.0 + theirs) if theirs > -1.0 else float("inf")
            if recorded > 0 and _is_clean_ratio(implied, recorded):
                report.explained.append(ExplainedEvent(symbol, day, implied, recorded))
            elif (symbol, day) in known:
                report.known_differences.append(Mismatch(symbol, day, mine, theirs))
            else:
                report.mismatches.append(Mismatch(symbol, day, mine, theirs))
    return report
