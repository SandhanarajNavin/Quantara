# ML layer (phase 4)

## Setup
- Target: cross-sectional percentile rank of the 21-trading-day forward return, measured the way
  the backtester trades it (buy at the next open, sell 21 days later at the open).
- Features: per-date percentile ranks of the phase 3 features, plus three index-level features
  (63d return, 20d volatility, distance from 200d average). `quantara.ml.dataset`.
- Models: LightGBM (primary) and CatBoost (challenger), small trees, strong regularisation,
  hyperparameters fixed in advance and **not tuned**. `quantara.ml.walkforward`.
- Validation: expanding window, retrained once per calendar year, with a purge: a training row's
  label window must end before the test year begins. Only out-of-sample scores are ever traded.
- Strategy: hold the top 10 scores at each month-end, equal weight (`score_topn`).

## Tests that guard against leakage
- Label timing matches the backtester's fills; labels are null where future prices don't exist.
- Purge leaves the full `horizon + 1` day gap before the test period.
- Planted-signal test: the pipeline finds a signal that exists (IC > 0.3).
- Shuffled-label test: with destroyed labels, out-of-sample IC stays near zero.

## Result (test years 2019 to now, with costs, Rs 10 lakh)
| | CAGR | Sharpe | maxDD |
|---|---|---|---|
| NIFTY 50 index (price) | 11.3% | 0.72 | -38% |
| control: equal-weight all | 18.5% | 1.10 | -38% |
| momentum top 10 (rule) | 19.2% | 0.94 | -43% |
| LightGBM top 10 | 25.2% | 1.19 | -40% |
| CatBoost top 10 | 24.7% | 1.16 | -44% |

Rank IC: LightGBM +0.039, CatBoost +0.042 (58% of days positive).

## How to read it
- A real but modest signal: IC around 0.04 is typical of weak daily-bar alpha. The daily IC
  series overlaps (21-day labels), so its naive significance is overstated by roughly 4-5x.
  Effective t-statistic is about 2, not 9.
- The model beats the control by about 6-7 points of CAGR, with a Sharpe only slightly higher
  (1.19 vs 1.10). Most of the CAGR gain came with more volatility.
- This is one path with one model configuration. It is not proof of an edge.
- **Survivorship contamination is the main risk.** The universe is today's NIFTY 50, so the
  model may be learning "what stocks that later made the index looked like". Until the universe
  is point-in-time, treat these numbers as an upper bound.
- Costs use unverified rates. No taxes. Top-10 equal weight has no risk overlay yet (phase 5).
