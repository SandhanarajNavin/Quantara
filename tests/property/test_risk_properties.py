"""Properties the risk engine must hold for ANY sequence of orders, prices and times."""

from __future__ import annotations

from datetime import datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from quantara.risk import OrderIntent, RiskEngine, Side, bar_exit, load_limits

EQ = 1_000_000.0
SYMS = ["A", "B", "C", "D", "E", "F", "G"]
T0 = datetime(2026, 12, 28, 9, 15)

step = st.tuples(
    st.sampled_from(SYMS),
    st.sampled_from([Side.BUY, Side.SELL]),
    st.integers(min_value=1, max_value=4000),
    st.floats(min_value=1.0, max_value=3000.0, allow_nan=False),
    st.integers(min_value=0, max_value=400),  # minutes after 09:15 (to 15:55)
    st.floats(min_value=0.90, max_value=1.10),  # equity drift factor
)


@settings(max_examples=300, deadline=None)
@given(st.lists(step, min_size=1, max_size=60))
def test_limits_always_hold_and_halts_only_allow_reductions(steps):
    lim = load_limits()
    e = RiskEngine(lim, EQ, T0)
    equity = EQ
    for sym, side, qty, price, minute, drift in steps:
        ts = T0 + timedelta(minutes=minute)
        equity = EQ * drift
        e.on_time(ts, equity)
        before = e.positions[sym].qty if sym in e.positions else 0
        was_halted = e.halted
        d = e.check_order(OrderIntent(sym, side, qty, price, ts), equity)
        if not d.approved:
            continue
        e.record_fill(sym, side, qty, price, ts)
        after = e.positions[sym].qty if sym in e.positions else 0

        if was_halted or not (lim.session_open <= ts.time() < lim.entry_cutoff):
            assert abs(after) < abs(before), "only reductions allowed when halted or after cutoff"
            assert before == 0 or (after > 0) == (before > 0) or after == 0
        assert after >= 0 or lim.allow_short
        assert len(e.positions) <= lim.max_open_positions
        if abs(after) > abs(before):  # an entry or add: it passed the size and exposure caps
            assert abs(after) * price <= lim.max_position_pct * equity + 1e-6
            assert e.gross_exposure() <= lim.max_gross_exposure_pct * equity + 1e-6


@settings(max_examples=200, deadline=None)
@given(
    st.lists(st.tuples(st.sampled_from(SYMS), st.integers(1, 500)), max_size=6),
    st.integers(min_value=0, max_value=45),
)
def test_square_off_always_covers_every_open_position(entries, minutes_after):
    e = RiskEngine(load_limits(), EQ, T0)
    for sym, qty in entries:
        e.record_fill(sym, Side.BUY, qty, 100.0, T0)
    ts = datetime(2026, 12, 28, 15, 15) + timedelta(minutes=minutes_after)
    sigs = e.on_time(ts, EQ)
    assert {s.symbol for s in sigs} == set(e.positions)
    assert all(s.qty == e.positions[s.symbol].qty for s in sigs)


@settings(max_examples=100, deadline=None)
@given(st.floats(min_value=-0.5, max_value=0.5), st.floats(min_value=0.0, max_value=0.9))
def test_daily_loss_halt_is_latched(day_return, recovery):
    target = load_limits().daily_profit_target_pct
    assert target is not None
    e = RiskEngine(load_limits(), EQ, T0)
    equity = EQ * (1 + day_return)
    e.on_time(T0 + timedelta(minutes=30), equity)
    was_halted = e.halted
    # whatever equity does afterwards, a halt never lifts by itself
    e.on_time(T0 + timedelta(minutes=60), EQ * (1 + recovery))
    assert (not was_halted) or e.halted
    assert e.halted == (
        was_halted
        or EQ * (1 + recovery) - EQ <= -load_limits().daily_loss_limit_pct * EQ
        or EQ * (1 + recovery) - EQ >= target * EQ
    )


@settings(max_examples=500, deadline=None)
@given(
    st.sampled_from([1, -1]),
    st.floats(min_value=10, max_value=1000),
    st.floats(min_value=0.5, max_value=1.5),
    st.floats(min_value=0.5, max_value=1.5),
    st.floats(min_value=0.0, max_value=0.2),
    st.floats(min_value=0.0, max_value=0.2),
)
def test_bar_exit_never_fills_better_than_the_stop(sign, entry, o_f, c_f, up, down):
    lim = load_limits()
    stop = entry * (1 - sign * lim.stop_loss_pct)
    target = entry * (1 + sign * lim.take_profit_pct)
    o = entry * o_f
    h = max(o, entry * c_f) * (1 + up)
    low = min(o, entry * c_f) * (1 - down)
    res = bar_exit(sign, stop, target, o, h, low)
    if res is None:
        # nothing was triggered: the bar stayed strictly between stop and target
        lo_, hi_ = (stop, target) if sign > 0 else (target, stop)
        assert lo_ < low <= h < hi_ and lo_ < o < hi_
        return
    reason, price = res
    if reason == "stop_loss":
        assert price <= stop if sign > 0 else price >= stop  # never better than the stop
    else:
        assert price >= target if sign > 0 else price <= target  # never worse than the target
    assert low - 1e-9 <= price <= h + 1e-9 or price == o
