import numpy as np
import pandas as pd
from typing import Dict, Union


class TechnicalFeatures:
    """
    Pure vectorized calculation of technical indicators without external C-library dependencies.
    Ensures identical, deterministic results across all platforms.
    """

    @staticmethod
    def calculate_ema(series: pd.Series, period: int) -> pd.Series:
        return series.ewm(span=period, adjust=False).mean()

    @staticmethod
    def calculate_rsi(series: pd.Series, period: int = 14) -> pd.Series:
        delta = series.diff()
        gain = (delta.where(delta > 0, 0.0)).ewm(alpha=1.0 / period, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1.0 / period, adjust=False).mean()
        rs = gain / (loss + 1e-10)
        return 100.0 - (100.0 / (1.0 + rs))

    @staticmethod
    def calculate_macd(
        series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
    ) -> Dict[str, pd.Series]:
        ema_fast = TechnicalFeatures.calculate_ema(series, fast)
        ema_slow = TechnicalFeatures.calculate_ema(series, slow)
        macd_line = ema_fast - ema_slow
        signal_line = TechnicalFeatures.calculate_ema(macd_line, signal)
        histogram = macd_line - signal_line
        return {
            "macd": macd_line,
            "macd_signal": signal_line,
            "macd_hist": histogram,
        }

    @staticmethod
    def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        high = df["high"]
        low = df["low"]
        close_prev = df["close"].shift(1)
        tr1 = high - low
        tr2 = (high - close_prev).abs()
        tr3 = (low - close_prev).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.ewm(alpha=1.0 / period, adjust=False).mean()

    @staticmethod
    def calculate_bollinger_bands(
        series: pd.Series, period: int = 20, num_std: float = 2.0
    ) -> Dict[str, pd.Series]:
        sma = series.rolling(window=period).mean()
        std = series.rolling(window=period).std()
        upper = sma + (std * num_std)
        lower = sma - (std * num_std)
        return {
            "bb_middle": sma,
            "bb_upper": upper,
            "bb_lower": lower,
        }

    @staticmethod
    def calculate_vwap(df: pd.DataFrame) -> pd.Series:
        """Anchored cumulative volume weighted average price."""
        typical_price = (df["high"] + df["low"] + df["close"]) / 3.0
        tp_volume = typical_price * df["volume"]
        cum_tp_vol = tp_volume.cumsum()
        cum_vol = df["volume"].cumsum()
        return cum_tp_vol / (cum_vol + 1e-10)
