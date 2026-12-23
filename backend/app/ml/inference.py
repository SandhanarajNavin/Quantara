from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.ml.datasets import TripleBarrierDatasetBuilder


class PredictionResult(BaseModel):
    model_name: str
    model_version: str
    target_hit_prob: float
    stop_hit_prob: float
    horizon_expired_prob: float
    calibrated_confidence: float
    is_trained: bool
    features_used: List[str]


class ModelInferenceService:
    """
    Executes real-time inference on latest feature vector.
    Safely handles uninitialized / untrained model states.
    """

    def __init__(self, model: Optional[Any] = None, model_name: str = "lgbm_setup_evaluator", version: str = "1.0.0"):
        self.model = model
        self.model_name = model_name
        self.version = version

    def predict(self, feature_row: pd.Series) -> PredictionResult:
        features = TripleBarrierDatasetBuilder.FEATURE_COLUMNS

        if self.model is None:
            # Documented untrained state fallback
            return PredictionResult(
                model_name=self.model_name,
                model_version=self.version,
                target_hit_prob=0.33,
                stop_hit_prob=0.33,
                horizon_expired_prob=0.34,
                calibrated_confidence=0.0,
                is_trained=False,
                features_used=features
            )

        # Build feature vector
        vals = [float(feature_row.get(col, 0.0) or 0.0) for col in features]
        X = np.array(vals).reshape(1, -1)

        try:
            if hasattr(self.model, "predict_proba"):
                probs = self.model.predict_proba(X)[0]
                target_prob = float(probs[1]) if len(probs) > 1 else float(probs[0])
                stop_prob = float(probs[0]) if len(probs) > 1 else (1.0 - target_prob)
            else:
                pred = self.model.predict(X)[0]
                target_prob = float(pred)
                stop_prob = 1.0 - target_prob

            confidence = abs(target_prob - 0.5) * 2.0 # 0 to 1 confidence measure

            return PredictionResult(
                model_name=self.model_name,
                model_version=self.version,
                target_hit_prob=round(target_prob, 4),
                stop_hit_prob=round(stop_prob, 4),
                horizon_expired_prob=0.0,
                calibrated_confidence=round(confidence, 4),
                is_trained=True,
                features_used=features
            )
        except Exception as e:
            return PredictionResult(
                model_name=self.model_name,
                model_version=self.version,
                target_hit_prob=0.0,
                stop_hit_prob=0.0,
                horizon_expired_prob=1.0,
                calibrated_confidence=0.0,
                is_trained=False,
                features_used=features
            )
