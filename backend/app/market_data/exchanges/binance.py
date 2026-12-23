import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import ccxt.async_support as ccxt_async

from app.core.exceptions import MarketDataException
from app.market_data.exchanges.base import BaseExchangeAdapter
from app.market_data.validators import CandleData, MarketDataValidator

logger = logging.getLogger(__name__)


class BinanceAdapter(BaseExchangeAdapter):
    """
    CCXT-powered Binance adapter supporting public Spot and USD-M Perpetual endpoints.
    Uses rate limiting, exponential backoff, and strict candle validation.
    """

    def __init__(self, is_testnet: bool = False):
        super().__init__(exchange_id="binance")
        self.client = ccxt_async.binance({
            "enableRateLimit": True,
            "options": {
                "defaultType": "spot",
            }
        })
        if is_testnet:
            self.client.set_sandbox_mode(True)

    async def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        since: Optional[datetime] = None,
        limit: int = 500
    ) -> List[CandleData]:
        since_ms = int(since.timestamp() * 1000) if since else None
        
        # Exponential backoff retry logic
        max_retries = 3
        backoff_sec = 1.0

        for attempt in range(max_retries):
            try:
                raw_candles = await self.client.fetch_ohlcv(
                    symbol=symbol,
                    timeframe=timeframe,
                    since=since_ms,
                    limit=limit
                )
                
                results: List[CandleData] = []
                for c in raw_candles:
                    candle = CandleData(
                        timestamp=datetime.fromtimestamp(c[0] / 1000.0, tz=timezone.utc),
                        open=float(c[1]),
                        high=float(c[2]),
                        low=float(c[3]),
                        close=float(c[4]),
                        volume=float(c[5]),
                        is_closed=True,
                    )
                    MarketDataValidator.validate_ohlc_integrity(candle)
                    results.append(candle)
                return results

            except Exception as e:
                logger.warning(
                    f"[BinanceAdapter] OHLCV fetch attempt {attempt + 1}/{max_retries} failed for {symbol}: {e}"
                )
                if attempt == max_retries - 1:
                    raise MarketDataException(f"Failed to fetch OHLCV from Binance after {max_retries} retries: {e}")
                await asyncio.sleep(backoff_sec)
                backoff_sec *= 2.0

        return []

    async def fetch_ticker(self, symbol: str) -> Dict[str, Any]:
        try:
            ticker = await self.client.fetch_ticker(symbol)
            return {
                "symbol": symbol,
                "bid": float(ticker.get("bid") or 0.0),
                "ask": float(ticker.get("ask") or 0.0),
                "last": float(ticker.get("last") or 0.0),
                "volume": float(ticker.get("baseVolume") or 0.0),
                "timestamp": datetime.fromtimestamp(ticker["timestamp"] / 1000.0, tz=timezone.utc) if ticker.get("timestamp") else datetime.now(timezone.utc),
            }
        except Exception as e:
            raise MarketDataException(f"Failed to fetch ticker for {symbol}: {e}")

    async def fetch_orderbook(self, symbol: str, limit: int = 20) -> Dict[str, Any]:
        try:
            ob = await self.client.fetch_order_book(symbol, limit=limit)
            best_bid = float(ob["bids"][0][0]) if ob["bids"] else 0.0
            best_ask = float(ob["asks"][0][0]) if ob["asks"] else 0.0
            return {
                "symbol": symbol,
                "best_bid": best_bid,
                "best_ask": best_ask,
                "spread": max(0.0, best_ask - best_bid),
                "bids": [[float(p), float(s)] for p, s in ob["bids"][:limit]],
                "asks": [[float(p), float(s)] for p, s in ob["asks"][:limit]],
                "timestamp": datetime.fromtimestamp(ob["timestamp"] / 1000.0, tz=timezone.utc) if ob.get("timestamp") else datetime.now(timezone.utc),
            }
        except Exception as e:
            raise MarketDataException(f"Failed to fetch orderbook for {symbol}: {e}")

    async def fetch_funding_rate(self, symbol: str) -> Optional[Dict[str, Any]]:
        try:
            fr = await self.client.fetch_funding_rate(symbol)
            return {
                "symbol": symbol,
                "funding_rate": float(fr.get("fundingRate") or 0.0),
                "predicted_rate": float(fr.get("nextFundingRate") or 0.0) if fr.get("nextFundingRate") else None,
                "timestamp": datetime.now(timezone.utc),
            }
        except Exception as e:
            logger.debug(f"Funding rate not available for {symbol}: {e}")
            return None

    async def fetch_open_interest(self, symbol: str) -> Optional[Dict[str, Any]]:
        try:
            oi = await self.client.fetch_open_interest(symbol)
            return {
                "symbol": symbol,
                "open_interest": float(oi.get("openInterestAmount") or 0.0),
                "open_interest_usd": float(oi.get("openInterestValue") or 0.0),
                "timestamp": datetime.now(timezone.utc),
            }
        except Exception as e:
            logger.debug(f"Open interest not available for {symbol}: {e}")
            return None

    async def close(self) -> None:
        await self.client.close()
