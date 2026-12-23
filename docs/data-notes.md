# Data notes (phase 1)

Source: Yahoo Finance via `yfinance` (unofficial). Everything is validated before it
reaches `data/clean/`, which is the only zone features and backtests may read.

## Pipeline

`scripts/backfill.py` -> download all -> store raw -> build trading calendar -> flag/drop
stale bars -> validate -> write clean Parquet (only symbols with zero errors).
`scripts/validate_data.py` re-checks the clean store independently.
Query with `DataStore().read_ohlcv(...)` (DuckDB over Parquet, returns Polars).

## Columns

`close` is adjusted for splits and bonus issues but not dividends. `adj_close` also
includes dividends. `adj_factor = adj_close / close`. `is_stale` marks placeholder bars.

## Trading calendar

Built from the data, not typed in. A day is a trading day if the Nifty 50 index has it, or
at least half of the already-listed stocks traded real volume. Reasons:
- Yahoo's index feed misses real sessions (1 Jan 2018, 1 Jan 2019, Diwali Muhurat
  sessions on 2019-10-27 and 2020-11-14, 12 Aug 2016) and lags the stocks by a day.
- Yahoo's stock feed carries fake flat bars on exchange holidays (for example 2026-01-15).

## Known caveats

1. **Stale placeholder bars.** Where Yahoo has no data for a real session (notably
   2025-03-18 across almost every stock) it inserts a flat zero-volume bar. These are kept
   and flagged `is_stale = true` so the series has no hole. Strategies and backtests must
   not trade on them. Placeholders on days the market was closed are removed.
2. **TMPV excluded.** Tata Motors demerged on 2025-10-14. Yahoo's history is not adjusted
   (660.75 -> 395.45 in one day). The universe has 49 stocks until a verified demerger
   adjustment factor is added.
3. **Survivorship bias.** The universe is today's constituents applied to the past. Stocks
   that left the index are absent, so backtests are optimistic.
4. **Unverified extreme moves.** `extreme_return` warnings are mostly real events
   (2020-03 crash, Adani 2023-02, IndusInd 2025-03-11). `TRENT 2026-01-01` is not yet
   explained.
5. **No second source yet.** The planned NSE Bhavcopy cross-check is not built. Until it
   is, prices are only as reliable as Yahoo.
6. **Benchmark gaps are warnings.** Gaps and staleness in the index series do not block it
   from the clean store. Relative-strength features must tolerate missing index days.
