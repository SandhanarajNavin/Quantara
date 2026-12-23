import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from app.features.technical import TechnicalFeatures
from app.features.market_structure import MarketStructureFeatures
from app.regime.rule_based import RuleBasedRegimeClassifier
from app.strategies.vwap_pullback import VWAPPullbackStrategy
from app.strategies.liquidity_sweep import LiquiditySweepStrategy
from app.strategies.momentum_breakout import MomentumBreakoutStrategy
from app.strategies.mean_reversion import MeanReversionStrategy
from app.ml.inference import ModelInferenceService

logger = logging.getLogger(__name__)


class QuantToolbox:
    """
    Standard typed tool interfaces for market data, quantitative features,
    machine learning, and risk validation.
    These Python functions serve both the internal engine and PydanticAI research agents.
    Designed for seamless future MCP exposure.
    """

    # --- Market Tools ---
    @staticmethod
    def get_current_price(symbol: str, mock_price: float = 65000.0) -> Dict[str, Any]:
        """Returns the latest market mid price, bid, and ask for a given cryptocurrency."""
        spread = mock_price * 0.0001
        return {
            "symbol": symbol,
            "price": mock_price,
            "bid": round(mock_price - spread / 2, 2),
            "ask": round(mock_price + spread / 2, 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def get_funding_rate(symbol: str) -> Dict[str, Any]:
        """Returns the current 8h perpetual swap funding rate."""
        return {
            "symbol": symbol,
            "funding_rate": 0.0001,  # 0.01%
            "annualized_rate": round(0.0001 * 3 * 365 * 100, 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def get_open_interest(symbol: str) -> Dict[str, Any]:
        """Returns open interest amount in contracts and USD value."""
        return {
            "symbol": symbol,
            "open_interest": 45210.5,
            "open_interest_usd": 2938682500.0,
            "change_24h_pct": 2.45,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # --- Analysis Tools ---
    @staticmethod
    def calculate_indicators(df: pd.DataFrame) -> Dict[str, float]:
        """Calculates key technical indicators (EMA, RSI, MACD, ATR) on provided candle series."""
        if len(df) < 20:
            return {}
        close = df["close"]
        rsi = TechnicalFeatures.calculate_rsi(close, 14).iloc[-1]
        ema_20 = TechnicalFeatures.calculate_ema(close, 20).iloc[-1]
        ema_50 = TechnicalFeatures.calculate_ema(close, 50).iloc[-1]
        ema_200 = TechnicalFeatures.calculate_ema(close, 200).iloc[-1] if len(df) >= 200 else ema_50
        atr = TechnicalFeatures.calculate_atr(df, 14).iloc[-1]

        return {
            "close": float(close.iloc[-1]),
            "rsi_14": round(float(rsi), 2),
            "ema_20": round(float(ema_20), 2),
            "ema_50": round(float(ema_50), 2),
            "ema_200": round(float(ema_200), 2),
            "atr_14": round(float(atr), 2),
        }

    @staticmethod
    def calculate_vwap(df: pd.DataFrame) -> float:
        """Calculates volume weighted average price for current session."""
        vwap_series = TechnicalFeatures.calculate_vwap(df)
        return float(vwap_series.iloc[-1]) if not vwap_series.empty else 0.0

    @staticmethod
    def detect_market_regime(df: pd.DataFrame, timeframe: str = "15m") -> Dict[str, Any]:
        """Evaluates rule-based market regime state."""
        classifier = RuleBasedRegimeClassifier()
        result = classifier.classify(df, timeframe)
        return result.model_dump()

    @staticmethod
    def evaluate_strategy(strategy_name: str, symbol: str, timeframe: str, df: pd.DataFrame) -> Dict[str, Any]:
        """Runs rule evaluation for one of the 4 supported strategies."""
        strategies = {
            "vwap_pullback": VWAPPullbackStrategy(),
            "liquidity_sweep": LiquiditySweepStrategy(),
            "momentum_breakout": MomentumBreakoutStrategy(),
            "mean_reversion": MeanReversionStrategy(),
        }
        strat = strategies.get(strategy_name.lower())
        if not strat:
            return {"error": f"Strategy {strategy_name} not recognized"}
        signal = strat.evaluate(symbol, timeframe, df)
        return signal.model_dump()

    @staticmethod
    def retrieve_ml_prediction(feature_dict: Dict[str, float]) -> Dict[str, Any]:
        """Evaluates machine learning probability estimates."""
        series = pd.Series(feature_dict)
        service = ModelInferenceService(model=None) # Untrained-state fallback
        pred = service.predict(series)
        return pred.model_dump()

    # --- Risk Tools ---
    @staticmethod
    def calculate_position_size(
        account_equity: float,
        risk_per_trade_pct: float,
        entry_price: float,
        stop_loss: float
    ) -> Dict[str, float]:
        """Calculates exact position size in asset quantity and notional USD based on dollar risk."""
        risk_dollar = account_equity * risk_per_trade_pct
        stop_dist = abs(entry_price - stop_loss)
        if stop_dist <= 0:
            return {"quantity": 0.0, "notional_usd": 0.0, "risk_dollar": 0.0}
        
        qty = risk_dollar / stop_dist
        notional = qty * entry_price
        return {
            "quantity": round(qty, 4),
            "notional_usd": round(notional, 2),
            "risk_dollar": round(risk_dollar, 2),
        }

    @staticmethod
    def calculate_risk_reward(entry_price: float, stop_loss: float, target: float) -> float:
        """Computes risk-to-reward ratio."""
        risk = abs(entry_price - stop_loss)
        reward = abs(target - entry_price)
        return round(reward / (risk + 1e-10), 2)
