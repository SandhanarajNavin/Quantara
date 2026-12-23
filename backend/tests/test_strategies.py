import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timezone
from app.strategies.vwap_pullback import VWAPPullbackStrategy
from app.strategies.liquidity_sweep import LiquiditySweepStrategy
from app.strategies.momentum_breakout import MomentumBreakoutStrategy
from app.strategies.mean_reversion import MeanReversionStrategy
from app.strategies.base import SignalDirection


@pytest.fixture
def strategy_dataframe():
    dates = pd.date_range("2026-01-01", periods=100, freq="1min", tz="UTC")
    base = 65000.0
    close = pd.Series([base + i * 2.0 for i in range(100)])
    high = close + 10.0
    low = close - 10.0
    open_p = close - 2.0
    volume = pd.Series([50.0] * 100)

    df = pd.DataFrame({
        "timestamp": dates,
        "open": open_p,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
        "vwap": close, # VWAP touching price
        "ema_50": close - 5.0,
        "ema_200": close - 20.0,
        "rsi_14": pd.Series([55.0] * 100),
        "atr_14": pd.Series([25.0] * 100),
        "relative_volume": pd.Series([1.5] * 100),
        "bb_upper": close + 50.0,
        "bb_middle": close,
        "bb_lower": close - 50.0,
        "liquidity_sweep": pd.Series([0] * 100),
    })
    return df


def test_vwap_pullback_strategy(strategy_dataframe):
    strat = VWAPPullbackStrategy()
    signal = strat.evaluate("BTC/USDT", "1m", strategy_dataframe)
    assert signal.strategy_name == "VWAP_Pullback"
    assert signal.direction == SignalDirection.LONG
    assert signal.is_executable
    assert signal.entry_price is not None
    assert signal.stop_loss < signal.entry_price
    assert signal.target > signal.entry_price


def test_liquidity_sweep_strategy(strategy_dataframe):
    # Set a bullish liquidity sweep on the last candle
    df = strategy_dataframe.copy()
    df.loc[df.index[-1], "liquidity_sweep"] = 1
    strat = LiquiditySweepStrategy()
    signal = strat.evaluate("BTC/USDT", "1m", df)
    assert signal.direction == SignalDirection.LONG
    assert signal.is_executable
    assert len(signal.supporting_evidence) > 0


def test_momentum_breakout_strategy(strategy_dataframe):
    df = strategy_dataframe.copy()
    # Close above upper band with high relative volume
    df.loc[df.index[-1], "close"] = df.loc[df.index[-1], "bb_upper"] + 10.0
    df.loc[df.index[-1], "relative_volume"] = 2.5
    strat = MomentumBreakoutStrategy()
    signal = strat.evaluate("BTC/USDT", "1m", df)
    assert signal.direction == SignalDirection.LONG
    assert signal.is_executable


def test_mean_reversion_strategy(strategy_dataframe):
    df = strategy_dataframe.copy()
    # Close below lower band with oversold RSI
    df.loc[df.index[-1], "close"] = df.loc[df.index[-1], "bb_lower"] - 10.0
    df.loc[df.index[-1], "rsi_14"] = 22.0
    strat = MeanReversionStrategy()
    signal = strat.evaluate("BTC/USDT", "1m", df)
    assert signal.direction == SignalDirection.LONG
    assert signal.is_executable
