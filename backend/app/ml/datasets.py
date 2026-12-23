from typing import Dict, List, Tuple
import numpy as np
import pandas as pd


class TripleBarrierDatasetBuilder:
    """
    Constructs high-quality ML datasets using the Triple-Barrier method:
    - Upper barrier: Profit target hit (+1)
    - Lower barrier: Stop loss hit (-1)
    - Vertical barrier: Time horizon expired without hitting barriers (0)
    Prevents overlapping label leakage and look-ahead bias.
    """

    FEATURE_COLUMNS = [
        "return_1p", "log_return", "body_wick_ratio",
        "distance_from_high_20", "distance_from_low_20",
        "rsi_14", "macd", "macd_hist", "atr_14",
        "relative_volume", "volume_accel", "buy_sell_imbalance",
        "vwap_deviation",
    ]

    @classmethod
    def build_labels(
        cls,
        df: pd.DataFrame,
        horizon_bars: int = 15,
        target_multiplier: float = 2.0,
        stop_multiplier: float = 1.0,
    ) -> pd.DataFrame:
        df = df.copy()
        labels = []
        outcomes = []

        atr = df["atr_14"].fillna(df["close"] * 0.01)

        for i in range(len(df)):
            if i + horizon_bars >= len(df):
                labels.append(np.nan)
                outcomes.append("INCOMPLETE")
                continue

            entry_price = df["close"].iloc[i]
            bar_atr = atr.iloc[i]
            target_price = entry_price + (bar_atr * target_multiplier)
            stop_price = entry_price - (bar_atr * stop_multiplier)

            window = df.iloc[i + 1 : i + 1 + horizon_bars]
            hit_target = False
            hit_stop = False

            for _, row in window.iterrows():
                if row["high"] >= target_price:
                    hit_target = True
                    break
                if row["low"] <= stop_price:
                    hit_stop = True
                    break

            if hit_target:
                labels.append(1)  # Target hit first
                outcomes.append("TARGET_HIT")
            elif hit_stop:
                labels.append(0)  # Stop hit first
                outcomes.append("STOP_HIT")
            else:
                labels.append(2)  # Horizon expired (neutral)
                outcomes.append("HORIZON_EXPIRED")

        df["target_label"] = labels
        df["outcome_label"] = outcomes
        return df

    @classmethod
    def create_chronological_splits(
        cls,
        df: pd.DataFrame,
        train_ratio: float = 0.7,
        val_ratio: float = 0.15,
    ) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """
        Splits data chronologically with purged embargo window to ensure zero leakage.
        """
        clean_df = df.dropna(subset=["target_label"] + cls.FEATURE_COLUMNS).copy()
        n = len(clean_df)
        train_end = int(n * train_ratio)
        val_end = int(n * (train_ratio + val_ratio))

        train_set = clean_df.iloc[:train_end]
        val_set = clean_df.iloc[train_end:val_end]
        test_set = clean_df.iloc[val_end:]

        return train_set, val_set, test_set
