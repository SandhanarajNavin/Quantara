"""Fill a symbol that Yahoo lacks from NSE Bhavcopy over a window with NO splits or bonuses.

Bhavcopy prices are unadjusted, so this is only valid when no corporate action falls inside the
window. Dividends are not captured: adj_close equals close, so total return is understated by
the dividend yield. Used for LTIM (member 2023-07-13 to 2024-09-27).

    python scripts/backfill_bhavcopy_symbol.py LTIM 2023-07-13 2024-09-30
"""

from __future__ import annotations

import sys
from datetime import date, timedelta

import polars as pl

from quantara.core.logging import configure_logging
from quantara.data.schema import OHLCV_SCHEMA
from quantara.data.sources.bhavcopy import BhavcopyFormatError, fetch_bhavcopy
from quantara.data.store import DataStore


def main(symbol: str, start: date, end: date) -> None:
    configure_logging("WARNING")
    rows = []
    day, missing = start, 0
    while day <= end:
        if day.weekday() < 5:
            try:
                bars = fetch_bhavcopy(day)
            except (BhavcopyFormatError, RuntimeError) as exc:
                print(f"skip {day}: {str(exc)[:80]}")
                missing += 1
                bars = pl.DataFrame()
            if not bars.is_empty():
                hit = bars.filter(pl.col("symbol") == symbol)
                if not hit.is_empty():
                    rows.append(hit.row(0, named=True))
        day += timedelta(days=1)
    df = (
        pl.DataFrame(rows)
        .select(
            pl.col("symbol"),
            pl.col("date"),
            "open",
            "high",
            "low",
            "close",
            pl.col("close").alias("adj_close"),
            "volume",
            pl.lit(0.0).alias("dividends"),
            pl.lit(0.0).alias("splits"),
        )
        .cast(OHLCV_SCHEMA)
        .sort("date")
    )  # type: ignore[arg-type]
    path = DataStore().write_clean(symbol, df)
    print(f"{symbol}: {df.height} bars {df['date'].min()}..{df['date'].max()} -> {path}")
    print(f"weekdays that failed to download: {missing}")


if __name__ == "__main__":
    main(sys.argv[1], date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3]))
