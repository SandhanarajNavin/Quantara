"""Run the daily swing paper-trading step, or replay a past period into a separate journal.

Usage:
    python scripts/run_daily.py                       # today's step on the live journal (Prefect)
    python scripts/run_daily.py --no-prefect --asof 2026-12-24
    python scripts/run_daily.py --replay-from 2026-01-02 --replay-to 2026-12-24

A replay feeds history day by day through the exact same code (no lookahead: each decision only
sees data up to its day) into data/paper/replay.sqlite. It is a backtest, not forward paper trading.
"""

from __future__ import annotations

import argparse
from datetime import date

from quantara.core.logging import configure_logging
from quantara.core.paths import DATA_DIR
from quantara.data.store import DataStore
from quantara.paper import PaperJournal
from quantara.pipeline.daily import run_daily, trading_days


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asof", type=date.fromisoformat)
    p.add_argument("--no-refresh", action="store_true")
    p.add_argument("--no-prefect", action="store_true")
    p.add_argument("--replay-from", type=date.fromisoformat)
    p.add_argument("--replay-to", type=date.fromisoformat, default=date.today())
    args = p.parse_args()
    configure_logging("WARNING")

    if args.replay_from:
        store = DataStore()
        path = DATA_DIR / "paper" / "replay.sqlite"
        path.unlink(missing_ok=True)
        journal = PaperJournal(path)
        journal.set_meta("mode", "replay")
        days = trading_days(store, args.replay_from, args.replay_to)
        for d in days:
            r = run_daily(store, journal, d, report_dir=None)
            if r.new_targets or r.executed_targets_from:
                print(
                    f"{d}  equity {r.equity:>12,.0f}  positions {len(r.positions):2d}"
                    f"  decided {len(r.new_targets):2d}  executed {r.executed_targets_from or '-'}"
                )
        last = journal.rows("equity", 1)[0]
        print(f"\nreplayed {len(days)} days -> {path}\nfinal equity {last['equity']:,.0f}")
        return 0

    if args.no_prefect:
        journal = PaperJournal(DATA_DIR / "paper" / "live.sqlite")
        journal.set_meta("mode", "live_paper")
        report = run_daily(DataStore(), journal, args.asof or date.today())
        print(report.to_json())
        return 0

    from quantara.pipeline.flow import daily_flow

    daily_flow(asof=args.asof, refresh=not args.no_refresh)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
