"""Parquet store for intraday bars: data/intraday/<interval>/<symbol>.parquet (gitignored)."""

from __future__ import annotations

from pathlib import Path

import polars as pl

from quantara.core.paths import DATA_DIR
from quantara.intraday.bars import INTRADAY_SCHEMA, validate_intraday


class IntradayStore:
    def __init__(self, root: Path = DATA_DIR / "intraday") -> None:
        self.root = root

    def path(self, interval: str, symbol: str) -> Path:
        return self.root / interval / f"{symbol}.parquet"

    def write(self, interval: str, symbol: str, df: pl.DataFrame) -> Path:
        """Merge new bars into what is stored (new rows win on the same ts) and write."""
        problems = validate_intraday(df)
        if problems:
            raise ValueError(f"refusing to store {symbol} {interval}: {problems}")
        p = self.path(interval, symbol)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            df = pl.concat([pl.read_parquet(p), df]).unique(["symbol", "ts"], keep="last")
        df.cast(INTRADAY_SCHEMA).sort("ts").write_parquet(p)  # type: ignore[arg-type]
        return p

    def read(self, interval: str, symbols: list[str]) -> pl.DataFrame:
        frames = [
            pl.read_parquet(self.path(interval, s))
            for s in symbols
            if self.path(interval, s).exists()
        ]
        if not frames:
            raise FileNotFoundError(f"no {interval} data for {symbols[:3]}...")
        return pl.concat(frames).sort("symbol", "ts")
