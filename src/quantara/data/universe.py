"""Instrument universe, loaded from versioned CSV files in config/universe/.

Caveat: the CSV is a snapshot of *current* constituents. Applying it to past dates
introduces survivorship bias (stocks that left the index are missing). Treat backtest
results on this universe as optimistic until point-in-time membership is added.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from quantara.core.paths import CONFIG_DIR


@dataclass(frozen=True)
class Instrument:
    symbol: str  # NSE trading symbol, used as the key everywhere in this project
    yahoo_symbol: str  # symbol used to download from Yahoo Finance
    name: str


BENCHMARK = Instrument(symbol="NIFTY50", yahoo_symbol="^NSEI", name="Nifty 50 Index")


def load_universe(name: str = "nifty50", config_dir: Path = CONFIG_DIR) -> list[Instrument]:
    path = config_dir / "universe" / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"universe file not found: {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    instruments = [
        Instrument(symbol=r["symbol"], yahoo_symbol=r["yahoo_symbol"], name=r["name"]) for r in rows
    ]
    symbols = [i.symbol for i in instruments]
    if len(symbols) != len(set(symbols)):
        raise ValueError(f"duplicate symbols in universe {name!r}")
    return instruments
