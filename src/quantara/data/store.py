"""Parquet storage with DuckDB for querying.

Layout (all under data/, which is gitignored):
    raw/yahoo/<symbol>.parquet    exactly what the source returned
    clean/ohlcv/<symbol>.parquet  validated table that features and backtests read

DuckDB holds no data of its own here. It is a query engine over the Parquet files.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import polars as pl

from quantara.core.paths import DATA_DIR


def _file_name(symbol: str) -> str:
    return symbol.replace("/", "_") + ".parquet"


class DataStore:
    def __init__(self, root: Path = DATA_DIR) -> None:
        self.root = root
        self.raw_dir = root / "raw" / "yahoo"
        self.clean_dir = root / "clean" / "ohlcv"

    # ---- writes ----
    def write_raw(self, symbol: str, df: pl.DataFrame) -> Path:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        path = self.raw_dir / _file_name(symbol)
        df.write_parquet(path)
        return path

    def write_clean(self, symbol: str, df: pl.DataFrame) -> Path:
        self.clean_dir.mkdir(parents=True, exist_ok=True)
        path = self.clean_dir / _file_name(symbol)
        df.sort("date").write_parquet(path)
        return path

    # ---- reads ----
    def clean_path(self, symbol: str) -> Path:
        return self.clean_dir / _file_name(symbol)

    def has_clean(self, symbol: str) -> bool:
        return self.clean_path(symbol).exists()

    def read_clean(self, symbol: str) -> pl.DataFrame:
        path = self.clean_path(symbol)
        if not path.exists():
            raise FileNotFoundError(f"no clean data for {symbol} at {path}")
        return pl.read_parquet(path)

    def symbols(self) -> list[str]:
        if not self.clean_dir.exists():
            return []
        return sorted(p.stem for p in self.clean_dir.glob("*.parquet"))

    # ---- DuckDB ----
    def connect(self) -> duckdb.DuckDBPyConnection:
        """In-memory DuckDB connection with an `ohlcv` view over all clean Parquet files."""
        con = duckdb.connect()
        if self.clean_dir.exists() and any(self.clean_dir.glob("*.parquet")):
            glob = (self.clean_dir / "*.parquet").as_posix()
            con.execute(f"CREATE VIEW ohlcv AS SELECT * FROM read_parquet('{glob}')")
        return con

    def read_ohlcv(
        self,
        symbols: list[str] | None = None,
        start: date | None = None,
        end: date | None = None,
    ) -> pl.DataFrame:
        con = self.connect()
        try:
            clauses: list[str] = []
            params: list[object] = []
            if symbols:
                clauses.append(f"symbol IN ({', '.join('?' for _ in symbols)})")
                params.extend(symbols)
            if start:
                clauses.append("date >= ?")
                params.append(start)
            if end:
                clauses.append("date <= ?")
                params.append(end)
            where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
            table = con.sql(
                f"SELECT * FROM ohlcv{where} ORDER BY symbol, date", params=params
            ).to_arrow_table()
            return pl.DataFrame(pl.from_arrow(table))
        finally:
            con.close()
