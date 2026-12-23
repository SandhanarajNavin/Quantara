from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class AgentAnalysisResult(BaseModel):
    agent_name: str
    symbol: str
    timeframe: str
    summary: str
    confidence: float = Field(ge=0.0, le=1.0)
    key_findings: List[str] = Field(default_factory=list)
    risk_factors: List[str] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime


class SentimentAnalysisResult(BaseModel):
    symbol: str
    sentiment_score: float = Field(ge=-1.0, le=1.0) # -1.0 bearish to +1.0 bullish
    sentiment_label: str                           # BULLISH, BEARISH, NEUTRAL, UNAVAILABLE
    verified_sources_count: int
    key_headlines: List[str] = Field(default_factory=list)
    is_data_available: bool
    disclaimer: str


class ResearchSynthesisReport(BaseModel):
    orchestrator_version: str
    symbol: str
    generated_at: datetime
    executive_summary: str
    market_context: str
    technical_alignment: str
    ml_confidence_assessment: str
    sentiment_context: str
    conflicting_views: List[str]
    trade_proposal_evaluation: str
    overall_confidence: float
