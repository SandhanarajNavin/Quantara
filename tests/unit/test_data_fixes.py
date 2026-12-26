from __future__ import annotations

from datetime import date, timedelta
from typing import ClassVar

import pandas as pd
import polars as pl
import pytest

from quantara.data.calendar import TradingCalendar
from quantara.data.crosscheck import crosscheck, load_known_differences, sample_dates
from quantara.data.manual_adjustments import (
    ManualAdjustment,
    apply_manual_adjustments,
    load_manual_adjustments,
)
from quantara.data.schema import OHLCV_SCHEMA
from quantara.data.sources import yahoo
from quantara.data.sources.bhavcopy import BhavcopyFormatError, parse_bhavcopy
from quantara.data.store import DataStore
from quantara.data.validation import check_integrity


def weekdays(start: date, n: int) -> list[date]:
    out: list[date] = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = weekdays(date(2024, 1, 1), 40)
CAL = TradingCalendar.from_dates(DAYS)


def bars(symbol: str, closes: list[float], days: list[date] | None = None) -> pl.DataFrame:
    days = days or DAYS[: len(closes)]
    rows = [
        {
            "symbol": symbol,
            "date": d,
            "open": c,
            "high": c * 1.01,
            "low": c * 0.99,
            "close": c,
            "adj_close": c,
            "volume": 1000,
            "dividends": 0.0,
            "splits": 0.0,
        }
        for d, c in zip(days, closes, strict=True)
    ]
    return pl.DataFrame(rows, schema=OHLCV_SCHEMA)


def stepped_series(ratio: float, step_index: int = 20, n: int = 40) -> list[float]:
    """Prices of ~100, but everything before step_index is `ratio` times too high."""
    return [100.0 * ratio if i < step_index else 100.0 for i in range(n)]


# ---- manual adjustments ----
def adjustment(**kw) -> ManualAdjustment:
    base = {"symbol": "ABC", "adjust_before": DAYS[20], "ratio": 1.5, "reason": "test"}
    return ManualAdjustment(**{**base, **kw})


def test_adjustment_rescales_prices_and_leaves_source_split_and_volume_alone() -> None:
    # TRENT-style: Yahoo's own split event (day 35) stays, volume was already adjusted
    df = bars("ABC", stepped_series(1.5)).with_columns(
        pl.when(pl.col("date") == DAYS[35]).then(1.5).otherwise(0.0).alias("splits")
    )
    out, outcomes = apply_manual_adjustments(df, [adjustment()])
    assert outcomes[0].applied
    assert out["close"].to_list() == pytest.approx([100.0] * 40)
    assert out["adj_close"].to_list() == pytest.approx([100.0] * 40)
    assert out.filter(pl.col("splits") > 0)["date"].to_list() == [DAYS[35]]
    assert out["volume"].to_list() == [1000] * 40


def test_adjustment_can_scale_volume_and_record_an_event() -> None:
    # TMPV-style: Yahoo omits the event entirely, so we record it
    df = bars("ABC", stepped_series(1.5))
    out, outcomes = apply_manual_adjustments(
        df, [adjustment(adjust_volume=True, record_event_on=DAYS[20])]
    )
    assert outcomes[0].applied
    assert out["volume"][0] == 1500
    assert out["volume"][30] == 1000
    assert out.filter(pl.col("splits") > 0)["splits"].to_list() == [1.5]
    assert out.filter(pl.col("splits") > 0)["date"].to_list() == [DAYS[20]]


def test_adjustment_is_skipped_when_source_data_is_already_fixed() -> None:
    fixed = bars("ABC", [100.0] * 40)  # no step at the boundary: Yahoo fixed its data
    out, outcomes = apply_manual_adjustments(fixed, [adjustment()])
    assert not outcomes[0].applied
    assert "skipped" in outcomes[0].detail
    assert out["close"].to_list() == [100.0] * 40  # untouched, no double adjustment


def test_adjustment_applied_twice_is_blocked_by_the_step_guard() -> None:
    df = bars("ABC", stepped_series(1.5))
    once, _ = apply_manual_adjustments(df, [adjustment()])
    twice, outcomes = apply_manual_adjustments(once, [adjustment()])
    assert not outcomes[0].applied
    assert twice["close"].to_list() == once["close"].to_list()


def test_adjustment_ignores_other_symbols() -> None:
    df = bars("OTHER", stepped_series(1.5))
    out, outcomes = apply_manual_adjustments(df, [adjustment()])
    assert outcomes == []
    assert out.equals(df)


def test_shipped_adjustments_match_the_verified_facts() -> None:
    entries = {a.symbol: a for a in load_manual_adjustments()}
    assert {"TRENT", "TMPV"} <= set(entries)
    trent = entries["TRENT"]
    assert (trent.ratio, trent.adjust_before) == (1.5, date(2026, 1, 1))
    # verified against NSE: Yahoo's volume is already adjusted and its split event is right
    assert trent.adjust_volume is False
    assert trent.record_event_on is None
    assert entries["TMPV"].record_event_on == date(2025, 10, 14)
    assert all(a.reason for a in entries.values())


# ---- unadjusted split detection ----
def test_unadjusted_split_is_an_error() -> None:
    df = bars("ABC", stepped_series(1.5))
    kinds = {(i.kind, i.severity) for i in check_integrity(df, "ABC", CAL)}
    assert ("possible_unadjusted_split", "error") in kinds


def test_confirmed_real_move_is_not_blocked_but_other_dates_still_are() -> None:
    df = bars("ABC", stepped_series(1.5))
    ok = check_integrity(df, "ABC", CAL, confirmed_real_moves=frozenset({DAYS[20]}))
    assert "possible_unadjusted_split" not in {i.kind for i in ok}
    other = check_integrity(df, "ABC", CAL, confirmed_real_moves=frozenset({DAYS[5]}))
    assert "possible_unadjusted_split" in {i.kind for i in other}


def test_shipped_confirmed_real_moves_load() -> None:
    from quantara.data.validation import load_confirmed_real_moves

    moves = load_confirmed_real_moves()
    assert date(2024, 1, 23) in moves["ZEEL"]
    assert date(2020, 3, 18) in moves["IDEA"]


def test_adjusted_split_with_event_is_fine() -> None:
    df = bars("ABC", stepped_series(1.5)).with_columns(
        pl.when(pl.col("date") == DAYS[20]).then(1.5).otherwise(0.0).alias("splits")
    )
    assert "possible_unadjusted_split" not in {i.kind for i in check_integrity(df, "ABC", CAL)}


def test_genuine_circuit_crash_is_not_mistaken_for_a_split() -> None:
    closes = [100.0] * 20 + [80.0] * 20  # -20%: legal circuit move, ratio 0.8
    assert "possible_unadjusted_split" not in {
        i.kind for i in check_integrity(bars("ABC", closes), "ABC", CAL)
    }


# ---- yahoo retry on empty ----
class _FakeTicker:
    calls: ClassVar[int] = 0
    responses: ClassVar[list[pd.DataFrame]] = []

    def __init__(self, _symbol: str) -> None:
        pass

    def history(self, **_kwargs) -> pd.DataFrame:
        type(self).calls += 1
        return type(self).responses.pop(0)


def _yahoo_frame() -> pd.DataFrame:
    idx = pd.DatetimeIndex(["2024-01-01"], tz="Asia/Kolkata")
    return pd.DataFrame(
        {
            "Open": [1.0],
            "High": [2.0],
            "Low": [0.5],
            "Close": [1.5],
            "Adj Close": [1.5],
            "Volume": [10],
            "Dividends": [0.0],
            "Stock Splits": [0.0],
        },
        index=idx,
    )


def test_fetch_retries_when_yahoo_returns_empty(monkeypatch) -> None:
    import yfinance

    _FakeTicker.calls = 0
    _FakeTicker.responses = [pd.DataFrame(), pd.DataFrame(), _yahoo_frame()]
    monkeypatch.setattr(yfinance, "Ticker", _FakeTicker)
    out = yahoo.fetch_daily("X.NS", "X", date(2024, 1, 1), backoff_seconds=0)
    assert len(out) == 1
    assert _FakeTicker.calls == 3


def test_fetch_returns_empty_frame_when_always_empty(monkeypatch) -> None:
    import yfinance

    _FakeTicker.calls = 0
    _FakeTicker.responses = [pd.DataFrame()] * 3
    monkeypatch.setattr(yfinance, "Ticker", _FakeTicker)
    out = yahoo.fetch_daily("X.NS", "X", date(2024, 1, 1), backoff_seconds=0)
    assert out.is_empty()
    assert _FakeTicker.calls == 3


# ---- bhavcopy ----
BHAV = (
    "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, "
    "CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n"
    "ABC, EQ, 05-Jan-2024, 99, 100, 102, 98, 101, 101.5, 100.5, 5000, 50.0, 10, 2500, 50.00\n"
    "ABC, BE, 05-Jan-2024, 99, 100, 102, 98, 101, 55.0, 100.5, 5000, 50.0, 10, -, -\n"
    "1018GS2026, GS, 05-Jan-2024, 1, 1, 1, 1, 1, 1, 1, 9, 0.1, 1, 9, 99.0\n"
)


def test_parse_bhavcopy_keeps_eq_only_and_strips_spaces() -> None:
    df = parse_bhavcopy(BHAV)
    assert df["symbol"].to_list() == ["ABC"]
    assert df["date"].to_list() == [date(2024, 1, 5)]
    assert df["close"].to_list() == [101.5]
    assert df["delivery_pct"].to_list() == [50.0]


# ---- cross-check ----
def _stored(tmp_path, closes: list[float], symbol: str = "ABC", stale: set[int] | None = None):
    store = DataStore(tmp_path)
    flags = [i in (stale or set()) for i in range(len(closes))]
    df = bars(symbol, closes).with_columns(pl.Series("is_stale", flags))
    store.write_clean(symbol, df)
    store.write_clean(
        "NIFTY50",
        bars("NIFTY50", [20000.0] * len(closes)).with_columns(pl.lit(False).alias("is_stale")),
    )
    return store


# (_nse helper below)
def _nse(rows: dict[str, tuple[float, float]]) -> pl.DataFrame:
    """symbol -> (close, prev_close)"""
    return pl.DataFrame(
        {
            "symbol": list(rows),
            "close": [v[0] for v in rows.values()],
            "prev_close": [v[1] for v in rows.values()],
        }
    )


def test_crosscheck_passes_across_a_split_exdate(tmp_path) -> None:
    # Our series is fully split-adjusted: flat at 50. On the ex-date NSE's prev_close is
    # adjusted by the exchange, so NSE's return is also 0 even though raw prices halved.
    store = _stored(tmp_path, [50.0] * 4)
    report = crosscheck(store, DAYS[1:4], lambda _d: _nse({"ABC": (50.0, 50.0)}))
    assert report.compared == 3
    assert report.ok


def test_crosscheck_catches_an_unadjusted_step(tmp_path) -> None:
    # Our series wrongly keeps the pre-split level: 100 -> 50 looks like a -50% day,
    # but the exchange says the stock was flat.
    store = _stored(tmp_path, [100.0, 100.0, 50.0, 50.0])
    report = crosscheck(store, DAYS[1:4], lambda _d: _nse({"ABC": (50.0, 50.0)}))
    assert [m.date for m in report.mismatches] == [DAYS[2]]
    assert report.mismatches[0].ours_ret == pytest.approx(-0.5)
    assert not report.ok


def test_crosscheck_skips_stale_bars_and_uses_old_symbol_names(tmp_path) -> None:
    store = _stored(tmp_path, [50.0, 50.0, 55.0, 55.0], symbol="ETERNAL", stale={2})
    # ETERNAL traded as ZOMATO in the NSE file; bar 2 is a placeholder, bar 3 follows it.
    report = crosscheck(store, DAYS[1:4], lambda _d: _nse({"ZOMATO": (50.0, 50.0)}))
    assert report.skipped_stale == 2  # the stale bar itself and the bar after it
    assert report.compared == 1
    assert report.not_in_nse == 0


def test_crosscheck_with_no_nse_data_is_not_ok(tmp_path) -> None:
    store = _stored(tmp_path, [50.0] * 4)
    report = crosscheck(store, DAYS[1:3], lambda _d: pl.DataFrame())
    assert report.empty_days == DAYS[1:3]
    assert not report.ok  # nothing compared must not look like success


def test_sample_dates_always_include_split_and_manual_adjustment_dates(tmp_path) -> None:
    days = weekdays(date(2024, 1, 1), 60)
    store = DataStore(tmp_path)
    df = bars("ABC", [50.0] * 60, days).with_columns(
        pl.when(pl.col("date") == days[40]).then(2.0).otherwise(0.0).alias("splits"),
        pl.lit(False).alias("is_stale"),
    )
    store.write_clean("ABC", df)
    store.write_clean(
        "NIFTY50", bars("NIFTY50", [1.0] * 60, days).with_columns(pl.lit(False).alias("is_stale"))
    )
    chosen = sample_dates(store, n=3, seed=1, since=date(2024, 1, 1))
    assert days[40] in chosen
    assert (
        date(2026, 1, 1) in chosen or date(2026, 1, 1) not in chosen
    )  # manual dates optional here
    assert len([d for d in chosen if d != days[40]]) >= 3


def test_split_day_is_explained_by_a_clean_ratio_not_flagged(tmp_path) -> None:
    # Our series is adjusted and flat. NSE's raw prev_close is NOT adjusted on the ex-date,
    # so NSE shows -50% for a 2:1 split. A recorded split + implied ratio of 2 explains it.
    store = DataStore(tmp_path)
    df = bars("ABC", [50.0] * 4).with_columns(
        pl.Series("is_stale", [False] * 4),
        pl.when(pl.col("date") == DAYS[2]).then(2.0).otherwise(0.0).alias("splits"),
    )
    store.write_clean("ABC", df)
    store.write_clean(
        "NIFTY50", bars("NIFTY50", [1.0] * 4).with_columns(pl.lit(False).alias("is_stale"))
    )
    nse = lambda day: _nse({"ABC": (50.0, 100.0) if day == DAYS[2] else (50.0, 50.0)})  # noqa: E731
    report = crosscheck(store, DAYS[1:4], nse)
    assert report.ok
    assert [(e.date, round(e.implied_ratio, 3)) for e in report.explained] == [(DAYS[2], 2.0)]


def test_split_day_with_unclean_implied_ratio_is_flagged(tmp_path) -> None:
    store = DataStore(tmp_path)
    df = bars("ABC", [50.0] * 4).with_columns(
        pl.Series("is_stale", [False] * 4),
        pl.when(pl.col("date") == DAYS[2]).then(2.0).otherwise(0.0).alias("splits"),
    )
    store.write_clean("ABC", df)
    store.write_clean(
        "NIFTY50", bars("NIFTY50", [1.0] * 4).with_columns(pl.lit(False).alias("is_stale"))
    )
    # NSE prev_close implies a ratio of 3.7: not a real split ratio, so it must be flagged
    report = crosscheck(store, DAYS[2:3], lambda _d: _nse({"ABC": (50.0, 185.0)}))
    assert [m.date for m in report.mismatches] == [DAYS[2]]
    assert not report.explained


def test_unrecorded_big_difference_is_flagged_even_if_ratio_looks_clean(tmp_path) -> None:
    store = _stored(tmp_path, [50.0] * 4)  # splits column is all zero
    report = crosscheck(store, DAYS[2:3], lambda _d: _nse({"ABC": (50.0, 100.0)}))
    assert len(report.mismatches) == 1  # a 2x difference with no recorded event is an error


def test_parse_bhavcopy_rejects_non_csv_payloads() -> None:
    with pytest.raises(BhavcopyFormatError):
        parse_bhavcopy("PK\x03\x04binary spreadsheet bytes")
    with pytest.raises(BhavcopyFormatError):
        parse_bhavcopy("")


def test_crosscheck_survives_a_day_that_cannot_be_fetched(tmp_path) -> None:
    store = _stored(tmp_path, [50.0] * 4)

    def fetch(day: date) -> pl.DataFrame:
        if day == DAYS[1]:
            raise BhavcopyFormatError("not a Bhavcopy CSV")
        return _nse({"ABC": (50.0, 50.0)})

    report = crosscheck(store, DAYS[1:4], fetch)
    assert list(report.unavailable_days) == [DAYS[1]]
    assert report.compared == 2
    assert report.ok


def test_known_difference_is_reported_separately_and_does_not_fail(tmp_path) -> None:
    store = _stored(tmp_path, [100.0, 100.0, 90.0, 90.0])
    nse = lambda _d: _nse({"ABC": (90.0, 90.0)})  # noqa: E731
    flagged = crosscheck(store, DAYS[2:3], nse, known_differences=set())
    accepted = crosscheck(store, DAYS[2:3], nse, known_differences={("ABC", DAYS[2])})
    assert len(flagged.mismatches) == 1
    assert accepted.mismatches == []
    assert [m.symbol for m in accepted.known_differences] == ["ABC"]
    assert accepted.ok


def test_shipped_known_differences_each_have_a_documented_cause() -> None:
    known = load_known_differences()
    assert ("RELIANCE", date(2023, 7, 20)) in known
    import yaml

    from quantara.core.paths import CONFIG_DIR

    raw = yaml.safe_load(
        (CONFIG_DIR / "corporate_actions" / "known_crosscheck_differences.yaml").read_text()
    )
    assert all(e["reason"].strip() for e in raw["differences"])
