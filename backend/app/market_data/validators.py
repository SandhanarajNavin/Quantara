from datetime import datetime, timezone
from typing import List, Tuple
from pydantic import BaseModel, Field

from app.core.exceptions import MarketDataException, StaleDataException


class CandleData(BaseModel):
    timestamp: datetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(ge=0)
    is_closed: bool = True

    @property
    def is_valid_ohlc(self) -> bool:
        return (
            self.high >= self.low
            and self.high >= self.open
            and self.high >= self.close
            and self.low <= self.open
            and self.low <= self.close
        )


class MarketDataValidator:
    """Validates candle timestamps, gaps, duplicates, and price integrity."""

    @staticmethod
    def validate_ohlc_integrity(candle: CandleData) -> None:
        if not candle.is_valid_ohlc:
            raise MarketDataException(
                f"Invalid OHLC integrity at {candle.timestamp}: O={candle.open}, H={candle.high}, L={candle.low}, C={candle.close}"
            )

    @staticmethod
    def check_freshness(candle_ts: datetime, max_delay_seconds: int = 300) -> None:
        now = datetime.now(timezone.utc)
        if candle_ts.tzinfo is None:
            candle_ts = candle_ts.replace(tzinfo=timezone.utc)
        diff = (now - candle_ts).total_seconds()
        if diff > max_delay_seconds:
            raise StaleDataException(
                f"Market data timestamp {candle_ts.isoformat()} is stale by {diff:.1f}s (max allowed: {max_delay_seconds}s)"
            )

    @staticmethod
    def find_missing_intervals(
        candles: List[CandleData],
        timeframe_minutes: int
    ) -> List[Tuple[datetime, datetime]]:
        """Identifies timestamp gaps between consecutive candles in an ordered sequence."""
        if len(candles) < 2:
            return []
        
        gaps: List[Tuple[datetime, datetime]] = []
        expected_delta_sec = timeframe_minutes * 60

        for i in range(1, len(candles)):
            prev_ts = candles[i - 1].timestamp
            curr_ts = candles[i].timestamp
            delta = (curr_ts - prev_ts).total_seconds()
            if delta > expected_delta_sec * 1.5:
                gaps.append((prev_ts, curr_ts))
        return gaps
