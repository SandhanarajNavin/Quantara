"""Performance metrics for an equity curve and for the trades behind it."""

from __future__ import annotations

import itertools
import math
from dataclasses import asdict, dataclass
from datetime import date

import polars as pl

TRADING_DAYS = 252


@dataclass(frozen=True)
class PerformanceMetrics:
    start: date
    end: date
    years: float
    total_return: float
    cagr: float
    annual_volatility: float
    sharpe: float
    sortino: float
    max_drawdown: float  # negative number, e.g. -0.25 for a 25% fall from the peak
    max_drawdown_days: int  # longest run of trading days spent below a previous peak
    calmar: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _safe_div(a: float, b: float) -> float:
    return a / b if b else float("nan")


def drawdown_series(values: list[float]) -> list[float]:
    peak = -math.inf
    out: list[float] = []
    for v in values:
        peak = max(peak, v)
        out.append(v / peak - 1.0)
    return out


def compute_metrics(
    equity: pl.DataFrame, initial_capital: float, risk_free_annual: float = 0.0
) -> PerformanceMetrics:
    """`equity` has columns date and equity (end-of-day value). The starting capital is
    treated as the value just before the first date, so the first day's move counts."""
    if equity.is_empty():
        raise ValueError("empty equity curve")
    dates: list[date] = equity["date"].to_list()
    values = [initial_capital, *equity["equity"].to_list()]

    rets = [b / a - 1.0 for a, b in itertools.pairwise(values)]
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1) if len(rets) > 1 else 0.0
    daily_rf = risk_free_annual / TRADING_DAYS
    excess = [r - daily_rf for r in rets]
    excess_mean = sum(excess) / len(excess)
    downside = math.sqrt(sum(min(e, 0.0) ** 2 for e in excess) / len(excess))

    years = max((dates[-1] - dates[0]).days / 365.25, 1 / 365.25)
    total = values[-1] / values[0] - 1.0
    cagr = (values[-1] / values[0]) ** (1 / years) - 1.0 if values[-1] > 0 else -1.0
    vol = math.sqrt(var) * math.sqrt(TRADING_DAYS)

    dd = drawdown_series(values)
    longest = run = 0
    for d in dd:
        run = run + 1 if d < 0 else 0
        longest = max(longest, run)
    max_dd = min(dd)

    return PerformanceMetrics(
        start=dates[0],
        end=dates[-1],
        years=years,
        total_return=total,
        cagr=cagr,
        annual_volatility=vol,
        sharpe=_safe_div(excess_mean * TRADING_DAYS, vol),
        sortino=_safe_div(excess_mean * TRADING_DAYS, downside * math.sqrt(TRADING_DAYS)),
        max_drawdown=max_dd,
        max_drawdown_days=longest,
        calmar=_safe_div(cagr, abs(max_dd)),
    )


@dataclass(frozen=True)
class TradeStats:
    round_trips: int
    win_rate: float
    avg_win: float  # rupees
    avg_loss: float  # rupees, negative
    expectancy: float  # average rupee P&L per round trip, after all costs
    profit_factor: float
    avg_holding_days: float


def round_trip_stats(trades: pl.DataFrame) -> TradeStats:
    """Realized P&L per sell, using average cost per share (buy costs included in the cost,
    sell costs deducted from proceeds). Open positions are not counted."""
    book: dict[str, tuple[int, float, date]] = {}  # symbol -> (qty, total basis, entry date)
    pnls: list[float] = []
    holds: list[int] = []
    for row in trades.sort("date").iter_rows(named=True):
        sym, qty = row["symbol"], row["qty"]
        if row["side"] == "BUY":
            have, basis, entry = book.get(sym, (0, 0.0, row["date"]))
            book[sym] = (
                have + qty,
                basis + row["value"] + row["costs"],
                entry if have else row["date"],
            )
        else:
            have, basis, entry = book[sym]
            avg = basis / have
            pnls.append(row["value"] - row["costs"] - avg * qty)
            holds.append((row["date"] - entry).days)
            left = have - qty
            book[sym] = (left, basis - avg * qty, entry)
            if left == 0:
                del book[sym]

    if not pnls:
        nan = float("nan")
        return TradeStats(0, nan, nan, nan, nan, nan, nan)
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    gross_win, gross_loss = sum(wins), -sum(losses)
    return TradeStats(
        round_trips=len(pnls),
        win_rate=len(wins) / len(pnls),
        avg_win=gross_win / len(wins) if wins else 0.0,
        avg_loss=sum(losses) / len(losses) if losses else 0.0,
        expectancy=sum(pnls) / len(pnls),
        profit_factor=_safe_div(gross_win, gross_loss) if gross_loss else float("inf"),
        avg_holding_days=sum(holds) / len(holds),
    )


def annual_turnover(trades: pl.DataFrame, equity: pl.DataFrame, years: float) -> float:
    """One-way turnover per year: total bought value / average equity / years."""
    if trades.is_empty() or years <= 0:
        return 0.0
    bought = float(trades.filter(pl.col("side") == "BUY")["value"].sum())
    return bought / float(equity["equity"].mean()) / years  # type: ignore[arg-type]
