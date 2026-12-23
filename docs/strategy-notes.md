# Features and baseline strategies (phase 3)

## Features (`quantara.features.technical`)
Per symbol, from bars up to and including day D's close: 1/21/63-day returns, 12-1 momentum,
20/60-day volatility, 50/200-day averages and distance, distance from the 252-day high, RSI(2)
and RSI(14), ATR(14)%, 20-day median traded value, history length. A decision on D's close
executes at D+1's open. `tests/unit/test_features.py` proves no lookahead by recomputing on
data truncated at D and checking identical values, and checks values against hand calculation.

Stale placeholder bars and zero-volume days are `tradable=False`, so strategies never pick them.
Eligibility also needs 253 days of history and Rs 5 crore median daily traded value.

## Strategies (`quantara.strategies.baselines`)
Long-only, monthly decision on the last trading day of the month, parameters fixed in advance
and not tuned: momentum top 10 (12-1), the same with a "cash when NIFTY < 200d average" filter,
low-volatility top 10, trend (above 200d average, max 20 names), plus a control: equal weight
across every eligible stock.

## Result on real data (2016-01 to now, with costs, Rs 10 lakh start)
| | CAGR | Sharpe | maxDD |
|---|---|---|---|
| NIFTY 50 index (price) | 11.4% | 0.77 | -38% |
| control: equal-weight all | 15.7% | 1.04 | -38% |
| momentum top 10 | 18.3% | 0.97 | -43% |
| momentum + regime | 19.8% | 1.01 | -44% |
| low-vol top 10 | 11.7% | 0.90 | -35% |
| trend (>200d) | 13.9% | 0.94 | -35% |

## How to read it
- The control beats the index by 4 points of CAGR with no skill at all. That is
  survivorship bias (today's NIFTY 50 applied to the past) and it is the bar to clear.
- Momentum beats the control by 2.6 points of CAGR but with a **lower Sharpe** and a deeper
  drawdown. That is not evidence of an edge. Low-vol and trend lag the control.
- The regime filter helped in this run, but it is one path and one parameter choice.
- Cost drag was 0.2-0.9%/yr, using unverified cost rates.
- Nothing here has been tested out of sample. Phase 4+ must use walk-forward validation, and
  a point-in-time universe is still needed before any number is trusted.
