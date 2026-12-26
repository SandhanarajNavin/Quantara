from __future__ import annotations

from datetime import datetime, time

import pytest

from quantara.core.logging import configure_logging
from quantara.risk import OrderIntent, RiskEngine, Side, bar_exit, load_limits
from quantara.risk.limits import RiskLimits

DAY = (2026, 12, 28)


def at(h: int, m: int = 0) -> datetime:
    return datetime(*DAY, h, m)


def limits(**over) -> RiskLimits:
    base = load_limits().model_dump()
    base.update(over)
    return RiskLimits(**base)


def engine(kill=None, **over) -> RiskEngine:
    return RiskEngine(limits(**over), 1_000_000.0, at(9, 15), kill_switch=kill)


def buy(sym="AAA", qty=100, price=100.0, ts=None, side=Side.BUY) -> OrderIntent:
    return OrderIntent(sym, side, qty, price, ts or at(10))


def fill(e: RiskEngine, sym="AAA", qty=100, price=100.0, side=Side.BUY, ts=None) -> None:
    e.record_fill(sym, side, qty, price, ts or at(10))


EQ = 1_000_000.0


def test_shipped_limits_are_valid_and_tight():
    lim = load_limits()
    assert lim.stop_loss_pct < lim.take_profit_pct
    assert lim.session_open < lim.entry_cutoff < lim.square_off == time(15, 15)
    assert not lim.allow_short


def test_inconsistent_limits_are_rejected():
    with pytest.raises(ValueError):
        limits(entry_cutoff="15:20")  # after square-off
    with pytest.raises(ValueError):
        limits(price_bands={"AAA": (120.0, 100.0)})
    with pytest.raises(ValueError):
        limits(stop_loss_pct=0)


def test_normal_order_is_approved():
    d = engine().check_order(buy(), EQ)
    assert d.approved and not d.reasons


def test_position_size_cap_is_exact():
    e = engine()  # 10% of 1,000,000 = 100,000
    assert e.check_order(buy(qty=1000, price=100.0), EQ).approved
    d = e.check_order(buy(qty=1001, price=100.0), EQ)
    assert not d.approved and "max_position_size" in d.reasons


def test_adding_to_a_position_counts_the_whole_position():
    e = engine()
    fill(e, qty=600, price=100.0)
    assert not e.check_order(buy(qty=500), EQ).approved  # 1,100 shares = 110k
    assert e.check_order(buy(qty=400), EQ).approved


def test_max_open_positions():
    e = engine(max_open_positions=2)
    fill(e, "A")
    fill(e, "B")
    d = e.check_order(buy("C"), EQ)
    assert not d.approved and "max_open_positions" in d.reasons
    assert e.check_order(buy("A", qty=10), EQ).approved  # adding to an existing one is fine


def test_gross_exposure_cap():
    e = engine(max_gross_exposure_pct=0.15, max_position_pct=0.10)
    fill(e, "A", qty=1000)  # 100k
    d = e.check_order(buy("B", qty=1000), EQ)  # +100k -> 20% > 15%
    assert not d.approved and "max_gross_exposure" in d.reasons


def test_entry_window_blocks_entries_but_not_exits():
    e = engine()
    for ts in (at(9, 14), at(15, 0), at(15, 10)):
        d = e.check_order(buy(ts=ts), EQ)
        assert not d.approved and "outside_entry_window" in d.reasons
    fill(e)
    sell = buy(side=Side.SELL, qty=100, ts=at(15, 10))
    d = e.check_order(sell, EQ)
    assert d.approved and d.reduce_only


def test_shorting_is_blocked_unless_allowed():
    e = engine()
    d = e.check_order(buy(side=Side.SELL), EQ)
    assert not d.approved and "short_not_allowed" in d.reasons
    fill(e, qty=50)
    over = e.check_order(buy(side=Side.SELL, qty=80), EQ)  # would flip to short
    assert not over.approved
    assert engine(allow_short=True).check_order(buy(side=Side.SELL), EQ).approved


def test_price_band_blocks_entries_and_exits_open_positions():
    e = engine(price_bands={"AAA": (95.0, 110.0)})
    assert not e.check_order(buy(price=111.0), EQ).approved
    fill(e, price=100.0)
    sigs = e.on_tick("AAA", 111.0, at(11))
    assert [s.reason for s in sigs] == ["band_breach"]
    assert [s.reason for s in e.on_tick("AAA", 94.0, at(11))] == ["stop_loss"]  # stop wins


def test_stop_loss_and_take_profit_levels_long_and_short():
    e = engine(allow_short=True)
    fill(e, qty=100, price=100.0)
    p = e.positions["AAA"]
    assert p.stop_price == pytest.approx(99.0) and p.target_price == pytest.approx(102.0)
    assert e.on_tick("AAA", 99.5, at(11)) == []
    assert e.on_tick("AAA", 99.0, at(11))[0].reason == "stop_loss"
    assert e.on_tick("AAA", 102.0, at(11))[0].reason == "take_profit"
    fill(e, "BBB", qty=100, price=100.0, side=Side.SELL)
    q = e.positions["BBB"]
    assert q.qty == -100 and q.stop_price == pytest.approx(101.0)
    assert e.on_tick("BBB", 101.0, at(11))[0].reason == "stop_loss"
    assert e.on_tick("BBB", 98.0, at(11))[0].reason == "take_profit"


def test_fills_average_realise_pnl_and_flip():
    e = engine(allow_short=True)
    fill(e, qty=100, price=100.0)
    fill(e, qty=100, price=110.0)
    assert e.positions["AAA"].avg_price == pytest.approx(105.0)
    fill(e, qty=50, price=115.0, side=Side.SELL)
    assert e.realized_pnl == pytest.approx(500.0)
    fill(e, qty=200, price=100.0, side=Side.SELL)  # closes 150, flips to -50
    assert e.realized_pnl == pytest.approx(500.0 + 150 * (100.0 - 105.0))
    assert e.positions["AAA"].qty == -50 and e.positions["AAA"].avg_price == 100.0
    fill(e, qty=50, price=90.0)
    assert "AAA" not in e.positions


def test_daily_loss_limit_halts_liquidates_and_blocks_new_entries():
    e = engine()
    fill(e)
    assert e.on_time(at(11), 990_000.0) == []  # -1%, inside the 2% limit
    sigs = e.on_time(at(11, 5), 980_000.0)  # -2%
    assert e.halted and e.halt_reason == "daily_loss_limit"
    assert [s.symbol for s in sigs] == ["AAA"] and sigs[0].reason == "daily_loss_limit"
    d = e.check_order(buy("BBB"), 980_000.0)
    assert not d.approved and any(r.startswith("halted") for r in d.reasons)
    assert e.check_order(buy(side=Side.SELL, qty=100), 980_000.0).approved  # can still exit
    assert e.on_time(at(11, 6), 1_000_000.0)  # latched: still liquidating after recovery


def test_daily_profit_target_locks_in_the_day():
    e = engine()
    fill(e)
    sigs = e.on_time(at(12), 1_030_000.0)
    assert e.halt_reason == "daily_profit_target" and sigs
    assert not e.check_order(buy("BBB"), 1_030_000.0).approved


def test_profit_target_can_be_disabled():
    e = engine(daily_profit_target_pct=None)
    assert e.on_time(at(12), 1_500_000.0) == [] and not e.halted


def test_time_limit_halt():
    e = engine(time_limit_minutes=60)
    fill(e)
    assert e.on_time(at(10, 14), EQ) == []
    assert e.on_time(at(10, 15), EQ)[0].reason == "time_limit"
    assert e.halted


def test_square_off_returns_every_position_without_a_halt():
    e = engine()
    fill(e, "A")
    fill(e, "B")
    assert e.on_time(at(15, 14), EQ) == []
    sigs = e.on_time(at(15, 15), EQ)
    assert {s.symbol for s in sigs} == {"A", "B"} and {s.reason for s in sigs} == {"square_off"}
    assert not e.halted


def test_kill_switch_latches_and_needs_explicit_clearing():
    flag = {"on": False}
    e = engine(kill=lambda: flag["on"])
    fill(e)
    assert e.check_order(buy("B"), EQ).approved
    flag["on"] = True
    d = e.check_order(buy("B"), EQ)
    assert not d.approved and "halted:kill_switch" in d.reasons
    flag["on"] = False  # switch released, engine stays halted
    assert not e.check_order(buy("B"), EQ).approved
    assert e.on_time(at(11), EQ)[0].reason == "kill_switch"
    e.new_day(EQ)  # a new day does not clear a kill switch
    assert e.halted
    flag["on"] = True
    with pytest.raises(RuntimeError):
        e.clear_kill_switch()
    flag["on"] = False
    e.clear_kill_switch()
    assert not e.halted and e.check_order(buy("B"), EQ).approved


def test_unreadable_kill_switch_stops_trading():
    def broken() -> bool:
        raise OSError("disk gone")

    e = engine(kill=broken)
    assert not e.check_order(buy(), EQ).approved and e.halted


def test_new_day_resets_day_halts():
    e = engine()
    e.on_time(at(11), 970_000.0)
    assert e.halted
    e.new_day(970_000.0)
    assert not e.halted and e.check_order(buy(), 970_000.0).approved


@pytest.mark.parametrize(
    "intent,equity,reason",
    [
        (buy(qty=0), EQ, "invalid_qty"),
        (buy(qty=-5), EQ, "invalid_qty"),
        (buy(price=0.0), EQ, "invalid_price"),
        (buy(price=float("nan")), EQ, "invalid_price"),
        (buy(price=float("inf")), EQ, "invalid_price"),
        (buy(), 0.0, "invalid_equity"),
        (buy(), float("nan"), "invalid_equity"),
    ],
)
def test_garbage_input_is_rejected(intent, equity, reason):
    d = engine().check_order(intent, equity)
    assert not d.approved and reason in d.reasons


def test_internal_error_fails_closed(monkeypatch):
    e = engine()

    def boom(*a, **k):
        raise RuntimeError("bug")

    monkeypatch.setattr(e, "_check_order", boom)
    d = e.check_order(buy(), EQ)
    assert not d.approved and d.reasons == ("internal_error:RuntimeError",)


def test_order_count_cap_applies_to_entries_only():
    e = engine(max_orders_per_day=2, max_open_positions=5)
    assert e.check_order(buy("A"), EQ).approved
    assert e.check_order(buy("B"), EQ).approved
    d = e.check_order(buy("C"), EQ)
    assert not d.approved and "max_orders_per_day" in d.reasons
    fill(e, "A")
    assert e.check_order(buy("A", side=Side.SELL), EQ).approved  # exit still allowed


def test_garbage_ticks_are_ignored():
    e = engine()
    fill(e)
    assert e.on_tick("AAA", float("nan"), at(11)) == []
    assert e.on_tick("AAA", -1.0, at(11)) == []


@pytest.mark.parametrize(
    "qty,o,h,low,expected",
    [
        (1, 100, 100.5, 99.5, None),  # quiet bar
        (1, 100, 103, 99.5, ("take_profit", 102.0)),
        (1, 100, 100.5, 98.0, ("stop_loss", 99.0)),
        (1, 98.0, 99, 97, ("stop_loss", 98.0)),  # gap down through the stop fills at the open
        (1, 103.0, 104, 102, ("take_profit", 103.0)),  # gap up through the target
        (1, 100, 103, 98, ("stop_loss", 99.0)),  # touches both: stop assumed first
        (-1, 100, 100.5, 99.5, None),
        (-1, 100, 100.5, 97, ("take_profit", 98.0)),
        (-1, 100, 102, 99.5, ("stop_loss", 101.0)),
        (-1, 102.0, 103, 101, ("stop_loss", 102.0)),  # gap up through a short's stop
    ],
)
def test_bar_exit(qty, o, h, low, expected):
    stop, target = (99.0, 102.0) if qty > 0 else (101.0, 98.0)
    assert bar_exit(qty, stop, target, o, h, low) == expected


def test_structlog_configures_and_engine_logs(capsys):
    configure_logging("INFO", json=True)
    engine().check_order(buy(qty=10_000), EQ)
    out = capsys.readouterr().out
    assert "order_rejected" in out and "max_position_size" in out
