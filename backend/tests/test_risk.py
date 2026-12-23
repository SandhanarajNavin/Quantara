import pytest
from datetime import datetime, timezone
from app.risk.limits import RiskLimitsConfig
from app.risk.engine import RiskEngine
from app.signals.schemas import TradeProposal
from app.strategies.base import SignalDirection


@pytest.fixture
def sample_proposal():
    return TradeProposal(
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


def test_risk_validation_approved(sample_proposal):
    engine = RiskEngine()
    result = engine.validate_proposal(
        proposal=sample_proposal,
        account_equity=100000.0,
        open_positions_count=0,
        total_open_exposure_usd=0.0
    )
    assert result.is_approved
    assert result.calculated_quantity > 0
    assert result.risk_dollars <= 1000.0  # bounded by 1% of 100k
    assert result.notional_value_usd <= 25000.0 # bounded by 25% exposure limit


def test_risk_rejection_on_stale_data(sample_proposal):
    engine = RiskEngine()
    # Set market time 300 seconds ahead
    future_time = datetime.fromtimestamp(sample_proposal.signal_timestamp.timestamp() + 300, tz=timezone.utc)
    result = engine.validate_proposal(
        proposal=sample_proposal,
        account_equity=100000.0,
        open_positions_count=0,
        total_open_exposure_usd=0.0,
        current_market_time=future_time
    )
    assert not result.is_approved
    assert "Stale market data" in result.rejection_reason


def test_risk_rejection_on_max_open_positions(sample_proposal):
    engine = RiskEngine()
    result = engine.validate_proposal(
        proposal=sample_proposal,
        account_equity=100000.0,
        open_positions_count=3, # Config max is 3
        total_open_exposure_usd=10000.0
    )
    assert not result.is_approved
    assert "Max open positions" in result.rejection_reason


def test_risk_rejection_on_daily_loss_breach(sample_proposal):
    engine = RiskEngine()
    engine.daily_realized_loss = 3500.0 # 3.5% > 3% max
    result = engine.validate_proposal(
        proposal=sample_proposal,
        account_equity=100000.0,
        open_positions_count=0,
        total_open_exposure_usd=0.0
    )
    assert not result.is_approved
    assert "Daily loss limit" in result.rejection_reason
