from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quantara.api.app import create_app
from quantara.paper.journal import PaperJournal


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "study.json").write_text(json.dumps({"ok": 1}))
    j = PaperJournal(tmp_path / "paper" / "replay.sqlite")
    t = datetime(2026, 1, 5, 9, 15)
    j.set_meta("start_cash", "1000000.0")
    oid = j.order(t, "TCS", "BUY", 10, 100.0, "filled", "", "test")
    j.fill(oid, t, "TCS", "BUY", 10, 100.0, 1.0)
    oid = j.order(t, "TCS", "SELL", 4, 110.0, "filled", "", "test")
    j.fill(oid, t, "TCS", "SELL", 4, 110.0, 1.0)
    j.order(t, "INFY", "BUY", 5, 50.0, "rejected", "size", "test")
    j.equity(t, 999_000.0, 1_000.0)
    j.equity(datetime(2026, 1, 6), 998_000.0, 1_000.0)
    j.event(t, "decision", json.dumps({"TCS": 0.1}))
    j.close()
    return TestClient(create_app(tmp_path))


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok", "mode": "paper_only"}


def test_journals_listing(client: TestClient) -> None:
    got = {j["name"]: j["available"] for j in client.get("/api/journals").json()}
    assert got == {"live": False, "replay": True}


def test_summary_and_drawdown(client: TestClient) -> None:
    s = client.get("/api/journals/replay/summary").json()
    assert s["equity"] == 998_000.0 + 1_000.0
    assert s["max_drawdown"] < 0
    assert s["counts"]["fills"] == 2


def test_positions_from_fills(client: TestClient) -> None:
    pos = client.get("/api/journals/replay/positions").json()
    assert pos == [
        {
            "symbol": "TCS",
            "qty": 6,
            "avg_cost": 100.0,
            "last_fill_price": 110.0,
            "unrealised_pct": pytest.approx(0.1),
        }
    ]


def test_orders_events_risk(client: TestClient) -> None:
    assert len(client.get("/api/journals/replay/orders").json()) == 3
    ev = client.get("/api/journals/replay/events", params={"kind": "decision"}).json()
    assert ev[0]["detail"] == {"TCS": 0.1}
    assert client.get("/api/journals/replay/risk").json()["rejected_orders"] == 1


def test_missing_journal_is_404_and_unknown_name_rejected(client: TestClient) -> None:
    assert client.get("/api/journals/live/summary").status_code == 404
    assert client.get("/api/journals/other/summary").status_code == 404


def test_runs_and_path_traversal(client: TestClient) -> None:
    assert client.get("/api/runs").json() == ["study"]
    assert client.get("/api/runs/study").json() == {"ok": 1}
    assert client.get("/api/runs/..%2Fpaper%2Freplay").status_code == 404


def test_universe_has_50(client: TestClient) -> None:
    assert client.get("/api/universe", params={"on": "2024-01-02"}).json()["count"] == 50


def test_api_is_read_only(client: TestClient) -> None:
    assert client.post("/api/journals/replay/orders", json={}).status_code == 405


def test_limits_profiles(client: TestClient) -> None:
    swing = client.get("/api/limits/swing").json()
    intraday = client.get("/api/limits/default").json()
    assert swing["max_open_positions"] > intraday["max_open_positions"]
    assert client.get("/api/limits/nope").status_code == 404
