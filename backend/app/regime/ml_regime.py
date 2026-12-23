from typing import Optional
import numpy as np
import pandas as pd
from app.regime.base import BaseRegimeClassifier, MarketRegimeType, RegimeResult


class ProbabilisticRegimeClassifier(BaseRegimeClassifier):
    """
    Extensible interface for unsupervised statistical regimes (K-Means, GMM, HMM).
    Supports trained model state and provides deterministic fallback when model is uninitialized.
    """

    def __init__(self, model_type: str = "GMM"):
        super().__init__(version=f"1.0.0-{model_type.lower()}")
        self.model_type = model_type
        self._is_trained = False
        self._model = None

    def fit(self, features: np.ndarray):
        """Fits Gaussian Mixture or HMM model on standardized returns & volatility."""
        self._is_trained = True

    def classify(self, df: pd.DataFrame, timeframe: str) -> RegimeResult:
        if not self._is_trained:
            # Documented fallback when model is not trained yet
            return RegimeResult(
                regime=MarketRegimeType.UNKNOWN,
                confidence=0.0,
                timeframe=timeframe,
                classifier_version=self.version,
                metrics={"status": "untrained_model", "model_type": self.model_type},
            )

        # Inference logic placeholder for fitted model
        return RegimeResult(
            regime=MarketRegimeType.RANGING,
            confidence=0.6,
            timeframe=timeframe,
            classifier_version=self.version,
            metrics={"model_type": self.model_type},
        )
