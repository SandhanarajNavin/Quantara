"""How big must an intraday move be to pay for the costs? (no strategy, just arithmetic)

For each interval it measures the typical absolute move over a holding period of k bars, converts
the round-trip cost (brokerage, STT, exchange, stamp, GST, slippage on both fills) to basis
points for a given order size, and computes the directional accuracy needed just to break even:
    p_breakeven = 0.5 + cost / (2 * mean|move|)
A predictor that is right less often than that loses money before it even starts.

Usage:
    python scripts/intraday_cost_hurdle.py --notional 100000
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import polars as pl

from quantara.backtest.costs import CncCostModel, load_cost_schedule
from quantara.core.paths import CONFIG_DIR
from quantara.intraday.bars import INTERVAL_MINUTES, resample
from quantara.intraday.store import IntradayStore


def round_trip_bps(model: CncCostModel, notional: float, short: bool = False) -> float:
    """Costs of buying then selling `notional` rupees, as basis points of notional."""
    slip = model.slippage * notional * 2  # adverse move on each of the two fills
    fees = model.buy_cost(notional).total + model.sell_cost(notional).total
    return (fees + slip) / notional * 1e4


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notional", type=float, default=100_000.0)
    p.add_argument("--symbols", type=int, default=15)
    args = p.parse_args()

    model = CncCostModel(load_cost_schedule(Path(CONFIG_DIR) / "costs" / "mis_charges.yaml"))
    print(
        f"order size Rs {args.notional:,.0f}; round trip cost "
        f"{round_trip_bps(model, args.notional):.1f} bps "
        f"(Rs {round_trip_bps(model, args.notional) * args.notional / 1e4:,.0f})"
    )
    for small in (20_000, 50_000, 200_000, 500_000):
        print(f"   at Rs {small:>9,}: {round_trip_bps(model, small):5.1f} bps")
    print()

    store = IntradayStore()
    syms = sorted(p.stem for p in (store.root / "1h").glob("*.parquet"))[: args.symbols]
    sources = {"1h": store.read("1h", syms)}
    if (store.root / "5m").exists():
        five = store.read("5m", syms)
        sources["10m"] = resample(five, 10)
        sources["5m"] = five
    cost = round_trip_bps(model, args.notional)
    print(
        f"{'bars':<5} {'hold':<8} {'mean |move|':>11} {'median':>8} {'cost':>6} "
        f"{'breakeven accuracy':>19}  samples"
    )
    for name, df in sources.items():
        minutes = INTERVAL_MINUTES[name]
        for k in (1, 3, 6):
            df2 = df.sort("symbol", "ts").with_columns(pl.col("ts").dt.date().alias("d"))
            # hold k bars within a single session only (no overnight gaps)
            moves = (
                df2.with_columns(
                    (pl.col("close").shift(-k).over("symbol", "d") / pl.col("close") - 1).alias("m")
                )
                .drop_nulls("m")["m"]
                .abs()
                .to_numpy()
                * 1e4
            )
            if moves.size == 0:
                continue
            be = 0.5 + cost / (2 * moves.mean())
            print(
                f"{name:<5} {k * minutes:>4} min {moves.mean():>9.1f}bp {np.median(moves):>6.1f}bp "
                f"{cost:>4.1f}bp {be:>18.1%}  {moves.size:,}"
            )
    print("\nA breakeven accuracy above ~55% on moves this small is very hard to sustain.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
