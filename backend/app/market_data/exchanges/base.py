from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, List, Optional
from app.market_data.validators import CandleData


class BaseExchangeAdapter(ABC):
    """
    Abstract exchange interface for public market data operations.
    Enforces unified data structures across Binance, Bybit, Coinbase, etc.
    """

    def __init__(self, exchange_id: str):
        self.exchange_id = exchange_id

    @abstractmethod
    async def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        since: Optional[datetime] = None,
        limit: int = 500
    ) -> List[CandleData]:
        """Fetch historical OHLCV candles."""
        pass

    @abstractmethod
    async def fetch_ticker(self, symbol: str) -> Dict[str, Any]:
        """Fetch real-time ticker information."""
        pass

    @abstractmethod
    async def fetch_orderbook(self, symbol: str, limit: int = 20) -> Dict[str, Any]:
        """Fetch orderbook depth snapshot."""
        pass

    @abstractmethod
    async def fetch_funding_rate(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Fetch current and predicted funding rate for perpetual swaps."""
        pass

    @abstractmethod
    async def fetch_open_interest(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Fetch open interest metrics for perpetual swaps."""
        pass

    @abstractmethod
    async def close(self) -> None:
        """Close client sessions and connection pools."""
        pass
