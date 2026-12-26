# Point-in-time NIFTY 50 universe

## Why
Applying today's constituents to the past favours stocks that later made the index. Every earlier
result carried that bias. The fix is to trade, rank and train only on stocks that were in the
index on each date.

## How
- `config/universe/nifty50_changes.yaml`: every replacement since 2016 (31 swaps) plus the current
  50. Source: Wikipedia's "List of replacements since 2005", which cites NSE Indices circulars.
  Spot-checked against news for 2023-2025, **not audited against every NSE circular**.
- `quantara.data.membership` walks the swaps backwards from the current 50 and raises if any swap
  is inconsistent (a stock added that is not a member afterwards, or removed while still a
  member). It reconstructs exactly 50 members on every month from 2016 to now, and the January
  2016 list matches the index at the time as far as I can tell.
- `point_in_time()` filters features before ranking, so cross-sectional ranks, training rows and
  strategy picks only ever see members. `scripts/run_strategies.py` and `scripts/run_ml.py` take
  `--universe pit|current`.
- 26 departed or newly added stocks were backfilled (`config/universe/nifty50_pit_extra.csv`).
  A Bhavcopy cross-check of 40 sampled days over all symbols found 4,752 returns compared and
  one unexplained difference, now listed as a probable Bharti rights-issue effect.
- Three genuine -34% one-day crashes (IDEA 2020-03-18, IBULHSGFIN 2019-09-30 and 2020-03-19,
  ZEEL 2024-01-23) looked like missed splits to the validator. They are confirmed real from NSE
  data and listed in `config/corporate_actions/confirmed_real_moves.yaml`.

## Known gaps
- **No Yahoo prices** for HDFC (member until 2023-07-12, merged into HDFC Bank), CAIRN (until
  2016-03-31) and LTIM (2023-07-13 to 2024-09-29). On average 49.1 of 50 members have data on a
  given day. NSE Bhavcopy could fill part of HDFC's history (from late 2019) later.
- Our current-constituent list changed: the earlier CSV was stale (it still held Hero MotoCorp,
  IndusInd Bank and Wipro, and lacked IndiGo, Max Healthcare and BSE).
- BOSCHLTD's last bars (2026-12-23) look unreliable around a recent split. Bosch is only a member
  in 2016-2018, so no result is affected.

## Effect on results
Test years 2019 to now, with costs, 10 lakh start:

| | CAGR (today's 50) | CAGR (point-in-time) |
|---|---|---|
| control: equal-weight all | 20.7% | 13.2% |
| momentum top 10 (rule) | 23.2% | 11.2% |
| LightGBM top 10 | 25.8% | 18.8% |
| CatBoost top 10 | 27.7% | 19.9% |
| NIFTY 50 index (price) | 11.2% | 11.2% |

The index-membership bias was worth about 7-12 points a year. After removing it:
- LightGBM and CatBoost still beat the control by about 5.6-6.7 points, with Sharpe 0.99-1.04
  against 0.84, and the rank IC did not fall (about +0.048).
- The rule-based baselines have **no edge**. On the full 2016-now run in point-in-time mode,
  the control (10.1%), momentum (10.8%), momentum + regime (11.8%), low-vol (9.2%) and trend
  (9.4%) are all about level with the price index (11.3%, roughly 12.5% with dividends).

Still unverified: cost rates, dividends in the benchmark, the change-history audit, and the three
missing stocks. One out-of-sample path, no tuning.

## Swap-list audit and the HDFC/CAIRN/LTIM price gap (2026-12-26)

- The swap list was checked against news and NSE Indices press releases through search for
  2016-2023; see the header of `config/universe/nifty50_changes.yaml` for what is confirmed
  and what is weaker. 2024-2026 rows are still only spot-checked.
- HDFC (member until 2023-07-12), CAIRN (until 2016-03-31) and LTIM (2023-07-13 to 2024-09-29)
  still have no prices. Skipped on purpose: Bhavcopy prices are unadjusted and HDFC split in
  2021, so a fill would need a hand-built adjustment that we cannot cross-check. Effect: about
  49 of 50 members have data on a typical day, so results are slightly optimistic for HDFC-era
  returns and slightly noisy. Not fixed.

### Update: swap list fully audited, LTIM filled, HDFC and CAIRN still missing

- All 31 swaps are now confirmed against news coverage citing NSE Indices releases (2024-2026
  included). Only the 2017-05-26 entrant (Vedanta) rests on a single secondary table.
- **LTIM filled** (2023-07-13 to 2024-09-30, 318 bars) from NSE Bhavcopy with
  `scripts/backfill_bhavcopy_symbol.py LTIM 2023-07-13 2024-09-30`. Valid only because no split
  or bonus falls in that window. Dividends are not captured (adj_close = close), so its total
  return is understated by roughly the dividend yield. The file lives in `data/` (gitignored), so
  rerun the script on a fresh checkout. Results in the ML and strategy notes were produced before
  this fill and have not been rerun; the effect is one extra member for 14 months.
- **HDFC and CAIRN not filled.** The full-format Bhavcopy only exists from about late 2019, so
  HDFC 2016-2019 stays empty, and 2020-2023 would need a hand-built adjustment for the
  September 2021 split and bonus history, with no second source to check it. A half-filled,
  hand-adjusted series is worse than a documented gap. CAIRN left the index before 2016-04.
