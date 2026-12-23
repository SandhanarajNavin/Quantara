from datetime import datetime, timezone
from typing import Any, Dict, List
import pandas as pd
from app.agents.schemas import AgentAnalysisResult
from app.agents.tools import QuantToolbox


class TechnicalAnalystAgent:
    """
    Technical Analyst Agent:
    - Examines price structure, VWAP deviation, and momentum
    - Evaluates trade setup invalidation levels
    """

    def __init__(self, model_name: str = "gpt-4o-mini"):
        self.agent_name = "technical_analyst"
        self.model_name = model_name

    async def analyze(self, symbol: str, timeframe: str, df: pd.DataFrame) -> AgentAnalysisResult:
        indicators = QuantToolbox.calculate_indicators(df)
        vwap = QuantToolbox.calculate_vwap(df)
        close = indicators.get("close", 0.0)
        vwap_dev = (close - vwap) / (vwap + 1e-10) if vwap > 0 else 0.0

        key_findings = [
            f"Closing Price: {close:.2f} | VWAP: {vwap:.2f} ({vwap_dev:+.2%})",
            f"RSI (14): {indicators.get('rsi_14', 50.0):.1f}",
            f"EMA 20/50/200: {indicators.get('ema_20', 0):.1f} / {indicators.get('ema_50', 0):.1f} / {indicators.get('ema_200', 0):.1f}",
            f"ATR (14): {indicators.get('atr_14', 0):.2f}",
        ]

        risk_factors = []
        if indicators.get("rsi_14", 50.0) > 75.0:
            risk_factors.append("RSI severely overbought: pullback risk elevated")
        elif indicators.get("rsi_14", 50.0) < 25.0:
            risk_factors.append("RSI severely oversold: breakdown momentum risk")

        summary = (
            f"Technical structure on {symbol} {timeframe} displays price trading at {close:.2f}, "
            f"deviating {vwap_dev:+.2%} from the volume-weighted average price. "
            f"Momentum RSI is at {indicators.get('rsi_14', 50):.1f}."
        )

        return AgentAnalysisResult(
            agent_name=self.agent_name,
            symbol=symbol,
            timeframe=timeframe,
            summary=summary,
            confidence=0.85,
            key_findings=key_findings,
            risk_factors=risk_factors,
            metrics={"indicators": indicators, "vwap": vwap, "vwap_deviation": vwap_dev},
            timestamp=datetime.now(timezone.utc)
        )
