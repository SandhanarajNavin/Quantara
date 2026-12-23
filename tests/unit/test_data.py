from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import polars as pl
import pytest

from quantara.core.clock import IST
from quantara.data.calendar import TradingCalendar
from quantara.data.cleaning import drop_stale_non_trading_bars, flag_stale_bars
from quantara.data.corporate_actions import add_adj_factor, split_events
from quantara.data.ingest import backfill, drop_unfinalized_bar
from quantara.data.schema import OHLCV_SCHEMA
from quantara.data.sources.yahoo import normalize_yahoo_frame
from quantara.data.store import DataStore
from quantara.data.universe import Instrument, load_universe
from quantara.data.validation import check_integrity, validate_symbol


def weekdays(start: date, n: int) -> list[date]:
    out: list[date] = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def make_bars(symbol: str, days: list[date], base: float = 100.0) -> pl.DataFrame:
    rows = []
    for i, d in enumerate(days):
        c = base + i * 0.5
        rows.append(
            {
                "symbol": symbol,
                "date": d,
                "open": c - 0.2,
                "high": c + 1.0,
                "low": c - 1.0,
                "close": c,
                "adj_close": c,
                "volume": 1000 + i,
                "dividends": 0.0,
                "splits": 0.0,
            }
        )
    return pl.DataFrame(rows, schema=OHLCV_SCHEMA)


DAYS = weekdays(date(2024, 1, 1), 30)
CAL = TradingCalendar.from_dates(DAYS)


def kinds(issues) -> set[str]:
    return {i.kind for i in issues}


# ---- universe & calendar ----
def test_real_universe_loads_and_is_unique() -> None:
    universe = load_universe("nifty50")
    assert len(universe) == 49  # TMPV excluded until its demerger adjustment exists
    assert all(i.yahoo_symbol.endswith(".NS") for i in universe)


def test_calendar_between_and_membership() -> None:
    assert CAL.is_trading_day(DAYS[0])
    assert not CAL.is_trading_day(date(2024, 1, 6))  # Saturday
    assert CAL.between(DAYS[2], DAYS[4]) == DAYS[2:5]
    with pytest.raises(ValueError):
        TradingCalendar.from_dates([])


# ---- normalization ----
def test_normalize_yahoo_frame_converts_tz_and_types() -> None:
    idx = pd.DatetimeIndex(["2024-01-01", "2024-01-02"], tz="Asia/Kolkata", name="Date")
    raw = pd.DataFrame(
        {
            "Open": [10.0, 11.0],
            "High": [12.0, 12.0],
            "Low": [9.0, 10.0],
            "Close": [11.0, 11.5],
            "Adj Close": [10.9, 11.4],
            "Volume": [100, 200],
            "Dividends": [0.0, 0.5],
            "Stock Splits": [0.0, 0.0],
        },
        index=idx,
    )
    df = normalize_yahoo_frame(raw, "ABC")
    assert df.schema == OHLCV_SCHEMA
    assert df["date"].to_list() == [date(2024, 1, 1), date(2024, 1, 2)]
    assert df["symbol"].unique().to_list() == ["ABC"]


def test_normalize_empty_frame_returns_empty_schema() -> None:
    assert normalize_yahoo_frame(pd.DataFrame(), "ABC").schema == OHLCV_SCHEMA


def test_normalize_drops_rows_without_close() -> None:
    idx = pd.DatetimeIndex(["2024-01-01", "2024-01-02"], tz="Asia/Kolkata")
    raw = pd.DataFrame(
        {
            "Open": [10.0, None],
            "High": [12.0, None],
            "Low": [9.0, None],
            "Close": [11.0, None],
            "Adj Close": [11.0, None],
            "Volume": [100, None],
        },
        index=idx,
    )
    df = normalize_yahoo_frame(raw, "ABC")
    assert len(df) == 1


# ---- corporate actions ----
def test_adj_factor_and_split_events() -> None:
    df = make_bars("ABC", DAYS[:3]).with_columns(
        pl.when(pl.col("date") == DAYS[1]).then(2.0).otherwise(0.0).alias("splits"),
        (pl.col("close") * 0.98).alias("adj_close"),
    )
    out = add_adj_factor(df)
    assert out["adj_factor"].to_list() == pytest.approx([0.98] * 3)
    events = split_events(df)
    assert events["date"].to_list() == [DAYS[1]]


# ---- validation ----
def test_clean_data_has_no_issues() -> None:
    assert validate_symbol(make_bars("ABC", DAYS), "ABC", CAL, expected_last=DAYS[-1]) == []


def test_detects_inconsistent_ohlc() -> None:
    df = make_bars("ABC", DAYS).with_columns(
        pl.when(pl.col("date") == DAYS[5]).then(50.0).otherwise(pl.col("high")).alias("high")
    )
    assert "ohlc_inconsistent" in kinds(check_integrity(df, "ABC", CAL))


def test_detects_missing_trading_day() -> None:
    df = make_bars("ABC", DAYS).filter(pl.col("date") != DAYS[10])
    issues = check_integrity(df, "ABC", CAL)
    missing = [i for i in issues if i.kind == "missing_trading_day"]
    assert missing
    assert missing[0].count == 1
    assert missing[0].severity == "error"
    assert missing[0].sample == (DAYS[10].isoformat(),)


def test_late_listing_is_not_flagged_as_missing() -> None:
    df = make_bars("ABC", DAYS[10:])
    assert "missing_trading_day" not in kinds(check_integrity(df, "ABC", CAL))


def test_detects_bar_on_non_trading_day() -> None:
    extra = pl.DataFrame(make_bars("ABC", [date(2024, 1, 6)]), schema=OHLCV_SCHEMA)  # Saturday
    df = pl.concat([make_bars("ABC", DAYS[:8]), extra]).sort("date")
    assert "non_trading_day_bar" in kinds(check_integrity(df, "ABC", CAL))


def test_detects_stale_data() -> None:
    df = make_bars("ABC", DAYS[:-3])
    assert "stale" in kinds(check_integrity(df, "ABC", CAL, expected_last=DAYS[-1]))


def test_extreme_return_flagged_unless_split() -> None:
    spike = make_bars("ABC", DAYS).with_columns(
        pl.when(pl.col("date") >= DAYS[7])
        .then(pl.col("close") * 1.6)
        .otherwise(pl.col("close"))
        .alias("close"),
    )
    # keep OHLC consistent with the shifted close
    spike = spike.with_columns(pl.max_horizontal("high", "close").alias("high"))
    assert "extreme_return" in kinds(check_integrity(spike, "ABC", CAL))

    with_split = spike.with_columns(
        pl.when(pl.col("date") == DAYS[7]).then(2.0).otherwise(0.0).alias("splits")
    )
    assert "extreme_return" not in kinds(check_integrity(with_split, "ABC", CAL))


def test_schema_rejects_non_positive_price_and_duplicates() -> None:
    bad = make_bars("ABC", DAYS).with_columns(
        pl.when(pl.col("date") == DAYS[3]).then(-1.0).otherwise(pl.col("open")).alias("open")
    )
    assert "schema" in kinds(validate_symbol(bad, "ABC", CAL))

    dup = pl.concat([make_bars("ABC", DAYS), make_bars("ABC", DAYS[:1])])
    assert "schema" in kinds(validate_symbol(dup, "ABC", CAL))


def test_empty_frame_reports_no_data() -> None:
    assert kinds(validate_symbol(pl.DataFrame(schema=OHLCV_SCHEMA), "ABC", CAL)) == {"no_data"}


# ---- unfinalized bar ----
def test_drop_unfinalized_bar_before_and_after_cutoff() -> None:
    df = make_bars("ABC", [date(2024, 1, 2), date(2024, 1, 3)])
    midday = datetime(2024, 1, 3, 12, 0, tzinfo=IST)
    evening = datetime(2024, 1, 3, 19, 0, tzinfo=IST)
    assert drop_unfinalized_bar(df, midday)["date"].to_list() == [date(2024, 1, 2)]
    assert len(drop_unfinalized_bar(df, evening)) == 2


# ---- store ----
def test_store_roundtrip_and_duckdb_query(tmp_path) -> None:
    store = DataStore(tmp_path)
    store.write_clean("AAA", make_bars("AAA", DAYS))
    store.write_clean("BBB", make_bars("BBB", DAYS, base=200.0))
    assert store.symbols() == ["AAA", "BBB"]
    assert len(store.read_clean("AAA")) == len(DAYS)

    both = store.read_ohlcv()
    assert len(both) == 2 * len(DAYS)
    one = store.read_ohlcv(["BBB"], start=DAYS[5], end=DAYS[9])
    assert one["symbol"].unique().to_list() == ["BBB"]
    assert len(one) == 5

    with pytest.raises(FileNotFoundError):
        store.read_clean("ZZZ")


def test_empty_store_reads_nothing(tmp_path) -> None:
    store = DataStore(tmp_path)
    assert store.symbols() == []
    store_con = store.connect()
    store_con.close()


# ---- end-to-end backfill with a fake fetcher ----
def test_backfill_writes_clean_and_quarantines_bad_symbols(tmp_path) -> None:
    good = make_bars("GOOD", DAYS)
    gappy = make_bars("GAPPY", DAYS).filter(pl.col("date") != DAYS[12])

    def fetcher(yahoo_symbol: str, symbol: str, start: date, end: date | None) -> pl.DataFrame:
        if symbol == "NIFTY50":
            return make_bars("NIFTY50", DAYS, base=20000.0)
        if symbol == "FAIL":
            raise RuntimeError("network down")
        return {"GOOD": good, "GAPPY": gappy}[symbol]

    store = DataStore(tmp_path)
    instruments = [
        Instrument("GOOD", "GOOD.NS", "Good"),
        Instrument("GAPPY", "GAPPY.NS", "Gappy"),
        Instrument("FAIL", "FAIL.NS", "Fail"),
    ]
    now = datetime(2024, 3, 1, 20, 0, tzinfo=IST)
    report = backfill(instruments, DAYS[0], store, fetcher, now)

    assert report.clean_symbols == ["NIFTY50", "GOOD"]
    assert store.has_clean("GOOD")
    assert store.has_clean("NIFTY50")
    assert not store.has_clean("GAPPY")  # errors keep data out of the clean zone
    assert not store.has_clean("FAIL")
    by_symbol = {r.symbol: r for r in report.results}
    assert by_symbol["FAIL"].fetch_error == "network down"
    assert any(i.kind == "missing_trading_day" for i in by_symbol["GAPPY"].issues)

    path = report.write(tmp_path / "report.json")
    assert path.exists()


# ---- consensus calendar ----
def test_calendar_from_panel_uses_index_and_stock_consensus() -> None:
    days = weekdays(date(2024, 1, 1), 10)
    index_only = days[2]  # index has it, stocks have no volume: still a trading day
    stock_only = date(2024, 1, 6)  # Saturday special session: stocks traded, index missing
    stale_holiday = days[5]  # stocks carry zero-volume stale bars, index lacks it

    bench_dates = [d for d in days if d != stale_holiday]

    def stock(symbol: str) -> pl.DataFrame:
        df = make_bars(symbol, days).filter(pl.col("date") != days[2])
        df = df.with_columns(
            pl.when(pl.col("date") == stale_holiday)
            .then(0)
            .otherwise(pl.col("volume"))
            .alias("volume")
        )
        extra = make_bars(symbol, [stock_only])
        return pl.concat([df, extra]).sort("date")

    cal = TradingCalendar.from_panel(bench_dates, [stock("A"), stock("B"), stock("C")])
    assert cal.is_trading_day(index_only)
    assert cal.is_trading_day(stock_only)
    assert not cal.is_trading_day(stale_holiday)


def test_calendar_ignores_symbols_not_yet_listed() -> None:
    days = weekdays(date(2024, 1, 1), 10)
    old = make_bars("OLD", days)
    new = make_bars("NEW", days[6:])  # listed later; must not dilute earlier days
    cal = TradingCalendar.from_panel([], [old, new])
    assert all(cal.is_trading_day(d) for d in days)


def test_benchmark_gaps_downgrade_to_warnings() -> None:
    df = make_bars("IDX", DAYS[:-2]).filter(pl.col("date") != DAYS[10])
    strict = validate_symbol(df, "IDX", CAL, expected_last=DAYS[-1])
    lenient = validate_symbol(df, "IDX", CAL, expected_last=DAYS[-1], gaps_are_errors=False)
    assert {i.severity for i in strict if i.kind in ("missing_trading_day", "stale")} == {"error"}
    assert {i.severity for i in lenient if i.kind in ("missing_trading_day", "stale")} == {
        "warning"
    }


# ---- stale placeholder bars ----
def _with_stale(day_stale: date) -> pl.DataFrame:
    df = make_bars("ABC", DAYS)
    return df.with_columns(
        *(
            pl.when(pl.col("date") == day_stale).then(pl.col("close")).otherwise(pl.col(c)).alias(c)
            for c in ("open", "high", "low")
        ),
        pl.when(pl.col("date") == day_stale).then(0).otherwise(pl.col("volume")).alias("volume"),
    )


def test_flag_stale_bars_only_flags_flat_zero_volume() -> None:
    flagged = flag_stale_bars(_with_stale(DAYS[4]))
    assert flagged.filter(pl.col("is_stale"))["date"].to_list() == [DAYS[4]]


def test_drop_stale_only_on_non_trading_days() -> None:
    flagged = flag_stale_bars(_with_stale(DAYS[4]))
    # day is a trading day in CAL: stale bar is kept (flagged) so the series has no hole
    kept, dropped = drop_stale_non_trading_bars(flagged, CAL)
    assert dropped == 0
    assert len(kept) == len(DAYS)
    # day is not in the calendar: the placeholder is removed
    cal_without = TradingCalendar.from_dates(d for d in DAYS if d != DAYS[4])
    kept, dropped = drop_stale_non_trading_bars(flagged, cal_without)
    assert dropped == 1
    assert DAYS[4] not in kept["date"].to_list()


def test_stale_bars_warn_as_stale_not_zero_volume() -> None:
    issues = check_integrity(flag_stale_bars(_with_stale(DAYS[4])), "ABC", CAL)
    assert "stale_bar" in kinds(issues)
    assert "zero_volume" not in kinds(issues)


def test_real_zero_volume_still_warns() -> None:
    df = make_bars("ABC", DAYS).with_columns(
        pl.when(pl.col("date") == DAYS[4]).then(0).otherwise(pl.col("volume")).alias("volume")
    )
    issues = check_integrity(flag_stale_bars(df), "ABC", CAL)
    assert "zero_volume" in kinds(issues)
    assert "stale_bar" not in kinds(issues)
