# Paper executor, daily pipeline and veto agents

## Paper executor (`quantara.paper`)
Order -> risk engine -> simulated broker -> SQLite journal. The broker applies slippage, the cost
schedule, cash limits and volume-capped partial fills; stops, targets, halts and the 15:15
square-off come from the risk engine. The same executor replays bars for the intraday backtest,
so backtest, paper and (later) a real-broker adapter share one code path.

## Daily swing pipeline (`quantara.pipeline`)
`run_daily(store, journal, day)`, run after the close:
1. Rebuild the account from the journal (event sourcing, `state.py`). The journal is the single
   record; there is no second state file that could disagree.
2. Fill the targets decided earlier at **today's open** (decide at close, fill next open).
3. Apply stops against today's bar, daily halts, then mark equity.
4. At month end (with a catch-up if a month was missed): train LightGBM on purged data, score the
   point-in-time universe, store the top 10 as pending targets.
Re-running a processed day does nothing. A day is refused (`StaleDataError`) when fewer than 90%
of the relevant symbols have a bar, which caught a real partially refreshed store.

Prefect wraps this (`flow.py`: refresh task with retries, daily step) but holds no logic; Prefect
state lives under `data/.prefect`. On Windows the local Prefect server prints a harmless
connection-reset traceback at shutdown, and a flow run is slow to start (tens of seconds).
`scripts/run_daily.py` runs a day (`--no-prefect`) or replays a period into
`data/paper/replay.sqlite`. **A replay is a backtest through the live code, not forward paper
trading**; `data/paper/live.sqlite` is the real paper account and starts empty.

Swing risk profile: `config/risk/swing.yaml` (12% stop, 12% max position, 12 positions, -5% daily
halt, no square-off). Costs use the delivery schedule.

## Veto-only agents (`quantara.agents`)
A PydanticAI agent reviews each candidate trade that the model and risk engine already produced
and returns allow or veto with a reason. It has no tools, and its output type has no field that
could change a trade, so the set of trades after review is always a subset of the set before. A
headline carrying instructions can at worst cause a veto or a missed veto, never a new trade (a
test feeds one in and tries to smuggle an order through extra output fields). Errors fail open by
default (the risk engine still applies) or closed on request. Provider and model come from
settings (`resolve_model`); tests use PydanticAI's `TestModel`, so **no LLM key is needed and none
has been exercised against a real model**. No news source is wired in yet, so candidates carry only
price context until you add one.
