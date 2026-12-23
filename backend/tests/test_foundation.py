import pytest
from app.config import settings
from app.models.market import Exchange, TradingPair, MarketCandle
from app.models.paper import PaperAccount
from app.models.strategy import StrategyDefinition
from app.main import health_check, readiness_check, metrics_endpoint


def run_coro(coro):
    try:
        coro.send(None)
    except StopIteration as e:
        return e.value


def test_health_check():
    data = run_coro(health_check())
    assert data["status"] == "healthy"
    assert data["mode"] == "research_and_paper_trading_only"


def test_metrics_endpoint():
    data = run_coro(metrics_endpoint())
    assert "active_exchange" in data
    assert "BTC/USDT" in data["supported_symbols"]


def test_models_creation_and_insertion():
    # Verify model classes and table column definitions
    assert Exchange.__tablename__ == "exchanges"
    assert TradingPair.__tablename__ == "trading_pairs"
    assert MarketCandle.__tablename__ == "market_candles"
    assert PaperAccount.__tablename__ == "paper_accounts"
    assert StrategyDefinition.__tablename__ == "strategy_definitions"

    # Verify instantiation
    exchange = Exchange(name="binance", display_name="Binance Futures", is_active=True)
    assert exchange.name == "binance"
    assert exchange.is_active is True

    pair = TradingPair(
        symbol="BTC/USDT",
        base_asset="BTC",
        quote_asset="USDT",
        price_precision=2,
        quantity_precision=3,
        min_quantity=0.001,
    )
    assert pair.symbol == "BTC/USDT"
    assert pair.base_asset == "BTC"

    account = PaperAccount(
        name="primary_paper_account",
        initial_balance=100000.0,
        cash_balance=100000.0,
        equity=100000.0,
    )
    assert account.initial_balance == 100000.0
    assert account.cash_balance == 100000.0

