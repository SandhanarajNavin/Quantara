import logging
from typing import Any, Dict, Optional, Tuple
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
import lightgbm as lgb

from app.ml.datasets import TripleBarrierDatasetBuilder
from app.ml.evaluation import ModelEvaluator

logger = logging.getLogger(__name__)


class ModelTrainer:
    """
    Trains baseline Logistic Regression, Random Forest, and LightGBM classifiers.
    Tracks experiment metrics and produces calibrated outcome models.
    """

    @classmethod
    def train_baseline(
        cls,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        algorithm: str = "lightgbm",
        hyperparameters: Optional[Dict[str, Any]] = None
    ) -> Tuple[Any, Dict[str, Any]]:
        features = TripleBarrierDatasetBuilder.FEATURE_COLUMNS

        # Filter binary classification Target Hit (1) vs Stop Hit (0)
        train_filtered = train_df[train_df["target_label"].isin([0, 1])]
        val_filtered = val_df[val_df["target_label"].isin([0, 1])]

        X_train = train_filtered[features].fillna(0.0).values
        y_train = train_filtered["target_label"].values.astype(int)

        X_val = val_filtered[features].fillna(0.0).values
        y_val = val_filtered["target_label"].values.astype(int)

        params = hyperparameters or {}

        if algorithm.lower() == "lightgbm":
            lgb_params = {
                "objective": "binary",
                "metric": "binary_logloss",
                "boosting_type": "gbdt",
                "learning_rate": params.get("learning_rate", 0.05),
                "num_leaves": params.get("num_leaves", 15),
                "verbose": -1,
                "n_estimators": params.get("n_estimators", 50),
            }
            model = lgb.LGBMClassifier(**lgb_params)
        elif algorithm.lower() == "random_forest":
            model = RandomForestClassifier(
                n_estimators=params.get("n_estimators", 100),
                max_depth=params.get("max_depth", 6),
                random_state=42
            )
        else: # Logistic Regression
            model = LogisticRegression(max_iter=500, random_state=42)

        model.fit(X_train, y_train)

        # Inference on validation set
        val_pred = model.predict(X_val)
        val_prob = model.predict_proba(X_val)[:, 1] if hasattr(model, "predict_proba") else val_pred

        metrics = ModelEvaluator.evaluate_binary_outcome(y_val, val_pred, val_prob)
        metrics["algorithm"] = algorithm
        metrics["train_samples"] = len(X_train)
        metrics["val_samples"] = len(X_val)

        logger.info(f"Model [{algorithm}] validation metrics: {metrics}")
        return model, metrics
