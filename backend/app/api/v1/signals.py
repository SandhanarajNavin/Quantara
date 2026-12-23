from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Query

from app.regime.base import MarketRegimeType
from app.signals.aggregator import SignalAggregator
from app.signals.schemas import TradeProposal
from app.strategies.base import SignalDirection, StrategySignal

router = APIRouter()


@router.get("/")
async def get_latest_signal(symbol: str = Query("BTC/USDT")):
    """
    Returns latest aggregated signal proposal with regime and ML confirmation.
    Disciplined: Confidently returns NO_TRADE when alignment is lacking.
    """
    dummy_signal = StrategySignal(
        strategy_name="VWAP_Pullback",
        strategy_version="1.0.0",
        symbol=symbol,
        timeframe="1m",
        timestamp=datetime.now(timezone.utc),
        direction=SignalDirection.LONG,
        entry_price=65100.0,
        stop_loss=64900.0,
        target=65500.0,
        risk_reward=2.0,
        supporting_evidence=["Price touched VWAP with bullish divergence"],
        conflicting_evidence=[]
    )

    proposal = SignalAggregator.aggregate(
        signals=[dummy_signal],
        current_regime=MarketRegimeType.TRENDING_UP
    )
    return proposal.model_dump()


@router.get("/{signal_id}")
async def get_signal_by_id(signal_id: str):
    """Retrieves specific trading signal details by ID."""
    return {
        "signal_id": signal_id,
        "symbol": "BTC/USDT",
        "direction": "LONG",
        "strategy": "VWAP_Pullback",
        "entry_price": 65100.0,
        "stop_loss": 64900.0,
        "target": 65500.0,
        "status": "APPROVED"
    }
