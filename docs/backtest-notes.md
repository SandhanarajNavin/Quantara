# Backtester notes (phase 2)

## Timing rule
A decision made on the close of day D executes at the **next trading day's open**. Equity is marked
at the close. Sells run before buys so freed cash can fund purchases. Decision dates must be
trading days; targets are validated (no negative weights, total <= 100%, known symbols, no duplicates).

## Costs (`config/costs/cnc_charges.yaml`)
STT 0.1% both sides, exchange 0.00297%, SEBI 0.0001%, stamp 0.015% on buy, GST 18% on
brokerage + exchange + SEBI + DP, DP Rs 13.5 per sell scrip, slippage 5 bps, brokerage 0.
**These rates are unverified. Check your broker's contract note before trusting any result.**

## Known limits of the engine
- Long-only, whole shares, no partial fills.
- No volume cap: capacity is reported instead (`max_volume_participation`).
- Unfilled orders are recorded, not carried over to the next day.
- No taxes (STCG/LTCG), no dividends in the price-return series.

## Benchmark and bias
- The NIFTY 50 index series is price-return (excludes dividends, roughly 1-1.5%/yr).
- The universe is today's NIFTY 50 constituents applied to the past, so it is **survivorship-biased**.
  The equal-weight basket beating the index (+534.7% vs +226.5% since 2016) is mostly that bias and
  says nothing about strategy skill.

## Verification
- Hand-computed P&L test (buy 998 @ 100, sell @ 112 -> final equity about Rs 111,725.86).
- Hypothesis tests: cash never negative, accounting invariants, flat-price round trip loses exactly the costs.
- Zero-cost reconciliation on real data: engine is -0.925% from an analytic equal-weight figure.
  Whole-share rounding leaves 1.71% of capital idle after the first purchase, which is the same order
  of magnitude (the analytic figure is itself approximate), so no engine bug is indicated.
