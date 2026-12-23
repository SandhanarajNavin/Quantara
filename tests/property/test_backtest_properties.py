"""Property tests: invariants the engine must keep for ANY prices and portfolios."""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
from hypothesis import given, settings
from hypothesis import strategies as st

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.backtest.engine import run_backtest

MODEL = CncCostModel(load_cost_schedule())
SYMBOLS = ["AAA", "BBB", "CCC"]


def build_panel(paths: dict[str, list[float]]) -> pl.DataFrame:
    n = len(next(iter(paths.values())))
    rows = [
        {
            "date": date(2024, 1, 1) + timedelta(days=i),
            "symbol": s,
            "open": p[i],
            "close": p[(i + 1) % n] if i % 2 else p[i],  # close differs from open on odd days
            "volume": 1_000_000,
            "tradable": True,
        }
        for s, p in paths.items()
        for i in range(n)
    ]
    return pl.DataFrame(rows)


prices = st.floats(min_value=1.0, max_value=5000.0, allow_nan=False, allow_infinity=False)


@st.composite
def scenario(draw):
    n = draw(st.integers(min_value=6, max_value=20))
    paths = {s: draw(st.lists(prices, min_size=n, max_size=n)) for s in SYMBOLS}
    decisions = []
    for _ in range(draw(st.integers(min_value=1, max_value=4))):
        day = draw(st.integers(min_value=0, max_value=n - 1))
        raw = [draw(st.floats(min_value=0.0, max_value=1.0)) for _ in SYMBOLS]
        total = sum(raw) or 1.0
        scale = draw(st.floats(min_value=0.0, max_value=1.0)) / total
        decisions.append((day, {s: w * scale for s, w in zip(SYMBOLS, raw, strict=True)}))
    capital = draw(st.floats(min_value=10_000, max_value=5_000_000))
    return paths, decisions, capital


def to_targets(decisions) -> pl.DataFrame:
    rows = {}
    for day, weights in decisions:  # later decisions on the same day replace earlier ones
        rows[day] = weights
    return pl.DataFrame(
        [
            {"date": date(2024, 1, 1) + timedelta(days=d), "symbol": s, "weight": w}
            for d, ws in rows.items()
            for s, w in ws.items()
        ],
        schema={"date": pl.Date, "symbol": pl.String, "weight": pl.Float64},
    )


@settings(max_examples=150, deadline=None)
@given(scenario())
def test_accounting_invariants_hold_for_any_prices_and_weights(s) -> None:
    paths, decisions, capital = s
    result = run_backtest(build_panel(paths), to_targets(decisions), MODEL, capital)

    eq = result.equity
    assert min(eq["cash"].to_list()) >= -1e-6  # never spends money it does not have
    resid = (eq["equity"] - eq["cash"] - eq["positions_value"]).abs()
    # relative tolerance: equity can reach 1e10 when random prices spike
    assert (resid <= 1e-9 * eq["equity"].abs() + 1e-6).all()
    assert (eq["equity"] > 0).all()
    if not result.trades.is_empty():
        assert min(result.trades["costs"].to_list()) >= 0
        assert min(result.trades["qty"].to_list()) > 0  # whole, positive share counts only
        # every trade executes after the decision that caused it
        assert (result.trades["date"] > result.trades["signal_date"]).all()


@settings(max_examples=100, deadline=None)
@given(
    price=prices,
    capital=st.floats(min_value=10_000, max_value=5_000_000),
    weight=st.floats(0.05, 1.0),
)
def test_round_trip_at_a_flat_price_loses_exactly_the_costs(
    price: float, capital: float, weight: float
) -> None:
    from quantara.backtest.costs import CostSchedule

    base = load_cost_schedule()
    no_slip = CostSchedule(**{**base.__dict__, "slippage": 0.0})
    model = CncCostModel(no_slip)
    n = 6
    panel = pl.DataFrame(
        [
            {
                "date": date(2024, 1, 1) + timedelta(days=i),
                "symbol": "AAA",
                "open": price,
                "close": price,
                "volume": 10**9,
                "tradable": True,
            }
            for i in range(n)
        ]
    )
    targets = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 3)],
            "symbol": ["AAA", "AAA"],
            "weight": [weight, 0.0],
        },
        schema={"date": pl.Date, "symbol": pl.String, "weight": pl.Float64},
    )
    result = run_backtest(panel, targets, model, capital)
    if result.trades.is_empty():  # weight too small to buy even one share
        assert abs(result.final_equity - capital) < 1e-6
        return
    assert result.equity["positions_value"][-1] == 0
    assert abs(result.final_equity - (capital - result.total_costs)) < 1e-4
