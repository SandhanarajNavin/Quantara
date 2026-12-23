import asyncio
import logging
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy import select

from app.core.exceptions import MarketDataException
from app.market_data.exchanges.base import BaseExchangeAdapter
from app.market_data.validators import CandleData, MarketDataValidator
from app.models.market import MarketCandle, TradingPair

logger = logging.getLogger(__name__)


class HistoricalDataCollector:
    """
    Ingests historical OHLCV data, supports pagination, prevents duplicate candle insertion,
    and detects missing candle intervals.
    """

    def __init__(self, exchange_adapter: BaseExchangeAdapter):
        self.adapter = exchange_adapter

    async def collect_and_store(
        self,
        session: AsyncSession,
        trading_pair: TradingPair,
        timeframe: str,
        start_time: datetime,
        end_time: Optional[datetime] = None,
        batch_limit: int = 500
    ) -> int:
        """
        Paginates historical candles from `start_time` to `end_time` and upserts them into the database.
        Returns total number of candles inserted/updated.
        """
        current_cursor = start_time
        total_ingested = 0
        end_ts = end_time or datetime.now(timezone.utc)

        while current_cursor < end_ts:
            logger.info(
                f"[HistoricalCollector] Ingesting {trading_pair.symbol} {timeframe} from {current_cursor.isoformat()}"
            )
            candles: List[CandleData] = await self.adapter.fetch_ohlcv(
                symbol=trading_pair.symbol,
                timeframe=timeframe,
                since=current_cursor,
                limit=batch_limit
            )

            if not candles:
                break

            # Filter out candles beyond end_time
            valid_candles = [c for c in candles if c.timestamp <= end_ts]
            if not valid_candles:
                break

            # Check for gaps
            tf_minutes = 1 if timeframe == "1m" else (5 if timeframe == "5m" else (15 if timeframe == "15m" else 60))
            gaps = MarketDataValidator.find_missing_intervals(valid_candles, tf_minutes)
            if gaps:
                logger.warning(f"Detected {len(gaps)} gaps in {trading_pair.symbol} {timeframe} stream.")

            # Batch persist to DB with deduplication
            for c in valid_candles:
                # Upsert query
                stmt = select(MarketCandle).where(
                    MarketCandle.pair_id == trading_pair.id,
                    MarketCandle.timeframe == timeframe,
                    MarketCandle.timestamp == c.timestamp,
                )
                existing = (await session.execute(stmt)).scalar_one_or_none()
                if existing:
                    existing.open = c.open
                    existing.high = c.high
                    existing.low = c.low
                    existing.close = c.close
                    existing.volume = c.volume
                    existing.is_closed = c.is_closed
                else:
                    new_candle = MarketCandle(
                        pair_id=trading_pair.id,
                        timeframe=timeframe,
                        timestamp=c.timestamp,
                        open=c.open,
                        high=c.high,
                        low=c.low,
                        close=c.close,
                        volume=c.volume,
                        is_closed=c.is_closed
                    )
                    session.add(new_candle)

            await session.commit()
            total_ingested += len(valid_candles)

            # Move cursor past the last ingested candle
            last_candle_ts = valid_candles[-1].timestamp
            if last_candle_ts <= current_cursor:
                # Avoid infinite loop on stagnant timestamps
                break
            current_cursor = last_candle_ts

            if len(valid_candles) < batch_limit:
                break

            # Friendly delay to avoid exchange rate limiter penalties
            await asyncio.sleep(0.1)

        logger.info(f"Successfully collected {total_ingested} candles for {trading_pair.symbol} {timeframe}")
        return total_ingested
