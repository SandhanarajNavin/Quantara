from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.strategies.base import SignalDirection


class TradeProposal(BaseModel):
    symbol: str
    direction: SignalDirection
    strategy_name: str
    strategy_version: str
    timeframe: str
    proposed_entry: Optional[float] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    risk_reward: Optional[float] = None
    ml_target_hit_prob: Optional[float] = None
    market_regime: str
    supporting_evidence: List[str] = Field(default_factory=list)
    conflicting_evidence: List[str] = Field(default_factory=list)
    signal_timestamp: datetime
    expires_at: Optional[datetime] = None
