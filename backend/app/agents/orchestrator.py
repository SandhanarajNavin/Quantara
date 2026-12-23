from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import pandas as pd

from app.agents.market_analyst import MarketAnalystAgent
from app.agents.technical_analyst import TechnicalAnalystAgent
from app.agents.sentiment_analyst import SentimentAnalystAgent
from app.agents.ml_analyst import MLAnalystAgent
from app.agents.schemas import ResearchSynthesisReport


class ResearchOrchestrator:
    """
    Coordinates specialist research agents, identifies conflicting views,
    and synthesizes a comprehensive research report.
    Never overrides deterministic risk limits or quantitative execution rules.
    """

    def __init__(self):
        self.market_agent = MarketAnalystAgent()
        self.technical_agent = TechnicalAnalystAgent()
        self.sentiment_agent = SentimentAnalystAgent()
        self.ml_agent = MLAnalystAgent()

    async def generate_research_dossier(
        self,
        symbol: str,
        df_1m: pd.DataFrame,
        df_15m: Optional[pd.DataFrame] = None,
        feature_dict: Optional[Dict[str, float]] = None
    ) -> ResearchSynthesisReport:
        # Run specialist analyses
        market_res = await self.market_agent.analyze(symbol, df_1m, df_15m)
        tech_res = await self.technical_agent.analyze(symbol, "1m", df_1m)
        sentiment_res = await self.sentiment_agent.analyze(symbol)
        
        feats = feature_dict or {}
        ml_res = await self.ml_agent.analyze(symbol, feats)

        # Collect conflicts
        conflicts: List[str] = []
        conflicts.extend(market_res.risk_factors)
        conflicts.extend(tech_res.risk_factors)
        conflicts.extend(ml_res.risk_factors)

        overall_conf = round(
            (market_res.confidence * 0.35 + tech_res.confidence * 0.35 + ml_res.confidence * 0.30), 2
        )

        exec_summary = (
            f"Research analysis for {symbol} at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}. "
            f"{market_res.summary} {tech_res.summary}"
        )

        return ResearchSynthesisReport(
            orchestrator_version="1.0.0",
            symbol=symbol,
            generated_at=datetime.now(timezone.utc),
            executive_summary=exec_summary,
            market_context=market_res.summary,
            technical_alignment=tech_res.summary,
            ml_confidence_assessment=ml_res.summary,
            sentiment_context=sentiment_res.sentiment_label,
            conflicting_views=conflicts,
            trade_proposal_evaluation="Proceed only if deterministic risk and R:R constraints are met.",
            overall_confidence=overall_conf
        )
