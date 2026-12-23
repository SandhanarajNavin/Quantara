from datetime import datetime, timezone
from typing import Dict, List, Optional
from app.market_data.validators import CandleData


TIMEFRAME_MINUTES = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "1h": 60,
}


class CandleBuilder:
    """
    Builds and aggregates real-time higher timeframe candles (5m, 15m, 1h)
    from incoming 1-minute closed candles or tick updates.
    """

    def __init__(self, target_timeframe: str):
        if target_timeframe not in TIMEFRAME_MINUTES:
            raise ValueError(f"Unsupported timeframe: {target_timeframe}. Allowed: {list(TIMEFRAME_MINUTES.keys())}")
        self.target_timeframe = target_timeframe
        self.interval_minutes = TIMEFRAME_MINUTES[target_timeframe]
        self._current_candle: Optional[CandleData] = None
        self._current_bucket_start: Optional[datetime] = None

    def _get_bucket_start(self, dt: datetime) -> datetime:
        """Aligns timestamp to the lower boundary of the timeframe bucket."""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        minute = (dt.minute // self.interval_minutes) * self.interval_minutes
        return dt.replace(minute=minute, second=0, microsecond=0)

    def process_1m_candle(self, candle: CandleData) -> Optional[CandleData]:
        """
        Ingests a 1-minute candle. Returns the completed higher-timeframe candle
        when a boundary is crossed, otherwise updates internal state and returns None.
        """
        bucket_start = self._get_bucket_start(candle.timestamp)

        # First candle initialized
        if self._current_candle is None:
            self._current_bucket_start = bucket_start
            self._current_candle = CandleData(
                timestamp=bucket_start,
                open=candle.open,
                high=candle.high,
                low=candle.low,
                close=candle.close,
                volume=candle.volume,
                is_closed=False
            )
            return None

        # Check if the incoming 1m candle belongs to a new higher-TF bucket
        if bucket_start > self._current_bucket_start:
            completed_candle = self._current_candle
            completed_candle.is_closed = True

            # Start new bucket
            self._current_bucket_start = bucket_start
            self._current_candle = CandleData(
                timestamp=bucket_start,
                open=candle.open,
                high=candle.high,
                low=candle.low,
                close=candle.close,
                volume=candle.volume,
                is_closed=False
            )
            return completed_candle
        else:
            # Update existing higher-TF candle
            self._current_candle.high = max(self._current_candle.high, candle.high)
            self._current_candle.low = min(self._current_candle.low, candle.low)
            self._current_candle.close = candle.close
            self._current_candle.volume += candle.volume
            return None

    def get_in_progress_candle(self) -> Optional[CandleData]:
        """Returns the current incomplete candle snapshot."""
        return self._current_candle
