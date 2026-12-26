# Intraday track (1m / 10m / 1h)

Goal: a platform that places real intraday orders on NSE through Zerodha Kite, with a stop-loss,
profit target, daily loss limit and kill switch. Built paper-first: the same code runs in paper
or live mode behind one switch, and live stays off until paper results justify it.

## Done so far
- `quantara.intraday.bars`: schema (bar START time, IST wall-clock), 09:15-15:30 session filter,
  resampling anchored at 09:15 (10m: 09:15, 09:25...; 1h: 09:15...15:15 with a short last bar),
  validation.
- `quantara.intraday.yahoo`: free but short history (1m ~7 days, 5m ~60 days, 1h ~2 years). For
  pipeline checks and the cost study only.
- `quantara.intraday.kite`: Kite Connect historical reader (candle parsing is unit-tested; the HTTP
  calls are NOT yet run against the live service). Reads credentials from `.env`, read-only.
- `config/costs/mis_charges.yaml`: intraday cost schedule (unverified; check the contract note).
- `scripts/intraday_cost_hurdle.py`: how large a move must be to pay for costs.

## Cost hurdle (Rs 1 lakh orders, 15 NIFTY stocks, Yahoo data to Dec 2026)
Round trip cost: 18.2 bps (about Rs 182): brokerage, STT, exchange, stamp, GST, plus 5 bps
slippage on each fill.

| bars | hold | mean abs move | breakeven accuracy |
|---|---|---|---|
| 5m | 5 min | 10.7 bp | impossible (cost > move) |
| 10m | 10 min | 14.9 bp | impossible |
| 10m | 60 min | 35.3 bp | 75.8% |
| 1h | 60 min | 30.2 bp | 80.2% |
| 1h | 180 min | 54.8 bp | 66.6% |
| 1h | 360 min | 78.5 bp | 61.6% |

Breakeven accuracy = the share of trades whose direction must be right just to cover costs
(`0.5 + cost / (2 * mean move)`). A fixed-horizon symmetric payoff is a simplification, but the
message is robust: at 1-10 minute holds, typical moves are smaller than the cost, so no
direction predictor can be profitable at this cost level. Hourly-or-longer holds are barely
viable, and still need roughly 62-67% accuracy.

What can change this: lower costs (a broker with Rs 0 intraday brokerage is still left with
about 14 bps of STT, exchange, stamp, GST and slippage), trading only when the expected move is
large (volatility breakouts, events), or holding longer.

## Next
1. Get real minute history (Kite) and test strategies that trade only large expected moves.
2. Intraday event-driven backtester with stop-loss, profit target, daily loss limit, forced 15:15
   square-off, next-bar fills.
3. Risk engine and paper executor, then the Kite order adapter, still paper by default.

## Hourly study result (`scripts/run_intraday_study.py`, 2024-02 to 2026-12)
Rules fixed beforehand, no tuning: buy when an hourly bar closes above the previous 10 bars' high,
above its 35-bar average, with ATR(14) >= 0.40% of price (a large expected move). Next-bar-open
entry, -1% stop, +2% target, daily loss limit, 15:15 square-off, all through the paper executor
and risk engine. 50 symbols, point-in-time membership, 698 sessions, 10% position size.

| run | total return | trades | costs (of capital) |
|---|---|---|---|
| breakout, net of costs | -52.4% | 3,908 | 26.9% |
| breakout, **zero costs** | +2.2% | 3,867 | 0% |
| random entries, same filter and rate (5 seeds) | -54% to -59% | ~4,000 | ~28% |
| breakout, 2x slippage | -67.4% | 3,947 | 23.6% |
| NIFTY 50 buy-and-hold, same dates | +13.8% | | |

**Verdict:** there is no tradable edge here. Gross of costs the breakout earns about +2% in nearly
three years (Sharpe 0.19), a rounding error, and costs of roughly Rs 7 per Rs 100 of capital per
year turn that into a deep loss. The breakout filter is not better than random entries on the same
volatile stocks. This matches the cost-hurdle arithmetic: hourly moves are too small for these
costs. Only about 2.8 years of Yahoo bars, so it is a rough check, not validation.

Not tested: wider targets, holding overnight, event-driven entries, or a lower-cost broker.
