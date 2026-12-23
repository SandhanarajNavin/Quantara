import pytest
import numpy as np
import pandas as pd
from app.features.technical import TechnicalFeatures
from app.features.volume import VolumeFeatures
from app.features.market_structure import MarketStructureFeatures
from app.features.pipeline import FeaturePipeline


@pytest.fixture
def sample_ohlcv():
    dates = pd.date_range("2026-01-01", periods=100, freq="1min", tz="UTC")
    # Upward trending series
    close = 60000.0 + np.cumsum(np.random.normal(5, 20, 100))
    high = close + np.random.uniform(5, 30, 100)
    low = close - np.random.uniform(5, 30, 100)
    open_p = close - np.random.uniform(-10, 10, 100)
    volume = np.random.uniform(10, 100, 100)
    
    return pd.DataFrame({
        "timestamp": dates,
        "open": open_p,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume
    })


def test_technical_indicators(sample_ohlcv):
    close = sample_ohlcv["close"]
    ema9 = TechnicalFeatures.calculate_ema(close, 9)
    assert len(ema9) == len(close)
    assert not ema9.isna().all()

    rsi = TechnicalFeatures.calculate_rsi(close, 14)
    assert len(rsi) == len(close)
    assert (rsi.dropna() >= 0).all() and (rsi.dropna() <= 100).all()

    macd = TechnicalFeatures.calculate_macd(close)
    assert "macd" in macd and "macd_signal" in macd and "macd_hist" in macd

    atr = TechnicalFeatures.calculate_atr(sample_ohlcv, 14)
    assert (atr.dropna() > 0).all()

    vwap = TechnicalFeatures.calculate_vwap(sample_ohlcv)
    assert (vwap > 0).all()


def test_volume_features(sample_ohlcv):
    rvol = VolumeFeatures.calculate_relative_volume(sample_ohlcv["volume"], 20)
    assert len(rvol) == len(sample_ohlcv)

    imbalance = VolumeFeatures.calculate_buy_sell_imbalance(sample_ohlcv)
    assert (imbalance >= -1.0).all() and (imbalance <= 1.0).all()


def test_market_structure_and_pipeline(sample_ohlcv):
    swings = MarketStructureFeatures.detect_swings(sample_ohlcv, 5)
    assert "is_swing_high" in swings and "is_swing_low" in swings

    feat_df = FeaturePipeline.compute_single_timeframe_features(sample_ohlcv, "1m")
    assert "1m_ema_20" in feat_df.columns
    assert "1m_rsi_14" in feat_df.columns
    assert "1m_vwap" in feat_df.columns
    assert "1m_relative_volume" in feat_df.columns
