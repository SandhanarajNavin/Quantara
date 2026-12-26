# QUANTARA

Research and paper-trading platform for **Indian equity swing trading** (NSE, CNC delivery,
long-only, daily bars). It never places real orders and has no live-trading switch.

Status: **paper platform end to end** (200 tests passing). Paper executor, hourly intraday
backtester, daily Prefect pipeline, veto-only agents, read-only FastAPI (`src/quantara/api`) and a
Next.js dashboard (`web/`) are in. See [docs/pipeline-agents-notes.md](docs/pipeline-agents-notes.md)
and [docs/intraday-notes.md](docs/intraday-notes.md). Run the dashboard with
`uvicorn quantara.api.app:app --port 8000` and `cd web && npm install && npm run dev`.
Earlier: **risk engine done** ([docs/risk-notes.md](docs/risk-notes.md));
point-in-time universe done ([docs/universe-notes.md](docs/universe-notes.md));
phase 4 is walk-forward ML, see [docs/ml-notes.md](docs/ml-notes.md);
phase 3 is features + baseline strategies, see [docs/strategy-notes.md](docs/strategy-notes.md);
phase 2 is the cost-aware backtester, see [docs/backtest-notes.md](docs/backtest-notes.md);
phase 1 is the daily data layer, see [docs/data-notes.md](docs/data-notes.md). The previous crypto intraday backend is kept in
[`backend/`](backend/) until the new package replaces it.

## Layout

```text
config/        versioned YAML: universe, calendar, costs, risk, strategy parameters
data/          local only (gitignored): raw, clean, features, models, runs, DuckDB file
src/quantara/  the Python package
  core/        paths, IST clock, logging, exceptions
  data/        collectors, calendar, universe, validation, Parquet + DuckDB store
  features/ regime/ strategies/ ml/ signals/ risk/ backtest/ paper/
  agents/      data agents, analysts, debate tier, orchestrator (read-only, can veto)
  pipeline/    orchestrator flows (the only layer that knows about Prefect)
  api/         FastAPI app
tests/         unit, property (Hypothesis), integration, fixtures
notebooks/     research only, never imported by src
scripts/       one-off utilities
docs/          architecture notes and decision records
```

Dependency direction: `data -> features -> strategies/ml -> signals -> risk -> paper`.
`agents` reads from these and never writes to the money path. `risk` imports nothing
from `agents`.

## Develop

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.13 for you).

```powershell
uv sync --group dev
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
```

Copy `.env.example` to `.env` for local settings. Never commit `.env`.
