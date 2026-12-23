import pytest
from datetime import datetime, timezone
from app.paper_trading.engine import PaperTradingEngine
from app.paper_trading.execution import OrderSide, OrderStatus
from app.signals.schemas import TradeProposal
from app.strategies.base import SignalDirection


def test_paper_trading_execution_and_lifecycle():
    engine = PaperTradingEngine(initial_balance=100000.0, taker_fee_rate=0.0005, slippage_bps=5.0)

    proposal = TradeProposal(
        symbol="BTC/USDT",
        direction=SignalDirection.LONG,
        strategy_name="VWAP_Pullback",
        strategy_version="1.0.0",
        timeframe="1m",
        proposed_entry=65000.0,
        stop_loss=64500.0,
        target=66000.0,
        risk_reward=2.0,
        market_regime="TRENDING_UP",
        signal_timestamp=datetime.now(timezone.utc),
    )

    # 1. Execute Proposal
    order = engine.execute_proposal(proposal, current_market_price=65000.0)
    assert order is not None
    assert order.status == OrderStatus.FILLED
    assert "BTC/USDT" in engine.portfolio.positions
    assert order.fee > 0
    assert order.slippage > 0

    # 2. Mark to Market Repricing
    engine.portfolio.update_market_price("BTC/USDT", 65500.0)
    assert engine.portfolio.positions["BTC/USDT"].unrealized_pnl > 0
    assert engine.portfolio.equity > 100000.0

    # 3. Trigger Take Profit
    closed = engine.check_open_positions({"BTC/USDT": 66100.0})
    assert len(closed) == 1
    assert "BTC/USDT" not in engine.portfolio.positions
    assert engine.portfolio.realized_pnl > 0
    assert engine.portfolio.cash_balance > 100000.0
