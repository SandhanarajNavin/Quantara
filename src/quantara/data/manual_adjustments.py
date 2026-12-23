"""Manual corrections for known-bad source history.

See config/corporate_actions/manual_adjustments.yaml for the entries and their evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import polars as pl
import yaml

from quantara.core.paths import CONFIG_DIR

# An adjustment is applied only if the close steps by roughly 1/ratio at the boundary.
STEP_TOLERANCE = 0.08

_PRICE_COLUMNS = ["open", "high", "low", "close", "adj_close", "dividends"]


@dataclass(frozen=True)
class ManualAdjustment:
    symbol: str
    adjust_before: date  # bars strictly before this date are rescaled
    ratio: float  # prices before the boundary are divided by this
    reason: str
    adjust_volume: bool = False
    record_event_on: date | None = None  # also record a split event on this date


@dataclass(frozen=True)
class AdjustmentOutcome:
    adjustment: ManualAdjustment
    applied: bool
    detail: str


def load_manual_adjustments(config_dir: Path = CONFIG_DIR) -> list[ManualAdjustment]:
    path = config_dir / "corporate_actions" / "manual_adjustments.yaml"
    if not path.exists():
        return []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: list[ManualAdjustment] = []
    for entry in raw.get("adjustments", []):
        ratio = float(entry["ratio"])
        if ratio <= 0:
            raise ValueError(f"manual adjustment for {entry['symbol']} has non-positive ratio")
        out.append(
            ManualAdjustment(
                symbol=entry["symbol"],
                adjust_before=entry["adjust_before"],
                ratio=ratio,
                reason=" ".join(str(entry.get("reason", "")).split()),
                adjust_volume=bool(entry.get("adjust_volume", False)),
                record_event_on=entry.get("record_event_on"),
            )
        )
    return out


def _observed_step(df: pl.DataFrame, boundary: date) -> float | None:
    """close(boundary) / close(previous bar), or None if it cannot be measured."""
    ordered = df.sort("date")
    idx = ordered.with_row_index().filter(pl.col("date") == boundary)
    if idx.is_empty():
        return None
    i = int(idx["index"][0])
    if i == 0:
        return None
    closes = ordered["close"]
    return float(closes[i] / closes[i - 1])


def apply_manual_adjustments(
    df: pl.DataFrame, adjustments: list[ManualAdjustment]
) -> tuple[pl.DataFrame, list[AdjustmentOutcome]]:
    """Apply the entries that match this frame's symbol. Returns (frame, outcomes)."""
    outcomes: list[AdjustmentOutcome] = []
    if df.is_empty():
        return df, outcomes
    symbol = df["symbol"][0]

    for adj in (a for a in adjustments if a.symbol == symbol):
        step = _observed_step(df, adj.adjust_before)
        expected = 1.0 / adj.ratio
        if step is None or abs(step / expected - 1.0) > STEP_TOLERANCE:
            seen = "no bar" if step is None else f"{step:.4f}"
            outcomes.append(
                AdjustmentOutcome(
                    adj,
                    applied=False,
                    detail=f"skipped: expected a close step near {expected:.4f} on "
                    f"{adj.adjust_before}, saw {seen} (source data may have been fixed)",
                )
            )
            continue

        before = pl.col("date") < adj.adjust_before
        df = df.with_columns(
            *[
                pl.when(before).then(pl.col(c) / adj.ratio).otherwise(pl.col(c)).alias(c)
                for c in _PRICE_COLUMNS
            ]
        )
        if adj.adjust_volume:
            df = df.with_columns(
                pl.when(before)
                .then((pl.col("volume") * adj.ratio).round().cast(pl.Int64))
                .otherwise(pl.col("volume"))
                .alias("volume")
            )
        if adj.record_event_on is not None:
            df = df.with_columns(
                pl.when(pl.col("date") == adj.record_event_on)
                .then(adj.ratio)
                .otherwise(pl.col("splits"))
                .alias("splits")
            )
        outcomes.append(AdjustmentOutcome(adj, applied=True, detail=adj.reason))
    return df, outcomes
