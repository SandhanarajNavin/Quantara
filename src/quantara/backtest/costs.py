"""Indian equity delivery (CNC) transaction costs.

Every rate lives in config/costs/cnc_charges.yaml. Rates change, so nothing is hard-coded.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from quantara.core.paths import CONFIG_DIR


@dataclass(frozen=True)
class CostSchedule:
    """All rates as fractions (0.001 = 0.1%), money amounts in rupees."""

    name: str
    brokerage_pct: float
    brokerage_flat_per_order: float
    brokerage_cap_per_order: float | None
    stt_buy: float
    stt_sell: float
    exchange_txn: float
    sebi_fee: float
    stamp_duty_buy: float
    gst: float
    dp_charge_per_sell_scrip: float  # excluding GST
    slippage: float  # adverse price move per fill

    @classmethod
    def from_percent_dict(cls, raw: dict) -> CostSchedule:
        brokerage = raw.get("brokerage", {})
        cap = brokerage.get("cap_per_order")
        return cls(
            name=str(raw.get("name", "unnamed")),
            brokerage_pct=float(brokerage.get("pct", 0.0)) / 100,
            brokerage_flat_per_order=float(brokerage.get("flat_per_order", 0.0)),
            brokerage_cap_per_order=None if cap is None else float(cap),
            stt_buy=float(raw["stt_pct_buy"]) / 100,
            stt_sell=float(raw["stt_pct_sell"]) / 100,
            exchange_txn=float(raw["exchange_txn_pct"]) / 100,
            sebi_fee=float(raw["sebi_fee_pct"]) / 100,
            stamp_duty_buy=float(raw["stamp_duty_pct_buy"]) / 100,
            gst=float(raw["gst_pct"]) / 100,
            dp_charge_per_sell_scrip=float(raw["dp_charge_per_sell_scrip"]),
            slippage=float(raw.get("slippage_bps", 0.0)) / 10_000,
        )


def load_cost_schedule(path: Path | None = None) -> CostSchedule:
    path = path or CONFIG_DIR / "costs" / "cnc_charges.yaml"
    return CostSchedule.from_percent_dict(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class TradeCost:
    brokerage: float
    stt: float
    exchange: float
    sebi: float
    stamp: float
    gst: float
    dp: float

    @property
    def total(self) -> float:
        return (
            self.brokerage + self.stt + self.exchange + self.sebi + self.stamp + self.gst + self.dp
        )


class CncCostModel:
    """Charges for one executed order, computed from its traded value in rupees."""

    def __init__(self, schedule: CostSchedule) -> None:
        self.schedule = schedule

    def _brokerage(self, value: float) -> float:
        s = self.schedule
        charge = value * s.brokerage_pct + s.brokerage_flat_per_order
        if s.brokerage_cap_per_order is not None:
            charge = min(charge, s.brokerage_cap_per_order)
        return charge

    def _cost(self, value: float, *, stt: float, stamp: float, dp_ex_gst: float) -> TradeCost:
        if value < 0:
            raise ValueError("traded value cannot be negative")
        if value == 0:
            return TradeCost(0, 0, 0, 0, 0, 0, 0)
        s = self.schedule
        brokerage = self._brokerage(value)
        exchange = value * s.exchange_txn
        sebi = value * s.sebi_fee
        gst = (brokerage + exchange + sebi + dp_ex_gst) * s.gst
        return TradeCost(
            brokerage=brokerage,
            stt=value * stt,
            exchange=exchange,
            sebi=sebi,
            stamp=value * stamp,
            gst=gst,
            dp=dp_ex_gst,
        )

    def buy_cost(self, value: float) -> TradeCost:
        return self._cost(
            value, stt=self.schedule.stt_buy, stamp=self.schedule.stamp_duty_buy, dp_ex_gst=0.0
        )

    def sell_cost(self, value: float) -> TradeCost:
        return self._cost(
            value,
            stt=self.schedule.stt_sell,
            stamp=0.0,
            dp_ex_gst=self.schedule.dp_charge_per_sell_scrip,
        )

    @property
    def slippage(self) -> float:
        return self.schedule.slippage
