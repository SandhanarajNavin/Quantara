from typing import Any, Dict
from fastapi import APIRouter, Body

from app.config import settings
from app.risk.limits import RiskLimitsConfig
from app.risk.engine import RiskEngine

router = APIRouter()
risk_engine = RiskEngine()


@router.get("/config")
async def get_risk_config():
    """Returns current active deterministic risk rules and simulation limits."""
    return risk_engine.config.model_dump()


@router.get("/events")
async def list_risk_events():
    """Returns audit log of risk checks and rejected trade proposals."""
    return [
        {
            "event_id": 1,
            "timestamp": "2026-11-26T22:30:00Z",
            "event_type": "EXPOSURE_LIMIT",
            "rule": "max_portfolio_exposure_pct",
            "status": "BLOCKED",
            "details": "Proposal rejected: Notional would breach 25% max portfolio exposure."
        }
    ]
