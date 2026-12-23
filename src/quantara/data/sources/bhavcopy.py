"""NSE full Bhavcopy: official end-of-day prices, volumes and delivery data.

Used as an independent second source. Prices are UNADJUSTED (no split adjustment).
"""

from __future__ import annotations

import io
import time
from datetime import date

import polars as pl
import requests

BHAVCOPY_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{day}.csv"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
    ),
    "Accept": "text/csv,*/*",
}

BHAVCOPY_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "symbol": pl.String,
    "date": pl.Date,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "prev_close": pl.Float64,  # adjusted by the exchange on ex-dates
    "volume": pl.Int64,
    "delivery_qty": pl.Int64,
    "delivery_pct": pl.Float64,
}


class BhavcopyFormatError(RuntimeError):
    """The server returned something that is not a Bhavcopy CSV (NSE sometimes serves
    a spreadsheet or an error page for a date). Deterministic, so it is never retried."""


def parse_bhavcopy(text: str) -> pl.DataFrame:
    """Parse a Bhavcopy CSV into the canonical frame, keeping only the EQ (cash) series."""
    first_line = text.lstrip().splitlines()[0] if text.strip() else ""
    if not first_line.upper().startswith("SYMBOL") or "CLOSE_PRICE" not in first_line.upper():
        raise BhavcopyFormatError(f"not a Bhavcopy CSV (starts with {first_line[:40]!r})")
    raw = pl.read_csv(io.StringIO(text), infer_schema_length=0)  # read everything as strings
    raw = raw.rename({c: c.strip() for c in raw.columns})
    raw = raw.with_columns(pl.all().str.strip_chars())
    eq = raw.filter(pl.col("SERIES") == "EQ")
    return eq.select(
        pl.col("SYMBOL").alias("symbol"),
        pl.col("DATE1").str.to_date("%d-%b-%Y").alias("date"),
        pl.col("OPEN_PRICE").cast(pl.Float64, strict=False).alias("open"),
        pl.col("HIGH_PRICE").cast(pl.Float64, strict=False).alias("high"),
        pl.col("LOW_PRICE").cast(pl.Float64, strict=False).alias("low"),
        pl.col("CLOSE_PRICE").cast(pl.Float64, strict=False).alias("close"),
        pl.col("PREV_CLOSE").cast(pl.Float64, strict=False).alias("prev_close"),
        pl.col("TTL_TRD_QNTY").cast(pl.Int64, strict=False).alias("volume"),
        pl.col("DELIV_QTY").cast(pl.Int64, strict=False).alias("delivery_qty"),
        pl.col("DELIV_PER").cast(pl.Float64, strict=False).alias("delivery_pct"),
    )


def fetch_bhavcopy(day: date, *, retries: int = 3, pause_seconds: float = 1.0) -> pl.DataFrame:
    """Download one day's Bhavcopy. Returns an empty frame if NSE has no file (holiday)."""
    url = BHAVCOPY_URL.format(day=day.strftime("%d%m%Y"))
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = requests.get(url, headers=_HEADERS, timeout=30)
            if response.status_code == 404:
                return pl.DataFrame(schema=BHAVCOPY_SCHEMA)
            response.raise_for_status()
            return parse_bhavcopy(response.text)
        except BhavcopyFormatError:
            raise
        except Exception as exc:
            last_error = exc
            time.sleep(pause_seconds * attempt)
    raise RuntimeError(f"could not fetch Bhavcopy for {day}: {last_error}") from last_error
