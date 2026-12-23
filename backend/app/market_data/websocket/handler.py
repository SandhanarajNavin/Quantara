import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from app.market_data.validators import CandleData, MarketDataValidator
from app.market_data.candle_builder import CandleBuilder

logger = logging.getLogger(__name__)


class LiveMarketDataHandler:
    """
    Parses live trade / kline messages from exchange WebSocket streams,
    constructs real-time 1m candles, feeds multi-timeframe builders,
    and publishes completed candles to subscribers.
    """

    def __init__(
        self,
        symbol: str,
        on_candle_closed: Optional[Callable[[str, CandleData], Any]] = None
    ):
        self.symbol = symbol
        self.on_candle_closed = on_candle_closed
        self.builder_5m = CandleBuilder("5m")
        self.builder_15m = CandleBuilder("15m")
        self.builder_1h = CandleBuilder("1h")
        self.last_candle_timestamp: Optional[datetime] = None

    async def handle_binance_kline(self, data: Dict[str, Any]) -> Optional[CandleData]:
        """
        Handles Binance kline stream payload:
        {
          "e": "kline",
          "k": {
             "t": 123400000, "o": "100.0", "h": "105.0", "l": "99.0", "c": "104.0", "v": "10.5",
             "x": true (is_closed)
          }
        }
        """
        k = data.get("k")
        if not k:
            return None

        is_closed = bool(k.get("x", False))
        candle = CandleData(
            timestamp=datetime.fromtimestamp(k["t"] / 1000.0, tz=timezone.utc),
            open=float(k["o"]),
            high=float(k["h"]),
            low=float(k["l"]),
            close=float(k["c"]),
            volume=float(k["v"]),
            is_closed=is_closed
        )

        MarketDataValidator.validate_ohlc_integrity(candle)
        self.last_candle_timestamp = candle.timestamp

        # Only forward and roll up completed 1m candles
        if is_closed:
            if self.on_candle_closed:
                await self.on_candle_closed("1m", candle)

            # Roll up into 5m
            c5 = self.builder_5m.process_1m_candle(candle)
            if c5 and self.on_candle_closed:
                await self.on_candle_closed("5m", c5)

            # Roll up into 15m
            c15 = self.builder_15m.process_1m_candle(candle)
            if c15 and self.on_candle_closed:
                await self.on_candle_closed("15m", c15)

            # Roll up into 1h
            c1h = self.builder_1h.process_1m_candle(candle)
            if c1h and self.on_candle_closed:
                await self.on_candle_closed("1h", c1h)

        return candle
