# Risk engine (`quantara.risk`)

A deterministic layer that has the last word on every order. No model or agent can override it.
Limits live in `config/risk/default.yaml` and are validated on load (pydantic).

## What it enforces
| Rule | Behaviour |
|---|---|
| Stop-loss / take-profit | Fixed at entry from the average price (default -1% / +2%); `on_tick` returns an exit signal |
| Position size, open positions, gross exposure | Pre-trade checks against equity (defaults 10%, 5 names, 100%, no leverage) |
| Daily loss limit / profit target | Halt and liquidate at -2% / +3% of start-of-day equity (profit target can be disabled) |
| Entry window and square-off | No entries before 09:15 or from 15:00; everything signalled for exit from 15:15 |
| Price band (min/max) | Blocks entries outside the band; exits an open position that leaves it |
| Time limit | Optional halt N minutes after start |
| Order cap | Max approved orders per day (exits are never blocked by it) |
| Shorting | Off unless `allow_short` |
| Kill switch | Any callable (a file check, an env flag). Latches until a human calls `clear_kill_switch()`; an unreadable switch counts as tripped; a new day does not clear it |

## Design rules
- **Fail closed:** garbage input (zero or negative qty, NaN or infinite prices, bad equity) and any
  internal error reject the order.
- **Exits are always allowed:** an order that only shrinks a position is approved even when
  halted, after the cutoff, or over the order cap. Halts and cutoffs never trap you in a position.
- **Halts latch:** once tripped they stay on until `new_day()` (the kill switch needs an explicit clear).
- **No wall clock, no I/O:** time comes from the caller, so a backtest and live trading make the
  same decisions.
- **Conservative bar exits** (`bar_exit`): a gap through the stop fills at the open (worse than the
  stop); a bar that touches both stop and target counts as stop first.

## Tests
41 unit tests plus Hypothesis properties over random order sequences: size, position-count and
exposure caps always hold; after a halt or the cutoff an approved order can only reduce a position;
square-off always covers every open position; the daily-loss halt never lifts by itself; bar exits
never fill better than the stop. I also broke the size check and the gap-fill logic on purpose to
confirm these tests fail when the engine is wrong.

## What it does NOT do (yet)
- It issues signals. Placing the stop and exit orders at the broker, and handling rejections,
  partial fills and a dropped connection, is the executor's job (next piece).
- A stop-loss is not a guarantee: gaps and fast markets can fill worse, and a halted stock may not
  trade at all.
- No volatility-based sizing, sector or correlation limits, or margin modelling.
- Starting limits are guesses. Tune them only against paper-trading results.

## Broker port (no live trading)

`quantara.paper.port` defines `BrokerPort`. `PaperBrokerAdapter` simulates fills.
`KiteBrokerAdapter` raises `LiveTradingDisabled` on every call, and `require_paper()` refuses
any adapter with `is_live = True`. `tests/unit/test_broker_port.py` scans the source tree and
fails if a `kiteconnect` import or a Kite order endpoint appears anywhere. Real trading would
need new code, a SEBI compliance review and an explicit decision by the owner.
