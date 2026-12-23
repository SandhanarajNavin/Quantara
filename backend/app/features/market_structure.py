import numpy as np
import pandas as pd
from typing import Dict


class MarketStructureFeatures:
    """
    Identifies swing highs/lows, breakout conditions, liquidity sweeps,
    and VWAP standard deviation bands.
    """

    @staticmethod
    def detect_swings(df: pd.DataFrame, window: int = 5) -> Dict[str, pd.Series]:
        """
        Detects local swing highs and swing lows using a symmetric rolling window.
        A bar is a swing high if its high is the maximum in [i - window, i + window].
        """
        high = df["high"]
        low = df["low"]
        
        is_swing_high = (
            (high == high.rolling(window=(2 * window + 1), center=True).max())
        ).astype(int)

        is_swing_low = (
            (low == low.rolling(window=(2 * window + 1), center=True).min())
        ).astype(int)

        return {
            "is_swing_high": is_swing_high.fillna(0),
            "is_swing_low": is_swing_low.fillna(0),
        }

    @staticmethod
    def detect_liquidity_sweep(df: pd.DataFrame, lookback: int = 20) -> pd.Series:
        """
        Detects a liquidity sweep:
        1. Price breaches the prior lookback swing high or low.
        2. Candle closes BACK INSIDE the prior range (false breakout/reclaim).
        Returns: +1 for Bullish Sweep (swept low and closed above), -1 for Bearish Sweep (swept high and closed below), 0 otherwise.
        """
        prior_high = df["high"].shift(1).rolling(window=lookback).max()
        prior_low = df["low"].shift(1).rolling(window=lookback).min()

        bullish_sweep = (df["low"] < prior_low) & (df["close"] > prior_low)
        bearish_sweep = (df["high"] > prior_high) & (df["close"] < prior_high)

        sweep_signal = pd.Series(0, index=df.index)
        sweep_signal[bullish_sweep] = 1
        sweep_signal[bearish_sweep] = -1
        return sweep_signal

    @staticmethod
    def calculate_vwap_deviation(df: pd.DataFrame, vwap_series: pd.Series) -> pd.Series:
        """Percentage deviation from VWAP."""
        return (df["close"] - vwap_series) / (vwap_series + 1e-10)
