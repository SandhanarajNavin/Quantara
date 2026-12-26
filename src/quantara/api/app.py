"""Read-only HTTP API over paper-trading journals and saved run reports.

Nothing here can place, modify or cancel an order: every route is a GET and the journals are
opened read-only. The dashboard talks to this and nothing else.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from quantara.data.membership import load_spells, members_on
from quantara.risk.limits import load_limits

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = ROOT / "data"

# Journals we expose by name. "replay" is a backtest over history, not forward paper trading.
JOURNAL_KINDS = {
    "live": "forward paper trading (real-time decisions, simulated fills)",
    "replay": "historical replay (a backtest, not forward paper trading)",
}

CAVEATS = [
    "Paper trading only: orders are simulated, no broker is connected.",
    "Transaction-cost rates are unverified placeholders until checked against a contract note.",
    "NIFTY 50 history is rebuilt from a swap list; HDFC, CAIRN and LTIM have no price data.",
    "Replay results use hindsight-free decisions but are still an in-sample research exercise.",
    "No edge has been demonstrated net of costs for intraday strategies.",
]


def create_app(data_dir: Path | None = None) -> FastAPI:
    base = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    paper_dir = base / "paper"
    runs_dir = base / "runs"

    app = FastAPI(title="Quantara API", version="0.1.0", docs_url="/docs")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    def connect(name: str) -> sqlite3.Connection:
        if name not in JOURNAL_KINDS:
            raise HTTPException(404, f"unknown journal {name!r}")
        path = paper_dir / f"{name}.sqlite"
        if not path.exists():
            raise HTTPException(404, f"journal {name!r} has no data yet")
        db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        return db

    def query(name: str, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        db = connect(name)
        try:
            return [dict(r) for r in db.execute(sql, args).fetchall()]
        finally:
            db.close()

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "mode": "paper_only"}

    @app.get("/api/caveats")
    def caveats() -> list[str]:
        return CAVEATS

    @app.get("/api/journals")
    def journals() -> list[dict[str, Any]]:
        return [
            {
                "name": n,
                "description": d,
                "available": (paper_dir / f"{n}.sqlite").exists(),
            }
            for n, d in JOURNAL_KINDS.items()
        ]

    @app.get("/api/journals/{name}/summary")
    def summary(name: str) -> dict[str, Any]:
        meta = {r["key"]: r["value"] for r in query(name, "SELECT key, value FROM meta")}
        eq = query(name, "SELECT * FROM equity ORDER BY ts ASC")
        start = float(meta.get("start_cash", eq[0]["equity"] if eq else 0.0))
        last = eq[-1] if eq else None
        peak, max_dd = 0.0, 0.0
        for r in eq:
            peak = max(peak, r["equity"])
            if peak > 0:
                max_dd = min(max_dd, r["equity"] / peak - 1)
        counts = {
            t: query(name, f"SELECT COUNT(*) AS n FROM {t}")[0]["n"]
            for t in ("orders", "fills", "events")
        }
        costs = query(name, "SELECT COALESCE(SUM(cost),0) AS c FROM fills")[0]["c"]
        return {
            "name": name,
            "kind": JOURNAL_KINDS[name],
            "start_cash": start,
            "equity": last["equity"] if last else None,
            "cash": last["cash"] if last else None,
            "as_of": last["ts"] if last else None,
            "total_return": (last["equity"] / start - 1) if last and start else None,
            "max_drawdown": max_dd,
            "total_costs": costs,
            "counts": counts,
            "meta": meta,
        }

    @app.get("/api/journals/{name}/equity")
    def equity(name: str) -> list[dict[str, Any]]:
        return query(name, "SELECT * FROM equity ORDER BY ts ASC")

    @app.get("/api/journals/{name}/positions")
    def positions(name: str) -> list[dict[str, Any]]:
        """Open positions rebuilt from fills (avg cost, last fill price as the mark)."""
        book: dict[str, dict[str, float]] = {}
        for f in query(name, "SELECT * FROM fills ORDER BY id ASC"):
            p = book.setdefault(f["symbol"], {"qty": 0.0, "avg_cost": 0.0, "last": 0.0})
            if f["side"] == "BUY":
                total = p["avg_cost"] * p["qty"] + f["price"] * f["qty"]
                p["qty"] += f["qty"]
                p["avg_cost"] = total / p["qty"] if p["qty"] else 0.0
            else:
                p["qty"] -= f["qty"]
            p["last"] = f["price"]
        return [
            {
                "symbol": s,
                "qty": int(p["qty"]),
                "avg_cost": p["avg_cost"],
                "last_fill_price": p["last"],
                "unrealised_pct": (p["last"] / p["avg_cost"] - 1) if p["avg_cost"] else None,
            }
            for s, p in sorted(book.items())
            if p["qty"] > 0
        ]

    @app.get("/api/journals/{name}/orders")
    def orders(name: str, limit: int = Query(200, ge=1, le=2000)) -> list[dict[str, Any]]:
        return query(name, "SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,))

    @app.get("/api/journals/{name}/fills")
    def fills(name: str, limit: int = Query(200, ge=1, le=2000)) -> list[dict[str, Any]]:
        return query(name, "SELECT * FROM fills ORDER BY id DESC LIMIT ?", (limit,))

    @app.get("/api/journals/{name}/events")
    def events(
        name: str, kind: str | None = None, limit: int = Query(200, ge=1, le=2000)
    ) -> list[dict[str, Any]]:
        if kind:
            rows = query(
                name, "SELECT * FROM events WHERE kind=? ORDER BY id DESC LIMIT ?", (kind, limit)
            )
        else:
            rows = query(name, "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            with contextlib.suppress(TypeError, ValueError):
                r["detail"] = json.loads(r["detail"])
        return rows

    @app.get("/api/journals/{name}/risk")
    def risk(name: str) -> dict[str, Any]:
        halts = query(
            name,
            "SELECT * FROM events WHERE kind IN ('halt','kill_switch','exit') ORDER BY id DESC "
            "LIMIT 50",
        )
        rejected = query(name, "SELECT COUNT(*) AS n FROM orders WHERE status LIKE 'reject%'")[0][
            "n"
        ]
        meta = {r["key"]: r["value"] for r in query(name, "SELECT key, value FROM meta")}
        return {
            "halted": any(h["kind"] in ("halt", "kill_switch") for h in halts),
            "rejected_orders": rejected,
            "recent_risk_events": halts,
            "last_run_date": meta.get("last_run_date"),
        }

    @app.get("/api/limits/{profile}")
    def limits(profile: str) -> dict[str, Any]:
        if profile not in ("default", "swing"):
            raise HTTPException(404, f"unknown risk profile {profile!r}")
        return load_limits(ROOT / "config" / "risk" / f"{profile}.yaml").model_dump(mode="json")

    @app.get("/api/runs")
    def runs() -> list[str]:
        return sorted(p.stem for p in runs_dir.glob("*.json")) if runs_dir.exists() else []

    @app.get("/api/runs/{name}")
    def run(name: str) -> Any:
        path = runs_dir / f"{name}.json"
        if not path.resolve().is_relative_to(runs_dir.resolve()) or not path.exists():
            raise HTTPException(404, f"no run report {name!r}")
        return json.loads(path.read_text(encoding="utf-8"))

    @app.get("/api/universe")
    def universe(on: date | None = None) -> dict[str, Any]:
        day = on or date.today()
        members = sorted(members_on(load_spells(), day))
        return {"date": day.isoformat(), "count": len(members), "members": members}

    return app


app = create_app()
