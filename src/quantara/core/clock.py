"""Time helpers. All market logic runs in India Standard Time (IST)."""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)


def now_ist() -> datetime:
    """Current time in IST (timezone-aware)."""
    return datetime.now(IST)


def to_ist(value: datetime) -> datetime:
    """Convert an aware datetime to IST. Naive datetimes are rejected on purpose."""
    if value.tzinfo is None:
        raise ValueError("naive datetime: attach a timezone before converting to IST")
    return value.astimezone(IST)


def market_is_closed_for_day(value: datetime) -> bool:
    """True once the cash-market session for `value`'s IST date has ended (after 15:30)."""
    ist = to_ist(value)
    return ist.time() >= MARKET_CLOSE


def today_ist() -> date:
    return now_ist().date()
