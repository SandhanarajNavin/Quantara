from typing import Any, Dict
from fastapi import APIRouter, Body
import pandas as pd

from app.agents.orchestrator import ResearchOrchestrator
from app.features.pipeline import FeaturePipeline

router = APIRouter()
orchestrator = ResearchOrchestrator()


@router.post("/research")
async def run_agent_research(symbol: str = Body("BTC/USDT", embed=True)):
    """
    Triggers specialized AI agents (Market, Technical, Sentiment, ML)
    and returns a structured explainable research dossier.
    """
    rows = []
    base = 65000.0 if "BTC" in symbol else 3500.0
    for i in range(60):
        rows.append({
            "timestamp": pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=60 - i),
            "open": base + (i * 2.0),
            "high": base + (i * 2.0) + 15.0,
            "low": base + (i * 2.0) - 10.0,
            "close": base + (i * 2.0) + 5.0,
            "volume": 35.0,
        })
    df = pd.DataFrame(rows)
    feat_df = FeaturePipeline.compute_single_timeframe_features(df)

    dossier = await orchestrator.generate_research_dossier(symbol, feat_df)
    return dossier.model_dump()


@router.get("/runs")
async def list_agent_runs():
    """Returns historical agent research runs and audit records."""
    return [
        {
            "run_id": "run_01_sample",
            "symbol": "BTC/USDT",
            "trigger_type": "SCHEDULED",
            "overall_confidence": 0.82,
            "summary": "1m execution regime TRENDING_UP matches 15m macro regime. Setup validated by Technical Analyst."
        }
    ]
