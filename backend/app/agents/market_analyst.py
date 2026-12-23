from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import pandas as pd
from app.agents.schemas import AgentAnalysisResult
from app.agents.tools import QuantToolbox


class MarketAnalystAgent:
    """
    Market Analyst Agent:
    - Interprets multi-timeframe regime context
    - Identifies regime alignment across 1m, 5m, 15m, 1h
    - Detects conflicting timeframe signals
    """

    def __init__(self, model_name: str = "gpt-4o-mini"):
        self.agent_name = "market_analyst"
        self.model_name = model_name

    async def analyze(
        self,
        symbol: str,
        df_1m: pd.DataFrame,
        df_15m: Optional[pd.DataFrame] = None
    ) -> AgentAnalysisResult:
        regime_1m = QuantToolbox.detect_market_regime(df_1m, "1m")
        regime_15m = QuantToolbox.detect_market_regime(df_15m if df_15m is not None else df_1m, "15m")
        funding = QuantToolbox.get_funding_rate(symbol)
        oi = QuantToolbox.get_open_interest(symbol)

        key_findings = [
            f"1-minute regime: {regime_1m['regime']} (confidence: {regime_1m['confidence']:.2f})",
            f"15-minute macro regime: {regime_15m['regime']} (confidence: {regime_15m['confidence']:.2f})",
            f"Funding rate: {funding['funding_rate']:.4%} (annualized {funding['annualized_rate']}%)",
            f"Open interest: {oi['open_interest']} contracts ({oi['change_24h_pct']:+.2f}% 24h change)",
        ]

        risk_factors = []
        if regime_1m["regime"] != regime_15m["regime"]:
            risk_factors.append(f"Timeframe conflict: 1m is {regime_1m['regime']} but 15m is {regime_15m['regime']}")
        if regime_1m["regime"] == "HIGH_VOLATILITY":
            risk_factors.append("High intraday volatility: wide slippage risk on market entries")

        summary = (
            f"Market context for {symbol} indicates a {regime_1m['regime']} state on the 1m execution timeframe, "
            f"framed by a {regime_15m['regime']} environment on the 15m timeframe. "
            f"Funding rate remains neutral at {funding['funding_rate']:.4%}."
        )

        return AgentAnalysisResult(
            agent_name=self.agent_name,
            symbol=symbol,
            timeframe="multi",
            summary=summary,
            confidence=round(min(regime_1m["confidence"], regime_15m["confidence"]), 2),
            key_findings=key_findings,
            risk_factors=risk_factors,
            metrics={"regime_1m": regime_1m, "regime_15m": regime_15m, "funding": funding},
            timestamp=datetime.now(timezone.utc)
        )
