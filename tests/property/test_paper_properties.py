from __future__ import annotations

from datetime import datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.core.paths import CONFIG_DIR
from quantara.paper import PaperBroker, PaperExecutor, PaperJournal
from quantara.risk import RiskEngine, Side, load_limits

T0 = datetime(2026, 12, 28, 9, 15)
step = st.tuples(
    st.sampled_from(["A", "B", "C", "D"]),
    st.sampled_from([Side.BUY, Side.SELL]),
    st.integers(1, 3000),
    st.floats(1.0, 2000.0, allow_nan=False),
    st.integers(0, 380),
    st.one_of(st.none(), st.integers(0, 100_000)),
)


@settings(max_examples=200, deadline=None)
@given(st.lists(step, min_size=1, max_size=50))
def test_cash_and_holdings_never_go_negative_and_journal_matches_broker(steps):
    cost = CncCostModel(load_cost_schedule(CONFIG_DIR / "costs" / "mis_charges.yaml"))
    ex = PaperExecutor(
        PaperBroker(1_000_000.0, cost), RiskEngine(load_limits(), 1_000_000.0, T0), PaperJournal()
    )
    for sym, side, qty, price, minute, vol in steps:
        ts = T0 + timedelta(minutes=minute)
        ex.submit(sym, side, qty, price, ts, vol)
        ex.on_time(ts)
        assert ex.broker.cash >= -1e-6
        assert all(q > 0 for q in ex.broker.holdings.values())
        # the risk engine and the broker agree on every position
        assert {s: p.qty for s, p in ex.risk.positions.items()} == ex.broker.holdings
    fills = ex.journal.rows("fills", limit=100_000)
    net = {}
    for f in fills:
        net[f["symbol"]] = net.get(f["symbol"], 0) + (f["qty"] if f["side"] == "BUY" else -f["qty"])
    assert {s: q for s, q in net.items() if q} == ex.broker.holdings
