"""Risk limits, loaded from config/risk/*.yaml and validated."""

from __future__ import annotations

from datetime import time
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from quantara.core.paths import CONFIG_DIR


def _parse_time(value: object) -> time:
    if isinstance(value, time):
        return value
    hour, minute = str(value).split(":")
    return time(int(hour), int(minute))


class RiskLimits(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    stop_loss_pct: float = Field(gt=0, lt=1)
    take_profit_pct: float = Field(gt=0)
    max_position_pct: float = Field(gt=0, le=1)
    max_open_positions: int = Field(gt=0)
    max_gross_exposure_pct: float = Field(gt=0, le=5)
    allow_short: bool = False

    daily_loss_limit_pct: float = Field(gt=0, lt=1)
    daily_profit_target_pct: float | None = Field(default=None, gt=0)
    max_orders_per_day: int = Field(gt=0)

    session_open: time
    entry_cutoff: time
    square_off: time
    time_limit_minutes: int | None = Field(default=None, gt=0)

    price_bands: dict[str, tuple[float, float]] = Field(default_factory=dict)

    @field_validator("session_open", "entry_cutoff", "square_off", mode="before")
    @classmethod
    def _times(cls, v: object) -> time:
        return _parse_time(v)

    @model_validator(mode="after")
    def _consistent(self) -> RiskLimits:
        if not self.session_open < self.entry_cutoff < self.square_off:
            raise ValueError("need session_open < entry_cutoff < square_off")
        for sym, (lo, hi) in self.price_bands.items():
            if not 0 < lo < hi:
                raise ValueError(f"price band for {sym} must satisfy 0 < min < max")
        return self


def load_limits(path: Path | None = None) -> RiskLimits:
    path = path or CONFIG_DIR / "risk" / "default.yaml"
    return RiskLimits(**yaml.safe_load(path.read_text(encoding="utf-8")))
