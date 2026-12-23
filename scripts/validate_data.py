"""Re-validate everything already in the clean store.

The trading calendar is rebuilt from the benchmark plus the stocks, exactly as in
backfill.py.

Usage:
    python scripts/validate_data.py
"""

from __future__ import annotations

from quantara.data.calendar import TradingCalendar
from quantara.data.store import DataStore
from quantara.data.universe import BENCHMARK
from quantara.data.validation import validate_symbol


def main() -> int:
    store = DataStore()
    if not store.has_clean(BENCHMARK.symbol):
        print("no benchmark data; run scripts/backfill.py first")
        return 2
    stocks = [s for s in store.symbols() if s != BENCHMARK.symbol]
    calendar = TradingCalendar.from_panel(
        store.read_clean(BENCHMARK.symbol)["date"].to_list(),
        [store.read_clean(s) for s in stocks],
    )

    failures = 0
    for symbol in store.symbols():
        issues = validate_symbol(
            store.read_clean(symbol),
            symbol,
            calendar,
            expected_last=calendar.last,
            gaps_are_errors=symbol != BENCHMARK.symbol,
        )
        for issue in issues:
            label = f"{issue.severity.upper():7} {symbol:13} {issue.kind}"
            print(f"{label} x{issue.count} {issue.sample}")
        failures += sum(1 for i in issues if i.severity == "error")
    print(f"\n{len(store.symbols())} symbols checked, {failures} errors")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
