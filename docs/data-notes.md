# Data notes

Primary source: Yahoo Finance via `yfinance` (unofficial). Second source for verification:
NSE full Bhavcopy. Everything is validated before it reaches `data/clean/`, which is the
only zone features and backtests may read.

## Pipeline

`scripts/backfill.py` -> download all -> store raw -> build trading calendar -> manual
corrections -> flag/drop stale bars -> validate -> write clean Parquet (only symbols with
zero errors). `scripts/validate_data.py` re-checks the clean store.
`scripts/crosscheck_bhavcopy.py` compares it with NSE. Query with
`DataStore().read_ohlcv(...)` (DuckDB over Parquet, returns Polars).

## Columns

`close` is adjusted by Yahoo for splits, bonuses, demergers and rights issues, but not for
ordinary dividends. `adj_close` also includes dividends. `adj_factor = adj_close / close`.
`volume` is adjusted for splits by Yahoo. `is_stale` marks placeholder bars.
`splits` is Yahoo's event list: it is **incomplete** (see caveat 4), so never use it as an
adjustment factor. Use `close`.

## Trading calendar

Built from the data, not typed in. A day is a trading day if the Nifty 50 index has it, or
at least half of the already-listed stocks traded real volume. The index feed misses real
sessions (1 Jan 2018, 1 Jan 2019, Diwali Muhurat sessions, 12 Aug 2016) and lags the stocks
by a day; the stock feed carries fake flat bars on holidays (for example 2026-01-15).

## Verification against NSE (scripts/crosscheck_bhavcopy.py)

Compares one-day returns, not price levels, because Yahoo's `close` is adjusted and
Bhavcopy's is raw. On split ex-dates NSE's `PREV_CLOSE` is not adjusted, so the check
instead requires the implied ratio to be a clean split ratio.

Latest run: 78 dates (Dec 2019 to Nov 2026: 60 random plus every split ex-date), 3,744
returns compared, **0 unexplained mismatches**, 19 split days all explained by clean
ratios, 3 accepted known differences
(`config/corporate_actions/known_crosscheck_differences.yaml`).
NSE's archive starts about December 2019, so earlier data is verified only by the internal
validators. NSE served a spreadsheet instead of a CSV for 2022-08-08; that day is skipped.

## Manual corrections (`config/corporate_actions/manual_adjustments.yaml`)

- **TRENT.** Yahoo's 1.5:1 split event on 2026-06-04 is correct, but its price adjustment
  starts only on 2026-01-01, leaving earlier prices 1.5x too high. We rescale them.
  Confirmed against NSE. Yahoo's volume is already adjusted, so volume is untouched.
- **TMPV.** Tata Motors demerged on 2025-10-14 and Yahoo's history is unadjusted. We divide
  earlier prices by 1.651875 (660.75 / 400.0, the exchange's special pre-open reference
  price). This is an approximation, not an official factor.

Each entry only applies if the expected price step is present, so it cannot double-adjust if
Yahoo fixes its data.

## Known caveats

1. **Stale placeholder bars.** Where Yahoo has no data for a real session (notably
   2025-03-18 across almost every stock) it inserts a flat zero-volume bar. These are kept
   and flagged `is_stale = true`. Strategies and backtests must not trade on them.
   Placeholders on days the market was closed are removed.
2. **Survivorship bias.** The universe is today's constituents applied to the past. Stocks
   that left the index are absent, so backtests are optimistic.
3. **Close definition.** Yahoo's close is sometimes the last traded price rather than
   NSE's official closing price (up to about 0.7% apart, e.g. 2025-05-02).
4. **Yahoo's `splits` events understate some actions.** Bajaj Finserv 2022-09-13 lists 5
   but the real factor is 10; Bajaj Finance 2025-06-16 lists 2 but is 10 (bonus plus
   split). The `close` prices themselves are correct.
5. **Demergers are approximate.** Yahoo adjusts for them without an event. For Reliance
   (Jio Financial, 2023-07-20) its adjustment differs slightly from the exchange's.
6. **TMPV history before October 2025** is Tata Motors' history, adjusted approximately.
7. **Unusual one-day moves** are flagged as warnings and are mostly real events (March
   2020, Adani in February 2023, IndusInd on 2025-03-11).
8. **Benchmark gaps are warnings.** Gaps and lag in the index series do not block it from
   the clean store. Relative-strength features must tolerate missing index days.
9. **Backfill re-downloads everything.** There is no incremental refresh yet (phase 7).
