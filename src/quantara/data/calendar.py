"""NSE trading calendar.

The calendar is derived from the benchmark index's own trading dates instead of a
hand-typed holiday list. That makes it correct for special sessions (Muhurat trading,
weekend sessions) and unexpected closures, but it only knows days that already happened.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

import polars as pl


@dataclass(frozen=True)
class TradingCalendar:
    days: frozenset[date]

    @classmethod
    def from_dates(cls, dates: Iterable[date]) -> TradingCalendar:
        days = frozenset(dates)
        if not days:
            raise ValueError("cannot build a calendar from zero dates")
        return cls(days)

    @property
    def first(self) -> date:
        return min(self.days)

    @property
    def last(self) -> date:
        return max(self.days)

    @classmethod
    def from_panel(
        cls,
        benchmark_dates: Iterable[date],
        bars: Iterable[pl.DataFrame],
        min_share: float = 0.5,
    ) -> TradingCalendar:
        """Build the calendar from the index plus a consensus of stocks.

        A day counts as a trading day if the benchmark has it, or if at least `min_share`
        of the stocks already listed on that day show real volume. The index feed alone
        misses real sessions (1 Jan 2018, Muhurat trading), and stocks alone carry stale
        zero-volume bars on holidays, so each source covers the other's blind spot.
        """
        days = set(benchmark_dates)
        frames = [b.select("symbol", "date", "volume") for b in bars if not b.is_empty()]
        if frames:
            panel = pl.concat(frames)
            first_dates = sorted(panel.group_by("symbol").agg(pl.col("date").min())["date"])
            traded = panel.filter(pl.col("volume") > 0).group_by("date").agg(pl.len().alias("n"))
            for d, n in traded.iter_rows():
                alive = bisect_right(first_dates, d)
                if alive and n / alive >= min_share:
                    days.add(d)
        return cls.from_dates(days)

    def is_trading_day(self, value: date) -> bool:
        return value in self.days

    def between(self, start: date, end: date) -> list[date]:
        """Trading days in [start, end], inclusive, in order."""
        return sorted(d for d in self.days if start <= d <= end)
