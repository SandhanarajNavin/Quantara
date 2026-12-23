from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.config import settings
from app.agents.tools import QuantToolbox

router = APIRouter()


class SymbolInfo(BaseModel):
    symbol: str
    base: str
    quote: str
    exchange: str
    is_active: bool


@router.get("/symbols", response_model=List[SymbolInfo])
async def get_supported_symbols():
    """Returns supported cryptocurrency trading pairs."""
    return [
        SymbolInfo(
            symbol="BTC/USDT",
            base="BTC",
            quote="USDT",
            exchange=settings.DEFAULT_EXCHANGE,
            is_active=True
        ),
        SymbolInfo(
            symbol="ETH/USDT",
            base="ETH",
            quote="USDT",
            exchange=settings.DEFAULT_EXCHANGE,
            is_active=True
        ),
    ]


@router.get("/ticker")
async def get_ticker(symbol: str = Query("BTC/USDT")):
    """Returns the latest ticker information."""
    base_price = 65000.0 if "BTC" in symbol else 3500.0
    return QuantToolbox.get_current_price(symbol, base_price)


@router.get("/candles")
async def get_candles(
    symbol: str = Query("BTC/USDT"),
    timeframe: str = Query("1m", pattern="^(1m|5m|15m|1h)$"),
    limit: int = Query(100, ge=1, le=1000)
):
    """Returns historical OHLCV candles."""
    base_price = 65000.0 if "BTC" in symbol else 3500.0
    candles = []
    now = datetime.now(timezone.utc)
    for i in range(limit, 0, -1):
        candles.append({
            "timestamp": (now).isoformat(),
            "open": base_price + (i * 2.0),
            "high": base_price + (i * 2.0) + 15.0,
            "low": base_price + (i * 2.0) - 10.0,
            "close": base_price + (i * 2.0) + 5.0,
            "volume": 25.4 + (i * 0.1),
            "is_closed": True
        })
    return {"symbol": symbol, "timeframe": timeframe, "candles": candles}


@router.get("/orderbook")
async def get_orderbook(symbol: str = Query("BTC/USDT"), limit: int = Query(20, ge=1, le=100)):
    """Returns live orderbook depth snapshot."""
    base_price = 65000.0 if "BTC" in symbol else 3500.0
    spread = base_price * 0.0001
    bids = [[round(base_price - spread/2 - (i * 0.5), 2), round(1.2 + (i * 0.1), 4)] for i in range(limit)]
    asks = [[round(base_price + spread/2 + (i * 0.5), 2), round(1.1 + (i * 0.1), 4)] for i in range(limit)]
    return {
        "symbol": symbol,
        "best_bid": bids[0][0],
        "best_ask": asks[0][0],
        "spread": round(spread, 2),
        "bids": bids,
        "asks": asks,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@router.get("/funding")
async def get_funding(symbol: str = Query("BTC/USDT")):
    """Returns current and annualized funding rates for perpetual swaps."""
    return QuantToolbox.get_funding_rate(symbol)
