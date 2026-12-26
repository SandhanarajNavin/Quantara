"""Point-in-time NIFTY 50 membership, reconstructed from the replacement history.

Start from the current constituents and undo each replacement going backwards in time. Every
undo is checked: the stock being re-instated must not already be a member, and the stock being
removed must be one. A missing or misdated row breaks that chain and raises, instead of
silently producing a wrong universe.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import yaml

from quantara.core.paths import CONFIG_DIR


@dataclass(frozen=True)
class Replacement:
    date: date  # first day `incoming` is in the index
    outgoing: str
    incoming: str


@dataclass(frozen=True)
class MembershipSpell:
    symbol: str
    valid_from: date | None  # None = member since before the history starts
    valid_to: date | None  # inclusive last day; None = still a member


def _load_raw(path: Path | None) -> dict:
    path = path or CONFIG_DIR / "universe" / "nifty50_changes.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_changes(path: Path | None = None) -> list[Replacement]:
    raw = _load_raw(path)
    changes = [
        Replacement(date=c["date"], outgoing=c["out"], incoming=c["in"]) for c in raw["changes"]
    ]
    return sorted(changes, key=lambda c: c.date)


def load_current(path: Path | None = None) -> set[str]:
    current = set(_load_raw(path)["current"])
    if len(current) != 50:
        raise ValueError(f"expected 50 current constituents, found {len(current)}")
    return current


def load_spells(path: Path | None = None) -> list[MembershipSpell]:
    return build_spells(load_current(path), load_changes(path))


def build_spells(current: set[str], changes: list[Replacement]) -> list[MembershipSpell]:
    """Membership spells (symbol, valid_from, valid_to) implied by the changes."""
    members = set(current)
    open_to: dict[str, date | None] = {s: None for s in members}  # end date of current spell
    spells: list[MembershipSpell] = []
    for ch in sorted(changes, key=lambda c: c.date, reverse=True):
        if ch.incoming not in members:
            raise ValueError(f"{ch.date}: {ch.incoming} was added but is not a member afterwards")
        if ch.outgoing in members:
            raise ValueError(f"{ch.date}: {ch.outgoing} was removed but is a member afterwards")
        # undo: the incoming stock's spell starts on ch.date; the outgoing one ended the day before
        spells.append(MembershipSpell(ch.incoming, ch.date, open_to.pop(ch.incoming)))
        members.remove(ch.incoming)
        members.add(ch.outgoing)
        open_to[ch.outgoing] = ch.date - timedelta(days=1)
    spells.extend(MembershipSpell(s, None, end) for s, end in open_to.items())
    return sorted(spells, key=lambda s: (s.symbol, s.valid_from or date.min))


def members_on(spells: list[MembershipSpell], day: date) -> set[str]:
    return {
        s.symbol
        for s in spells
        if (s.valid_from is None or s.valid_from <= day)
        and (s.valid_to is None or day <= s.valid_to)
    }


def all_symbols(spells: list[MembershipSpell], since: date | None = None) -> set[str]:
    """Every symbol that was a member at any time on or after `since`."""
    return {s.symbol for s in spells if since is None or s.valid_to is None or s.valid_to >= since}


def spells_frame(spells: list[MembershipSpell]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "symbol": [s.symbol for s in spells],
            "valid_from": [s.valid_from for s in spells],
            "valid_to": [s.valid_to for s in spells],
        },
        schema={"symbol": pl.String, "valid_from": pl.Date, "valid_to": pl.Date},
    )


def point_in_time(df: pl.DataFrame, spells: list[MembershipSpell]) -> pl.DataFrame:
    """Keep only rows (date, symbol) where the symbol was in the index on that date."""
    sp = spells_frame(spells)
    return (
        df.join(sp, on="symbol", how="inner")
        .filter(
            (pl.col("valid_from").is_null() | (pl.col("date") >= pl.col("valid_from")))
            & (pl.col("valid_to").is_null() | (pl.col("date") <= pl.col("valid_to")))
        )
        .drop("valid_from", "valid_to")
        .unique(["date", "symbol"], keep="first", maintain_order=True)
    )


def current_members_only(
    df: pl.DataFrame, spells: list[MembershipSpell], day: date
) -> pl.DataFrame:
    """The biased alternative: today's constituents applied to every past date."""
    return df.filter(pl.col("symbol").is_in(sorted(members_on(spells, day))))
