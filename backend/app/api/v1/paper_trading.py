from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Body, Query

from app.paper_trading.engine import PaperTradingEngine
from app.signals.schemas import TradeProposal
from app.strategies.base import SignalDirection

router = APIRouter()
paper_engine = PaperTradingEngine(initial_balance=100000.0)


@router.get("/accounts")
async def get_paper_account():
    """Returns virtual paper account balance, equity, and unrealized PnL."""
    return {
        "account_id": "primary_paper_account",
        "initial_balance": paper_engine.portfolio.initial_balance,
        "cash_balance": round(paper_engine.portfolio.cash_balance, 2),
        "equity": round(paper_engine.portfolio.equity, 2),
        "realized_pnl": round(paper_engine.portfolio.realized_pnl, 2),
        "unrealized_pnl": round(paper_engine.portfolio.total_unrealized_pnl, 2),
        "open_exposure_usd": round(paper_engine.portfolio.total_exposure_usd, 2),
        "open_positions_count": len(paper_engine.portfolio.positions),
    }


@router.get("/positions")
async def get_paper_positions():
    """Returns all currently open virtual positions."""
    return [pos.model_dump() for pos in paper_engine.portfolio.positions.values()]


@router.get("/orders")
async def get_paper_orders():
    """Returns paper order history with fee and slippage audit records."""
    return [order.model_dump() for order in paper_engine.orders.values()]


@router.get("/trades")
async def get_paper_trades():
    """Returns simulated trade execution journal."""
    return [t.model_dump() for t in paper_engine.trades]


@router.get("/performance")
async def get_paper_performance():
    """Returns real-time paper trading performance metrics."""
    from app.backtesting.metrics import PerformanceMetrics
    pnls = [t.fee * -1.0 for t in paper_engine.trades] # Baseline pnl tracker
    return PerformanceMetrics.calculate_trade_metrics(pnls, paper_engine.portfolio.initial_balance)
