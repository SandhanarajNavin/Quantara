import logging
from typing import Dict, List, Optional
import numpy as np
import pandas as pd

from app.features.technical import TechnicalFeatures
from app.features.volume import VolumeFeatures
from app.features.market_structure import MarketStructureFeatures

logger = logging.getLogger(__name__)


class FeaturePipeline:
    """
    Extracts complete feature sets for single and multiple timeframes.
    Enforces strict point-in-time candle alignment to eliminate future-data leakage.
    """

    @classmethod
    def compute_single_timeframe_features(cls, df: pd.DataFrame, timeframe_prefix: str = "") -> pd.DataFrame:
        """
        Computes all technical, volume, and structure features on an OHLCV DataFrame.
        Columns required: ['timestamp', 'open', 'high', 'low', 'close', 'volume']
        """
        df = df.copy()
        if not df.index.is_monotonic_increasing:
            df = df.sort_values("timestamp").reset_index(drop=True)

        # 1. Price Returns & Momentum
        df["return_1p"] = df["close"].pct_change(1).fillna(0.0)
        df["log_return"] = np.log(df["close"] / df["close"].shift(1)).fillna(0.0)
        
        # Candle Geometry
        bar_range = (df["high"] - df["low"]).replace(0.0, 1e-10)
        body = (df["close"] - df["open"]).abs()
        df["body_wick_ratio"] = (body / bar_range).fillna(0.0)

        # High/Low Distance
        rolling_high_20 = df["high"].rolling(20).max()
        rolling_low_20 = df["low"].rolling(20).min()
        df["distance_from_high_20"] = (df["close"] - rolling_high_20) / rolling_high_20
        df["distance_from_low_20"] = (df["close"] - rolling_low_20) / rolling_low_20

        # 2. Technical Indicators
        df["ema_9"] = TechnicalFeatures.calculate_ema(df["close"], 9)
        df["ema_20"] = TechnicalFeatures.calculate_ema(df["close"], 20)
        df["ema_50"] = TechnicalFeatures.calculate_ema(df["close"], 50)
        df["ema_200"] = TechnicalFeatures.calculate_ema(df["close"], 200)
        df["rsi_14"] = TechnicalFeatures.calculate_rsi(df["close"], 14)

        macd_dict = TechnicalFeatures.calculate_macd(df["close"])
        df["macd"] = macd_dict["macd"]
        df["macd_signal"] = macd_dict["macd_signal"]
        df["macd_hist"] = macd_dict["macd_hist"]

        df["atr_14"] = TechnicalFeatures.calculate_atr(df, 14)

        bb_dict = TechnicalFeatures.calculate_bollinger_bands(df["close"], 20, 2.0)
        df["bb_middle"] = bb_dict["bb_middle"]
        df["bb_upper"] = bb_dict["bb_upper"]
        df["bb_lower"] = bb_dict["bb_lower"]

        df["vwap"] = TechnicalFeatures.calculate_vwap(df)

        # 3. Volume Features
        df["relative_volume"] = VolumeFeatures.calculate_relative_volume(df["volume"], 20)
        df["volume_accel"] = VolumeFeatures.calculate_volume_acceleration(df["volume"])
        df["buy_sell_imbalance"] = VolumeFeatures.calculate_buy_sell_imbalance(df)

        # 4. Market Structure Features
        swings = MarketStructureFeatures.detect_swings(df, 5)
        df["is_swing_high"] = swings["is_swing_high"]
        df["is_swing_low"] = swings["is_swing_low"]
        df["liquidity_sweep"] = MarketStructureFeatures.detect_liquidity_sweep(df, 20)
        df["vwap_deviation"] = MarketStructureFeatures.calculate_vwap_deviation(df, df["vwap"])

        # Add prefix if specified
        if timeframe_prefix:
            rename_map = {col: f"{timeframe_prefix}_{col}" for col in df.columns if col != "timestamp"}
            df = df.rename(columns=rename_map)

        return df

    @classmethod
    def align_multi_timeframe_features(
        cls,
        df_1m: pd.DataFrame,
        higher_dfs: Dict[str, pd.DataFrame]  # {"5m": df_5m, "15m": df_15m, "1h": df_1h}
    ) -> pd.DataFrame:
        """
        Merges higher timeframe features onto 1-minute base data.
        CRITICAL: Higher-TF candle closed at time T is shifted by 1 bar or aligned with merge_asof
        direction='backward' ensuring only past completed candles are accessible at minute T (zero look-ahead bias).
        """
        base = cls.compute_single_timeframe_features(df_1m, "1m").sort_values("timestamp")

        for tf, h_df in higher_dfs.items():
            if h_df.empty:
                continue
            h_features = cls.compute_single_timeframe_features(h_df, tf).sort_values("timestamp")
            
            # Use backward merge_asof so a 1m candle at 10:05:00 matches the 5m candle that closed at 10:05:00 or earlier
            base = pd.merge_asof(
                base,
                h_features,
                on="timestamp",
                direction="backward"
            )

        return base
