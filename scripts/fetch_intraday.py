"""Download intraday bars into data/intraday/ (Yahoo: short windows; Kite: real history).

Usage:
    python scripts/fetch_intraday.py --source yahoo --interval 1h --days 700 --limit 15
    python scripts/fetch_intraday.py --source kite --interval 1m --start 2024-01-01
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from quantara.data.universe import load_universe
from quantara.intraday.kite import KiteHistorical
from quantara.intraday.store import IntradayStore
from quantara.intraday.yahoo import fetch_intraday
from quantara.settings import get_settings


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", choices=["yahoo", "kite"], default="yahoo")
    p.add_argument("--interval", default="1h")
    p.add_argument("--days", type=int, default=60)
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--limit", type=int, default=0, help="only the first N universe symbols")
    args = p.parse_args()

    universe = load_universe()[: args.limit or None]
    store = IntradayStore()
    kite = None
    if args.source == "kite":
        s = get_settings()
        if not (s.kite_api_key and s.kite_access_token):
            print("Set QUANTARA_KITE_API_KEY and QUANTARA_KITE_ACCESS_TOKEN in .env first.")
            return 2
        kite = KiteHistorical(s.kite_api_key, s.kite_access_token)

    failures = 0
    for inst in universe:
        try:
            if kite is not None:
                start = args.start or date.today() - timedelta(days=args.days)
                df = kite.fetch(inst.symbol, args.interval, start, date.today())
            else:
                df = fetch_intraday(inst.yahoo_symbol, inst.symbol, args.interval, args.days)
            if df.is_empty():
                raise RuntimeError("no rows")
            store.write(args.interval, inst.symbol, df)
            print(f"{inst.symbol:<12} {df.height:>7} bars  {df['ts'].min()} -> {df['ts'].max()}")
        except Exception as exc:
            failures += 1
            print(f"{inst.symbol:<12} FAILED: {str(exc).encode('ascii', 'replace').decode()[:200]}")
    return 1 if failures == len(universe) else 0


if __name__ == "__main__":
    raise SystemExit(main())
