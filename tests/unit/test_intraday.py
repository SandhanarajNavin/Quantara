from __future__ import annotations

from datetime import datetime, timedelta

import polars as pl
import pytest

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.core.paths import CONFIG_DIR
from quantara.intraday.bars import filter_session, resample, validate_intraday
from quantara.intraday.kite import parse_candles
from quantara.intraday.store import IntradayStore


def minute_bars(day=datetime(2025, 3, 3), start=(9, 15), n=375, symbol="AAA") -> pl.DataFrame:
    t0 = day.replace(hour=start[0], minute=start[1])
    rows = []
    for i in range(n):
        p = 100.0 + i * 0.01
        rows.append((symbol, t0 + timedelta(minutes=i), p, p + 0.05, p - 0.05, p + 0.02, 100))
    return pl.DataFrame(
        rows,
        schema=["symbol", "ts", "open", "high", "low", "close", "volume"],
        orient="row",
    ).cast({"ts": pl.Datetime("us"), "volume": pl.Int64})


def test_session_filter_drops_preopen_and_after_close():
    df = minute_bars(start=(9, 0), n=400)  # 09:00..15:39
    out = filter_session(df)
    assert min(out["ts"].to_list()).time().isoformat() == "09:15:00"
    assert max(out["ts"].to_list()).time().isoformat() == "15:29:00"
    assert out.height == 375


def test_resample_10m_ohlcv_is_exact():
    out = resample(minute_bars(), 10)
    first = out.sort("ts").row(0, named=True)
    src = minute_bars().head(10)
    assert first["ts"] == datetime(2025, 3, 3, 9, 15)
    assert first["open"] == src["open"][0]
    assert first["close"] == src["close"][-1]
    assert first["high"] == src["high"].max()
    assert first["low"] == src["low"].min()
    assert first["volume"] == 1000
    assert out.height == 38  # 375 minutes -> 37 full buckets + one 5-minute bucket


def test_resample_hourly_is_anchored_at_open_with_short_last_bar():
    out = resample(minute_bars(), 60).sort("ts")
    stamps = [t.strftime("%H:%M") for t in out["ts"]]
    assert stamps == ["09:15", "10:15", "11:15", "12:15", "13:15", "14:15", "15:15"]
    assert out["volume"][-1] == 1500  # the 15:15 bar holds only 15 minutes
    assert out["volume"].sum() == 37500


def test_resample_is_per_symbol_and_per_day():
    a = minute_bars(symbol="AAA")
    b = minute_bars(symbol="BBB", day=datetime(2025, 3, 4))
    out = resample(pl.concat([a, b]), 60)
    assert out.group_by("symbol").len().sort("symbol")["len"].to_list() == [7, 7]
    assert (
        min(out.filter(pl.col("symbol") == "BBB")["ts"].to_list()).date().isoformat()
        == "2025-03-04"
    )


def test_validate_catches_bad_bars():
    good = minute_bars(n=10)
    assert validate_intraday(good) == []
    bad = good.with_columns(
        pl.when(pl.col("ts") == good["ts"][3]).then(1.0).otherwise(pl.col("high")).alias("high")
    )
    assert any("inconsistent" in p for p in validate_intraday(bad))
    assert any("duplicate" in p for p in validate_intraday(pl.concat([good, good.head(1)])))
    assert any("outside" in p for p in validate_intraday(minute_bars(start=(8, 0), n=5)))


def test_parse_kite_candles_keeps_ist_wall_clock():
    rows = [
        ["2025-03-03T09:15:00+0530", 100, 101, 99.5, 100.5, 1234],
        ["2025-03-03T09:16:00+0530", 100.5, 101.5, 100, 101, 800],
        ["2025-03-03T15:30:00+0530", 101, 101, 101, 101, 5],  # starts at close: dropped
    ]
    df = parse_candles(rows, "XYZ")
    assert df["ts"].to_list() == [datetime(2025, 3, 3, 9, 15), datetime(2025, 3, 3, 9, 16)]
    assert df["volume"].to_list() == [1234, 800]
    assert parse_candles([], "XYZ").is_empty()


def test_store_merges_and_rejects_invalid(tmp_path):
    store = IntradayStore(tmp_path)
    store.write("1m", "AAA", minute_bars(n=10))
    store.write("1m", "AAA", minute_bars(n=20))  # overlaps: no duplicates afterwards
    assert store.read("1m", ["AAA"]).height == 20
    with pytest.raises(ValueError):
        store.write("1m", "AAA", minute_bars(start=(8, 0), n=5))


def test_mis_round_trip_cost_hand_check():
    model = CncCostModel(load_cost_schedule(CONFIG_DIR / "costs" / "mis_charges.yaml"))
    value = 100_000.0
    fees = model.buy_cost(value).total + model.sell_cost(value).total
    # brokerage min(30, 20) = 20 per order x2, STT 0.025% on sell = 25, exchange 2 x 2.97,
    # SEBI 2 x 0.1, stamp 0.003% on buy = 3, GST 18% on (40 + 5.94 + 0.2)
    expected = 40 + 25 + 5.94 + 0.2 + 3 + 0.18 * (40 + 5.94 + 0.2)
    assert fees == pytest.approx(expected, abs=0.01)
    assert model.sell_cost(value).dp == 0
    assert model.buy_cost(value).stt == 0
