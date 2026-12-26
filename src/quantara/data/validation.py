"""Data-quality checks for daily OHLCV tables.

Two layers:
1. A pandera schema for structure (types, positive prices, unique symbol/date).
2. Integrity checks that need market context (calendar gaps, OHLC consistency, jumps).

Checks never mutate data. They return `Issue` records so the caller decides what to do.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Literal

import pandera.errors
import pandera.polars as pa
import polars as pl

from quantara.data.calendar import TradingCalendar

Severity = Literal["error", "warning"]

# NSE circuit limits cap most stocks at +/-20% a day. Close is split-adjusted, so a
# larger one-day move with no corporate action is suspicious data.
EXTREME_RETURN_THRESHOLD = 0.25

# Split/bonus ratios whose unadjusted signature (a ~1/k one-day drop) we refuse to accept.
# Ratios below 1.5 are excluded: a -20% to -25% day can be a genuine circuit-limit crash.
_SPLIT_RATIOS = (1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 10.0)


@dataclass(frozen=True)
class Issue:
    symbol: str
    kind: str
    severity: Severity
    count: int
    sample: tuple[str, ...] = ()
    detail: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


OHLCV_PANDERA_SCHEMA = pa.DataFrameSchema(
    {
        "symbol": pa.Column(pl.String, nullable=False),
        "date": pa.Column(pl.Date, nullable=False),
        "open": pa.Column(pl.Float64, pa.Check.gt(0), nullable=False),
        "high": pa.Column(pl.Float64, pa.Check.gt(0), nullable=False),
        "low": pa.Column(pl.Float64, pa.Check.gt(0), nullable=False),
        "close": pa.Column(pl.Float64, pa.Check.gt(0), nullable=False),
        "adj_close": pa.Column(pl.Float64, pa.Check.gt(0), nullable=False),
        "volume": pa.Column(pl.Int64, pa.Check.ge(0), nullable=False),
        "dividends": pa.Column(pl.Float64, pa.Check.ge(0), nullable=False),
        "splits": pa.Column(pl.Float64, pa.Check.ge(0), nullable=False),
    },
    unique=["symbol", "date"],
    strict=False,
)


def _sample(dates: list[date], limit: int = 5) -> tuple[str, ...]:
    return tuple(d.isoformat() for d in dates[:limit])


def check_schema(df: pl.DataFrame, symbol: str) -> list[Issue]:
    try:
        OHLCV_PANDERA_SCHEMA.validate(df, lazy=True)
    except pandera.errors.SchemaErrors as exc:
        cases = exc.failure_cases
        count = len(cases) if hasattr(cases, "__len__") else 1
        return [
            Issue(
                symbol=symbol,
                kind="schema",
                severity="error",
                count=count,
                detail=str(exc).splitlines()[0][:200],
            )
        ]
    except pandera.errors.SchemaError as exc:
        return [Issue(symbol, "schema", "error", 1, detail=str(exc)[:200])]
    return []


def check_integrity(
    df: pl.DataFrame,
    symbol: str,
    calendar: TradingCalendar,
    *,
    expected_last: date | None = None,
    gaps_are_errors: bool = True,
    confirmed_real_moves: frozenset[date] = frozenset(),
) -> list[Issue]:
    """Market-aware checks on one symbol's rows (already sorted or not; we sort here).

    `gaps_are_errors=False` downgrades missing days and staleness to warnings. It is used
    for the benchmark index, whose Yahoo feed is known to skip sessions and lag by a day.
    """
    gap_severity: Severity = "error" if gaps_are_errors else "warning"
    issues: list[Issue] = []
    if df.is_empty():
        return [Issue(symbol, "no_data", "error", 0, detail="no rows returned")]

    df = df.sort("date")
    dates: list[date] = df["date"].to_list()

    # OHLC consistency: high must be the max and low the min of the bar.
    bad_ohlc = df.filter(
        (pl.col("high") < pl.max_horizontal("open", "close", "low"))
        | (pl.col("low") > pl.min_horizontal("open", "close", "high"))
    )
    if not bad_ohlc.is_empty():
        issues.append(
            Issue(
                symbol,
                "ohlc_inconsistent",
                "error",
                len(bad_ohlc),
                _sample(bad_ohlc["date"].to_list()),
            )
        )

    # Stale flat bars are Yahoo placeholders for sessions it has no data for. They stay in
    # the table (flagged) so the series has no hole, but nothing should trade on them.
    if "is_stale" in df.columns:
        stale = df.filter(pl.col("is_stale"))
        if not stale.is_empty():
            issues.append(
                Issue(
                    symbol,
                    "stale_bar",
                    "warning",
                    len(stale),
                    _sample(stale["date"].to_list()),
                    detail="flat zero-volume placeholder bar; flagged is_stale",
                )
            )
        df_real = df.filter(~pl.col("is_stale"))
    else:
        df_real = df

    # Any other zero-volume day is suspicious but not fatal.
    zero_vol = df_real.filter(pl.col("volume") == 0)
    if not zero_vol.is_empty():
        issues.append(
            Issue(
                symbol, "zero_volume", "warning", len(zero_vol), _sample(zero_vol["date"].to_list())
            )
        )

    # Large one-day moves with no split or bonus on that date.
    returns = df.with_columns((pl.col("close") / pl.col("close").shift(1) - 1).alias("ret"))
    extreme = returns.filter(
        (pl.col("ret").abs() > EXTREME_RETURN_THRESHOLD) & (pl.col("splits") == 0)
    )
    if not extreme.is_empty():
        issues.append(
            Issue(
                symbol,
                "extreme_return",
                "warning",
                len(extreme),
                _sample(extreme["date"].to_list()),
                detail=f"|1-day return| > {EXTREME_RETURN_THRESHOLD:.0%} without a split",
            )
        )

    # A one-day step of about 1/k (k = a common split ratio) with no split event means a
    # split or bonus was missed or mis-dated in the source. Prices before it would be
    # k times too high, which silently corrupts every return, so this blocks the symbol.
    unexplained_step = returns.filter(
        (pl.col("splits") == 0)
        & ~pl.col("date").is_in(list(confirmed_real_moves))
        & pl.any_horizontal(*[((pl.col("ret") + 1) * k - 1).abs() < 0.03 for k in _SPLIT_RATIOS])
    )
    if not unexplained_step.is_empty():
        issues.append(
            Issue(
                symbol,
                "possible_unadjusted_split",
                "error",
                len(unexplained_step),
                _sample(unexplained_step["date"].to_list()),
                detail="close steps by ~1/k with no split event; add a manual adjustment",
            )
        )

    # Calendar gaps: trading days between this symbol's first and last bar that are absent.
    present = set(dates)
    expected = calendar.between(dates[0], dates[-1])
    missing = [d for d in expected if d not in present]
    if missing:
        issues.append(
            Issue(symbol, "missing_trading_day", gap_severity, len(missing), _sample(missing))
        )

    # Bars on days the benchmark did not trade (stale prints, wrong dates).
    extra = sorted(d for d in present if d <= calendar.last and not calendar.is_trading_day(d))
    if extra:
        issues.append(Issue(symbol, "non_trading_day_bar", "warning", len(extra), _sample(extra)))

    # Freshness.
    if expected_last is not None and dates[-1] < expected_last:
        issues.append(
            Issue(
                symbol,
                "stale",
                gap_severity,
                1,
                (dates[-1].isoformat(),),
                detail=f"last bar {dates[-1]} is before expected {expected_last}",
            )
        )
    return issues


def validate_symbol(
    df: pl.DataFrame,
    symbol: str,
    calendar: TradingCalendar,
    *,
    expected_last: date | None = None,
    gaps_are_errors: bool = True,
    confirmed_real_moves: frozenset[date] = frozenset(),
) -> list[Issue]:
    issues = check_schema(df, symbol) if not df.is_empty() else []
    issues.extend(
        check_integrity(
            df,
            symbol,
            calendar,
            expected_last=expected_last,
            gaps_are_errors=gaps_are_errors,
            confirmed_real_moves=confirmed_real_moves,
        )
    )
    return issues


def load_confirmed_real_moves(path: Path | None = None) -> dict[str, frozenset[date]]:
    """symbol -> dates of confirmed real large drops (config/corporate_actions)."""
    import yaml

    from quantara.core.paths import CONFIG_DIR

    path = path or CONFIG_DIR / "corporate_actions" / "confirmed_real_moves.yaml"
    if not path.exists():
        return {}
    out: dict[str, set[date]] = {}
    for m in yaml.safe_load(path.read_text(encoding="utf-8")).get("moves", []):
        out.setdefault(m["symbol"], set()).add(m["date"])
    return {k: frozenset(v) for k, v in out.items()}
