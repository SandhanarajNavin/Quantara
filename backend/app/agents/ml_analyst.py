from datetime import datetime, timezone
from typing import Any, Dict, List
from app.agents.schemas import AgentAnalysisResult
from app.agents.tools import QuantToolbox


class MLAnalystAgent:
    """
    ML Analyst Agent:
    - Interprets ML model outcome probabilities
    - Reports model limitations and flags unvalidated / untrained models
    """

    def __init__(self, model_name: str = "lgbm_classifier"):
        self.agent_name = "ml_analyst"
        self.model_name = model_name

    async def analyze(self, symbol: str, feature_dict: Dict[str, float]) -> AgentAnalysisResult:
        pred = QuantToolbox.retrieve_ml_prediction(feature_dict)
        is_trained = pred.get("is_trained", False)

        risk_factors = []
        if not is_trained:
            risk_factors.append("CRITICAL: ML model is in untrained baseline state. Predictions are uncalibrated.")

        key_findings = [
            f"Target Hit Probability: {pred.get('target_hit_prob', 0.0):.2%}",
            f"Stop Hit Probability: {pred.get('stop_hit_prob', 0.0):.2%}",
            f"Calibrated Confidence: {pred.get('calibrated_confidence', 0.0):.2f}",
            f"Model Status: {'Trained & Active' if is_trained else 'Untrained Baseline'}",
        ]

        summary = (
            f"ML model evaluation indicates a {pred.get('target_hit_prob', 0.0):.1%} target-reach probability "
            f"versus a {pred.get('stop_hit_prob', 0.0):.1%} stop-loss risk. "
            f"Model status is {'validated' if is_trained else 'untrained baseline'}."
        )

        return AgentAnalysisResult(
            agent_name=self.agent_name,
            symbol=symbol,
            timeframe="1m",
            summary=summary,
            confidence=0.5 if not is_trained else pred.get("calibrated_confidence", 0.7),
            key_findings=key_findings,
            risk_factors=risk_factors,
            metrics={"prediction": pred},
            timestamp=datetime.now(timezone.utc)
        )
