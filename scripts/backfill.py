"""Download and validate daily history for a universe.

Usage:
    python scripts/backfill.py --universe nifty50 --start 2016-01-01
"""

from __future__ import annotations

import argparse
import logging
from datetime import date

from quantara.data.ingest import backfill
from quantara.data.universe import load_universe


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--universe", default="nifty50")
    parser.add_argument("--start", default="2016-01-01", type=date.fromisoformat)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = backfill(load_universe(args.universe), args.start)
    path = report.write()

    clean = len(report.clean_symbols)
    total = len(report.results)
    print(f"\n{clean}/{total} symbols clean. Report: {path}")
    for r in report.results:
        if r.fetch_error:
            print(f"  FETCH FAILED  {r.symbol}: {r.fetch_error[:100]}")
        for issue in r.issues:
            label = f"{issue.severity.upper():7} {r.symbol:13} {issue.kind}"
            print(f"  {label} x{issue.count} {issue.sample}")
    return 0 if clean == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
