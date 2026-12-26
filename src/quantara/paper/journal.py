"""Append-only SQLite journal of everything the paper account does (orders, fills, equity, events).

The API and dashboard read from it, so it is the single record of what the paper account did.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY, ts TEXT, symbol TEXT, side TEXT, qty INTEGER, ref_price REAL,
    status TEXT, reason TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS fills (
    id INTEGER PRIMARY KEY, order_id INTEGER, ts TEXT, symbol TEXT, side TEXT, qty INTEGER,
    price REAL, cost REAL);
CREATE TABLE IF NOT EXISTS equity (
    ts TEXT PRIMARY KEY, cash REAL, positions_value REAL, equity REAL);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


class PaperJournal:
    def __init__(self, path: Path | str = ":memory:") -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def order(
        self,
        ts: datetime,
        symbol: str,
        side: str,
        qty: int,
        ref_price: float,
        status: str,
        reason: str = "",
        source: str = "",
    ) -> int:
        cur = self.db.execute(
            "INSERT INTO orders (ts,symbol,side,qty,ref_price,status,reason,source) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (ts.isoformat(), symbol, side, qty, ref_price, status, reason, source),
        )
        self.db.commit()
        return int(cur.lastrowid or 0)

    def fill(
        self,
        order_id: int,
        ts: datetime,
        symbol: str,
        side: str,
        qty: int,
        price: float,
        cost: float,
    ) -> None:
        self.db.execute(
            "INSERT INTO fills (order_id,ts,symbol,side,qty,price,cost) VALUES (?,?,?,?,?,?,?)",
            (order_id, ts.isoformat(), symbol, side, qty, price, cost),
        )
        self.db.commit()

    def equity(self, ts: datetime, cash: float, positions_value: float) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO equity (ts,cash,positions_value,equity) VALUES (?,?,?,?)",
            (ts.isoformat(), cash, positions_value, cash + positions_value),
        )
        self.db.commit()

    def event(self, ts: datetime, kind: str, detail: str = "") -> None:
        self.db.execute(
            "INSERT INTO events (ts,kind,detail) VALUES (?,?,?)", (ts.isoformat(), kind, detail)
        )
        self.db.commit()

    def get_meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta (key,value) VALUES (?,?)", (key, value))
        self.db.commit()

    def fills_in_order(self) -> list[dict]:
        cur = self.db.execute("SELECT * FROM fills ORDER BY id ASC")
        return [dict(r) for r in cur.fetchall()]

    def events_of(self, kind: str) -> list[dict]:
        cur = self.db.execute("SELECT * FROM events WHERE kind=? ORDER BY id ASC", (kind,))
        return [dict(r) for r in cur.fetchall()]

    def rows(self, table: str, limit: int = 500) -> list[dict]:
        if table not in {"orders", "fills", "equity", "events"}:
            raise ValueError(f"unknown table {table!r}")
        order = "ts" if table == "equity" else "id"
        cur = self.db.execute(f"SELECT * FROM {table} ORDER BY {order} DESC LIMIT ?", (limit,))
        return [dict(r) for r in cur.fetchall()]

    def close(self) -> None:
        self.db.close()
