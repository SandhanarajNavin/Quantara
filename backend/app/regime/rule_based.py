import numpy as np
import pandas as pd
from app.regime.base import BaseRegimeClassifier, MarketRegimeType, RegimeResult


class RuleBasedRegimeClassifier(BaseRegimeClassifier):
    """
    Deterministic rule-based regime classifier using EMA alignments, ATR percentiles,
    and ADX/RSI momentum thresholds.
    """

    def __init__(self):
        super().__init__(version="1.0.0-rule-based")

    def classify(self, df: pd.DataFrame, timeframe: str) -> RegimeResult:
        if len(df) < 50:
            return RegimeResult(
                regime=MarketRegimeType.UNKNOWN,
                confidence=0.5,
                timeframe=timeframe,
                classifier_version=self.version,
                metrics={"reason": "insufficient_data", "length": len(df)},
            )

        latest = df.iloc[-1]
        close = latest["close"]
        ema_20 = latest.get("ema_20", close)
        ema_50 = latest.get("ema_50", close)
        ema_200 = latest.get("ema_200", close)
        rsi = latest.get("rsi_14", 50.0)
        atr = latest.get("atr_14", 0.0)

        # Volatility assessment (rolling ATR 50 percentile)
        atr_series = df["atr_14"] if "atr_14" in df else pd.Series([1.0] * len(df))
        atr_pct = atr_series.rolling(50).quantile(0.8).iloc[-1]
        atr_low_pct = atr_series.rolling(50).quantile(0.2).iloc[-1]

        # Breakout / volatility surge
        rel_vol = latest.get("relative_volume", 1.0)
        high_20 = df["high"].iloc[-21:-1].max() if len(df) > 21 else close
        low_20 = df["low"].iloc[-21:-1].min() if len(df) > 21 else close

        if (close > high_20 or close < low_20) and rel_vol > 1.8:
            return RegimeResult(
                regime=MarketRegimeType.BREAKOUT,
                confidence=0.85,
                timeframe=timeframe,
                classifier_version=self.version,
                metrics={"close": close, "rel_vol": rel_vol, "high_20": high_20, "low_20": low_20},
            )

        if atr > atr_pct:
            return RegimeResult(
                regime=MarketRegimeType.HIGH_VOLATILITY,
                confidence=0.8,
                timeframe=timeframe,
                classifier_version=self.version,
                metrics={"atr": atr, "atr_80pct": atr_pct},
            )

        # Trending vs Ranging
        if close > ema_20 > ema_50 and rsi > 52.0:
            return RegimeResult(
                regime=MarketRegimeType.TRENDING_UP,
                confidence=0.85 if ema_50 > ema_200 else 0.70,
                timeframe=timeframe,
                classifier_version=self.version,
                metrics={"ema_20": ema_20, "ema_50": ema_50, "rsi": rsi},
            )
        elif close < ema_20 < ema_50 and rsi < 48.0:
            return RegimeResult(
                regime=MarketRegimeType.TRENDING_DOWN,
                confidence=0.85 if ema_50 < ema_200 else 0.70,
                timeframe=timeframe,
                classifier_version=self.version,
                metrics={"ema_20": ema_20, "ema_50": ema_50, "rsi": rsi},
            )

        if atr < atr_low_pct:
            return RegimeResult(
                regime=MarketRegimeType.LOW_VOLATILITY,
                confidence=0.75,
                timeframe=timeframe,
                classifier_version=self.version,
                metrics={"atr": atr, "atr_20pct": atr_low_pct},
            )

        return RegimeResult(
            regime=MarketRegimeType.RANGING,
            confidence=0.70,
            timeframe=timeframe,
            classifier_version=self.version,
            metrics={"ema_20": ema_20, "rsi": rsi},
        )
