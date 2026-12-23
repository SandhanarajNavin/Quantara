import numpy as np
import pandas as pd


class VolumeFeatures:
    """Vectorized calculation of relative volume, flow, and acceleration."""

    @staticmethod
    def calculate_relative_volume(series: pd.Series, period: int = 20) -> pd.Series:
        vol_ma = series.rolling(window=period).mean()
        return series / (vol_ma + 1e-10)

    @staticmethod
    def calculate_volume_acceleration(series: pd.Series, short_period: int = 5, long_period: int = 20) -> pd.Series:
        short_ma = series.rolling(window=short_period).mean()
        long_ma = series.rolling(window=long_period).mean()
        return (short_ma - long_ma) / (long_ma + 1e-10)

    @staticmethod
    def calculate_buy_sell_imbalance(df: pd.DataFrame) -> pd.Series:
        """
        Estimates aggressive buy vs sell volume based on close position relative to high/low bar.
        Ratio ranges from -1.0 (all selling pressure) to +1.0 (all buying pressure).
        """
        bar_range = df["high"] - df["low"]
        close_pos = (df["close"] - df["low"]) / (bar_range + 1e-10)
        imbalance = (2.0 * close_pos) - 1.0
        return imbalance
