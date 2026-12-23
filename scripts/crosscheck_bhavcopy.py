"""Compare one-day returns in the clean store with official NSE Bhavcopy.

Checks a random sample of trading days plus every split / manual-adjustment ex-date
(NSE's full archive starts around December 2019).

Usage:
    python scripts/crosscheck_bhavcopy.py --samples 25 --seed 7
"""

from __future__ import annotations

import argparse

from quantara.data.crosscheck import crosscheck, sample_dates
from quantara.data.store import DataStore


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=25)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--tolerance", type=float, default=0.005)
    args = parser.parse_args()

    store = DataStore()
    dates = sample_dates(store, args.samples, args.seed)
    report = crosscheck(store, dates, tolerance=args.tolerance, pause_seconds=0.5)

    print(f"dates checked: {len(dates)} ({dates[0]} .. {dates[-1]})")
    print(
        f"compared: {report.compared}  stale-skipped: {report.skipped_stale}  "
        f"not in NSE file: {report.not_in_nse}  empty NSE days: {len(report.empty_days)}"
    )
    for day, reason in report.unavailable_days.items():
        print(f"  NSE file unavailable for {day}: {reason}")
    print(f"split-day differences explained by a clean ratio: {len(report.explained)}")
    for e in report.explained:
        note = (
            ""
            if abs(e.implied_ratio / e.recorded_ratio - 1) < 0.015
            else "  <- Yahoo event differs"
        )
        print(
            f"  split  {e.symbol:12} {e.date} implied={e.implied_ratio:.4f} "
            f"yahoo_event={e.recorded_ratio:.4f}{note}"
        )
    for m in report.known_differences:
        print(f"  known  {m.symbol:12} {m.date} ours={m.ours_ret:+.2%} nse={m.nse_ret:+.2%}")
    for m in report.mismatches[:40]:
        label = f"  MISMATCH {m.symbol:12} {m.date}"
        print(f"{label} ours={m.ours_ret:+.2%} nse={m.nse_ret:+.2%} diff={m.diff:.2%}")
    print(f"mismatches: {len(report.mismatches)}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
