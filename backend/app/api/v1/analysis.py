from typing import Any, Dict, List
from fastapi import APIRouter, Query, Body
import pandas as pd

from app.agents.tools import QuantToolbox
from app.features.pipeline import FeaturePipeline
from app.regime.rule_based import RuleBasedRegimeClassifier

router = APIRouter()


def _mock_df(count: int = 60) -> pd.DataFrame:
    rows = []
    base = 65000.0
    for i in range(count):
        rows.append({
            "timestamp": pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=count - i),
            "open": base + (i * 2.0),
            "high": base + (i * 2.0) + 15.0,
            "low": base + (i * 2.0) - 10.0,
            "close": base + (i * 2.0) + 5.0,
            "volume": 30.0 + (i * 0.2),
        })
    return pd.DataFrame(rows)


@router.get("/regime")
async def get_market_regime(
    symbol: str = Query("BTC/USDT"),
    timeframe: str = Query("15m", pattern="^(1m|5m|15m|1h)$")
):
    """Classifies current market regime across requested timeframe."""
    df = _mock_df(60)
    feat_df = FeaturePipeline.compute_single_timeframe_features(df)
    return QuantToolbox.detect_market_regime(feat_df, timeframe)


@router.get("/indicators")
async def get_indicators(symbol: str = Query("BTC/USDT")):
    """Returns technical momentum, trend, and volatility metrics."""
    df = _mock_df(60)
    return QuantToolbox.calculate_indicators(df)


@router.get("/features")
async def get_engineered_features(
    symbol: str = Query("BTC/USDT"),
    timeframe: str = Query("1m")
):
    """Returns the full vector of engineered quantitative features."""
    df = _mock_df(60)
    feat_df = FeaturePipeline.compute_single_timeframe_features(df)
    latest = feat_df.iloc[-1].to_dict()
    # Convert timestamps and NaNs
    clean = {k: (v.isoformat() if isinstance(v, pd.Timestamp) else (0.0 if pd.isna(v) else v)) for k, v in latest.items()}
    return {"symbol": symbol, "timeframe": timeframe, "features": clean}


@router.post("/evaluate")
async def evaluate_market(
    symbol: str = Body(..., embed=True),
    timeframe: str = Body("1m", embed=True)
):
    """Evaluates all 4 quantitative strategies against latest market features."""
    df = _mock_df(60)
    feat_df = FeaturePipeline.compute_single_timeframe_features(df)
    results = {}
    for s in ["vwap_pullback", "liquidity_sweep", "momentum_breakout", "mean_reversion"]:
        results[s] = QuantToolbox.evaluate_strategy(s, symbol, timeframe, feat_df)
    return {"symbol": symbol, "timeframe": timeframe, "evaluations": results}
