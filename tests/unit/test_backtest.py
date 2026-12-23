"""Backtester tests. The P&L tests recompute every number independently of the code under
test, using plain arithmetic on the rates written out in the test itself."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date, timedelta

import polars as pl
import pytest

from quantara.backtest.benchmark import buy_and_hold_equity, buy_and_hold_targets
from quantara.backtest.costs import CncCostModel, CostSchedule, load_cost_schedule
from quantara.backtest.engine import max_affordable_shares, run_backtest
from quantara.backtest.metrics import compute_metrics, round_trip_stats

# Rates used by the hand calculations below (percent / 100).
STT = 0.001
EXCH = 0.0000297
SEBI = 0.000001
STAMP = 0.00015
GST = 0.18
DP = 13.5


def schedule(**overrides: float) -> CostSchedule:
    base = {
        "name": "test",
        "brokerage_pct": 0.0,
        "brokerage_flat_per_order": 0.0,
        "brokerage_cap_per_order": None,
        "stt_buy": STT,
        "stt_sell": STT,
        "exchange_txn": EXCH,
        "sebi_fee": SEBI,
        "stamp_duty_buy": STAMP,
        "gst": GST,
        "dp_charge_per_sell_scrip": DP,
        "slippage": 0.0,
    }
    return CostSchedule(**{**base, **overrides})  # type: ignore[arg-type]


def model(**overrides: float) -> CncCostModel:
    return CncCostModel(schedule(**overrides))


def hand_buy_cost(value: float) -> float:
    return (
        value * STT
        + value * EXCH
        + value * SEBI
        + value * STAMP
        + GST * (value * EXCH + value * SEBI)
    )


def hand_sell_cost(value: float) -> float:
    return value * STT + value * EXCH + value * SEBI + GST * (value * EXCH + value * SEBI + DP) + DP


DAYS = [date(2024, 1, 1) + timedelta(days=i) for i in range(10)]


def panel(
    symbol_bars: Mapping[str, Sequence[tuple[float, float]]],
    untradable: set[tuple[str, int]] | None = None,
):
    """symbol -> [(open, close), ...] per day, starting at DAYS[0]."""
    rows = []
    for sym, bars in symbol_bars.items():
        for i, (o, c) in enumerate(bars):
            rows.append(
                {
                    "date": DAYS[i],
                    "symbol": sym,
                    "open": o,
                    "close": c,
                    "volume": 1_000_000,
                    "tradable": (sym, i) not in (untradable or set()),
                }
            )
    return pl.DataFrame(rows)


def targets(*rows: tuple[int, str, float]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "date": [DAYS[i] for i, _, _ in rows],
            "symbol": [s for _, s, _ in rows],
            "weight": [w for _, _, w in rows],
        },
        schema={"date": pl.Date, "symbol": pl.String, "weight": pl.Float64},
    )


# ---- costs ----
def test_buy_and_sell_cost_components_match_hand_calculation() -> None:
    m = model()
    buy = m.buy_cost(100_000)
    assert buy.stt == pytest.approx(100.0)
    assert buy.exchange == pytest.approx(2.97)
    assert buy.sebi == pytest.approx(0.1)
    assert buy.stamp == pytest.approx(15.0)
    assert buy.gst == pytest.approx(0.18 * (2.97 + 0.1))
    assert buy.dp == 0.0
    assert buy.total == pytest.approx(hand_buy_cost(100_000))

    sell = m.sell_cost(100_000)
    assert sell.stamp == 0.0  # stamp duty is buy-side only
    assert sell.dp == pytest.approx(13.5)
    assert sell.gst == pytest.approx(
        0.18 * (2.97 + 0.1 + 13.5)
    )  # GST also applies to the DP charge
    assert sell.total == pytest.approx(hand_sell_cost(100_000))


def test_zero_value_costs_nothing_and_negative_is_rejected() -> None:
    assert model().sell_cost(0).total == 0.0  # no trade, no DP charge
    with pytest.raises(ValueError):
        model().buy_cost(-1)


def test_brokerage_percentage_flat_and_cap() -> None:
    pct = model(brokerage_pct=0.001).buy_cost(100_000)
    assert pct.brokerage == pytest.approx(100.0)
    capped = model(brokerage_pct=0.001, brokerage_cap_per_order=20.0).buy_cost(100_000)
    assert capped.brokerage == 20.0
    flat = model(brokerage_flat_per_order=20.0).buy_cost(1_000)
    assert flat.brokerage == 20.0
    # GST is charged on brokerage too
    assert flat.gst == pytest.approx(GST * (20.0 + 1_000 * EXCH + 1_000 * SEBI))


def test_shipped_schedule_loads_with_sane_rates() -> None:
    s = load_cost_schedule()
    assert s.stt_buy == pytest.approx(0.001)
    assert s.stamp_duty_buy == pytest.approx(0.00015)
    assert s.gst == pytest.approx(0.18)
    assert 0 < s.slippage < 0.01
    # round trip on Rs 1 lakh should cost a fraction of a percent, not more
    m = CncCostModel(s)
    assert 0.002 < (m.buy_cost(100_000).total + m.sell_cost(100_000).total) / 100_000 < 0.005


# ---- affordability ----
def test_max_affordable_shares_is_exact() -> None:
    m = model()
    price, cash = 100.0, 100_000.0
    n = max_affordable_shares(1000, price, cash, m)
    assert n == 998
    assert n * price + hand_buy_cost(n * price) <= cash
    assert (n + 1) * price + hand_buy_cost((n + 1) * price) > cash
    assert max_affordable_shares(10, price, cash, m) == 10  # already affordable
    assert max_affordable_shares(5, price, 50.0, m) == 0  # cannot afford even one


# ---- the done check: a hand-computed P&L ----
def test_buy_and_hold_round_trip_matches_hand_computed_pnl() -> None:
    #       day: 0         1 (buy)      2          3 (decide sell)  4 (sell)
    bars = [(100, 100), (100, 102), (103, 105), (108, 110), (112, 111)]
    p = panel({"AAA": bars})
    t = targets((0, "AAA", 1.0), (3, "AAA", 0.0))
    result = run_backtest(p, t, model(), initial_capital=100_000)

    # --- buy at day 1 open (100): 998 shares is the most that fits with costs
    shares = 998
    buy_value = shares * 100.0
    buy_cost = hand_buy_cost(buy_value)
    cash_after_buy = 100_000 - buy_value - buy_cost
    assert cash_after_buy == pytest.approx(81.6149, abs=1e-3)

    buys = result.trades.filter(pl.col("side") == "BUY")
    assert buys["date"].to_list() == [DAYS[1]]  # next day after the day-0 decision
    assert buys["qty"].to_list() == [shares]
    assert buys["price"].to_list() == [100.0]  # day-1 OPEN, not day-0 close
    assert buys["costs"][0] == pytest.approx(buy_cost)

    # --- equity is marked at each close
    eq = result.equity
    assert eq["equity"][0] == pytest.approx(100_000)  # day 0: nothing bought yet
    assert eq["equity"][1] == pytest.approx(cash_after_buy + shares * 102)
    assert eq["equity"][2] == pytest.approx(cash_after_buy + shares * 105)
    assert eq["equity"][3] == pytest.approx(cash_after_buy + shares * 110)

    # --- sell at day 4 open (112), the day after the day-3 decision
    sells = result.trades.filter(pl.col("side") == "SELL")
    assert sells["date"].to_list() == [DAYS[4]]
    assert sells["price"].to_list() == [112.0]
    sell_value = shares * 112.0
    sell_cost = hand_sell_cost(sell_value)
    assert sells["costs"][0] == pytest.approx(sell_cost)

    final_cash = cash_after_buy + sell_value - sell_cost
    assert result.final_equity == pytest.approx(final_cash)
    assert result.final_equity == pytest.approx(111_725.86, abs=0.01)
    assert result.equity["positions_value"][-1] == 0.0
    assert result.total_costs == pytest.approx(buy_cost + sell_cost)
    assert result.unfilled == []

    stats = round_trip_stats(result.trades)
    expected_pnl = (sell_value - sell_cost) - (buy_value + buy_cost)
    assert stats.round_trips == 1
    assert stats.expectancy == pytest.approx(expected_pnl)
    assert stats.win_rate == 1.0


def test_slippage_worsens_both_fills() -> None:
    p = panel({"AAA": [(100, 100), (100, 100), (100, 100), (100, 100), (100, 100)]})
    t = targets((0, "AAA", 0.5), (2, "AAA", 0.0))
    result = run_backtest(p, t, model(slippage=0.001), initial_capital=100_000)
    buy = result.trades.filter(pl.col("side") == "BUY")
    sell = result.trades.filter(pl.col("side") == "SELL")
    assert buy["price"][0] == pytest.approx(100.1)  # pays up
    assert sell["price"][0] == pytest.approx(99.9)  # receives less


# ---- timing and safety rules ----
def test_decision_on_last_day_is_never_executed() -> None:
    p = panel({"AAA": [(100, 100)] * 4})
    result = run_backtest(p, targets((3, "AAA", 1.0)), model(), initial_capital=10_000)
    assert result.trades.is_empty()
    assert result.unexecuted_decision_dates == [DAYS[3]]
    assert result.final_equity == 10_000


def test_no_trade_on_untradable_bar_is_recorded_as_unfilled() -> None:
    p = panel({"AAA": [(100, 100)] * 4}, untradable={("AAA", 1)})
    result = run_backtest(p, targets((0, "AAA", 1.0)), model(), initial_capital=10_000)
    assert result.trades.is_empty()
    assert [(u.symbol, u.side, u.reason) for u in result.unfilled] == [
        ("AAA", "BUY", "not tradable")
    ]
    assert result.final_equity == 10_000


def test_rotation_sells_first_so_proceeds_fund_the_purchase() -> None:
    flat = [(100, 100)] * 6
    p = panel({"AAA": flat, "BBB": flat})
    t = targets((0, "AAA", 1.0), (2, "BBB", 1.0))  # day 2: sell all AAA, buy BBB
    result = run_backtest(p, t, model(), initial_capital=100_000)
    rotation_day = result.trades.filter(pl.col("date") == DAYS[3])
    assert rotation_day["side"].to_list() == ["SELL", "BUY"]
    assert min(result.equity["cash"].to_list()) >= 0
    held = result.trades.filter((pl.col("symbol") == "BBB") & (pl.col("side") == "BUY"))[
        "qty"
    ].sum()
    assert held > 900  # nearly all capital moved across


def test_cash_never_goes_negative_when_all_in() -> None:
    p = panel({"AAA": [(37.7, 37.7)] * 4, "BBB": [(53.3, 53.3)] * 4})
    result = run_backtest(
        p, targets((0, "AAA", 0.5), (0, "BBB", 0.5)), model(), initial_capital=100_000
    )
    assert min(result.equity["cash"].to_list()) >= 0


@pytest.mark.parametrize(
    "bad",
    [
        targets((0, "AAA", 1.2)),  # over 100%
        targets((0, "AAA", -0.1)),  # long-only
        targets((0, "ZZZ", 0.5)),  # unknown symbol
        targets((0, "AAA", 0.3), (0, "AAA", 0.3)),  # duplicate row
    ],
)
def test_invalid_targets_are_rejected(bad: pl.DataFrame) -> None:
    p = panel({"AAA": [(100, 100)] * 4})
    with pytest.raises(ValueError):
        run_backtest(p, bad, model(), initial_capital=10_000)


def test_decision_on_a_non_trading_day_is_rejected() -> None:
    p = panel({"AAA": [(100, 100)] * 4})
    bad = pl.DataFrame({"date": [date(2030, 1, 1)], "symbol": ["AAA"], "weight": [1.0]})
    with pytest.raises(ValueError, match="not a trading day"):
        run_backtest(p, bad, model(), initial_capital=10_000)


# ---- metrics ----
def test_metrics_on_a_known_equity_curve() -> None:
    values = [110_000.0, 121_000.0, 60_500.0, 66_550.0]
    eq = pl.DataFrame({"date": DAYS[: len(values)], "equity": values})
    m = compute_metrics(eq, initial_capital=100_000)
    assert m.total_return == pytest.approx(-0.3345)
    assert m.max_drawdown == pytest.approx(-0.5)  # 121,000 -> 60,500
    assert m.max_drawdown_days == 2  # below the 121,000 peak on days 3 and 4
    years = (DAYS[3] - DAYS[0]).days / 365.25
    assert m.cagr == pytest.approx((66_550 / 100_000) ** (1 / years) - 1)
    assert m.calmar == pytest.approx(m.cagr / 0.5)


def test_metrics_on_a_flat_curve_have_zero_volatility_and_undefined_sharpe() -> None:
    eq = pl.DataFrame({"date": DAYS[:5], "equity": [100.0] * 5})
    m = compute_metrics(eq, initial_capital=100.0)
    assert m.total_return == 0.0
    assert m.annual_volatility == 0.0
    assert math.isnan(m.sharpe)
    assert m.max_drawdown == 0.0


def test_sharpe_uses_excess_return_over_the_risk_free_rate() -> None:
    values = [100.0 * 1.001**i for i in range(1, 60)] + [
        100.0 * 1.001**59 * 1.0005**i for i in range(1, 60)
    ]
    eq = pl.DataFrame(
        {"date": [DAYS[0] + timedelta(days=i) for i in range(len(values))], "equity": values}
    )
    plain = compute_metrics(eq, 100.0, risk_free_annual=0.0)
    with_rf = compute_metrics(eq, 100.0, risk_free_annual=0.07)
    assert with_rf.sharpe < plain.sharpe


def test_round_trip_stats_with_a_winner_and_a_loser() -> None:
    cols = ["date", "symbol", "side", "qty", "value", "costs"]
    rows = [
        (DAYS[0], "A", "BUY", 10, 1000.0, 10.0),
        (DAYS[2], "A", "SELL", 10, 1200.0, 10.0),  # pnl = 1200-10 - 1010 = +180
        (DAYS[3], "B", "BUY", 10, 1000.0, 10.0),
        (DAYS[7], "B", "SELL", 10, 900.0, 10.0),  # pnl = 900-10 - 1010 = -120
    ]
    s = round_trip_stats(pl.DataFrame(rows, schema=cols, orient="row"))
    assert s.round_trips == 2
    assert s.win_rate == 0.5
    assert s.avg_win == pytest.approx(180.0)
    assert s.avg_loss == pytest.approx(-120.0)
    assert s.expectancy == pytest.approx(30.0)
    assert s.profit_factor == pytest.approx(1.5)
    assert s.avg_holding_days == pytest.approx(3.0)


def test_partial_sale_uses_average_cost() -> None:
    cols = ["date", "symbol", "side", "qty", "value", "costs"]
    rows = [
        (DAYS[0], "A", "BUY", 10, 1000.0, 0.0),
        (DAYS[1], "A", "BUY", 10, 1400.0, 0.0),  # average cost 120/share
        (DAYS[2], "A", "SELL", 5, 700.0, 0.0),  # sells at 140: pnl = 5*(140-120) = +100
    ]
    s = round_trip_stats(pl.DataFrame(rows, schema=cols, orient="row"))
    assert s.expectancy == pytest.approx(100.0)


# ---- benchmark ----
def test_buy_and_hold_benchmark_without_and_with_costs() -> None:
    bars = pl.DataFrame(
        {
            "date": DAYS[:4],
            "open": [100.0, 100.0, 100.0, 100.0],
            "close": [100.0, 110.0, 120.0, 150.0],
        }
    )
    free = buy_and_hold_equity(bars, 100_000, DAYS[1])
    assert free["date"].to_list() == DAYS[1:4]
    assert free["equity"].to_list() == pytest.approx([110_000, 120_000, 150_000])

    costly = buy_and_hold_equity(bars, 100_000, DAYS[1], model(slippage=0.001))
    expected_units = (100_000 - hand_buy_cost(100_000)) / 100.1
    assert costly["equity"][-1] == pytest.approx(expected_units * 150.0)
    assert costly["equity"][-1] < free["equity"][-1]

    with pytest.raises(ValueError):
        buy_and_hold_equity(bars, 100_000, date(2030, 1, 1))


def test_buy_and_hold_targets_are_equal_weight() -> None:
    t = buy_and_hold_targets(["A", "B", "C", "D"], DAYS[0])
    assert t["weight"].to_list() == [0.25] * 4
    assert t["weight"].sum() == pytest.approx(1.0)
