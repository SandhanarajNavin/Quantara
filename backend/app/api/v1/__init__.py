from fastapi import APIRouter
from app.api.v1 import (
    market,
    analysis,
    strategies,
    ml,
    agents,
    signals,
    risk,
    paper_trading,
)

api_router = APIRouter()

api_router.include_router(market.router, prefix="/market", tags=["Market Data"])
api_router.include_router(analysis.router, prefix="/analysis", tags=["Feature & Regime Analysis"])
api_router.include_router(strategies.router, prefix="/strategies", tags=["Strategies & Backtesting"])
api_router.include_router(ml.router, prefix="/ml", tags=["Machine Learning"])
api_router.include_router(agents.router, prefix="/agents", tags=["AI Agents"])
api_router.include_router(signals.router, prefix="/signals", tags=["Trading Signals"])
api_router.include_router(risk.router, prefix="/risk", tags=["Risk Management"])
api_router.include_router(paper_trading.router, prefix="/paper", tags=["Paper Trading"])
