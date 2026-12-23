import pytest
import numpy as np
import pandas as pd
from app.ml.datasets import TripleBarrierDatasetBuilder
from app.ml.evaluation import ModelEvaluator
from app.ml.inference import ModelInferenceService


@pytest.fixture
def sample_ml_data():
    dates = pd.date_range("2026-01-01", periods=150, freq="1min", tz="UTC")
    base = 65000.0
    close = base + np.cumsum(np.random.normal(0, 10, 150))
    df = pd.DataFrame({
        "timestamp": dates,
        "open": close - 2.0,
        "high": close + 15.0,
        "low": close - 15.0,
        "close": close,
        "volume": np.random.uniform(20, 80, 150),
        "return_1p": np.random.normal(0, 0.001, 150),
        "log_return": np.random.normal(0, 0.001, 150),
        "body_wick_ratio": np.random.uniform(0.1, 0.9, 150),
        "distance_from_high_20": np.random.uniform(-0.01, 0.0, 150),
        "distance_from_low_20": np.random.uniform(0.0, 0.01, 150),
        "rsi_14": np.random.uniform(30, 70, 150),
        "macd": np.random.normal(0, 5, 150),
        "macd_hist": np.random.normal(0, 2, 150),
        "atr_14": np.full(150, 20.0),
        "relative_volume": np.random.uniform(0.5, 2.0, 150),
        "volume_accel": np.random.normal(0, 0.2, 150),
        "buy_sell_imbalance": np.random.uniform(-0.8, 0.8, 150),
        "vwap_deviation": np.random.normal(0, 0.002, 150),
    })
    return df


def test_triple_barrier_labeling(sample_ml_data):
    labeled = TripleBarrierDatasetBuilder.build_labels(sample_ml_data, horizon_bars=10)
    assert "target_label" in labeled.columns
    assert "outcome_label" in labeled.columns
    valid_labels = labeled["target_label"].dropna().unique()
    assert len(valid_labels) > 0


def test_chronological_splits(sample_ml_data):
    labeled = TripleBarrierDatasetBuilder.build_labels(sample_ml_data, horizon_bars=10)
    train, val, test = TripleBarrierDatasetBuilder.create_chronological_splits(labeled, 0.6, 0.2)
    assert len(train) > 0
    assert len(val) > 0
    assert len(test) > 0
    # Chronological ordering check
    assert train["timestamp"].max() <= val["timestamp"].min()
    assert val["timestamp"].max() <= test["timestamp"].min()


def test_untrained_model_inference():
    service = ModelInferenceService(model=None)
    pred = service.predict(pd.Series({}))
    assert not pred.is_trained
    assert pred.calibrated_confidence == 0.0
    assert pred.horizon_expired_prob > 0
