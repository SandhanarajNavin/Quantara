from abc import ABC, abstractmethod
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
import pandas as pd
from pydantic import BaseModel, Field


class SignalDirection(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    NO_TRADE = "NO_TRADE"


class StrategySignal(BaseModel):
    strategy_name: str
    strategy_version: str
    symbol: str
    timeframe: str
    timestamp: datetime
    direction: SignalDirection
    entry_price: Optional[float] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    risk_reward: Optional[float] = None
    supporting_evidence: List[str] = Field(default_factory=list)
    conflicting_evidence: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @property
    def is_executable(self) -> bool:
        return (
            self.direction in [SignalDirection.LONG, SignalDirection.SHORT]
            and self.entry_price is not None
            and self.stop_loss is not None
            and self.target is not None
            and self.risk_reward is not None
            and self.risk_reward > 0
        )


class BaseStrategy(ABC):
    """Abstract base class for all quantitative trading strategies."""

    def __init__(self, name: str, version: str, parameters: Optional[Dict[str, Any]] = None):
        self.name = name
        self.version = version
        self.parameters = parameters or {}

    @abstractmethod
    def evaluate(
        self,
        symbol: str,
        timeframe: str,
        df: pd.DataFrame
    ) -> StrategySignal:
        """
        Pure deterministic strategy evaluation.
        Receives DataFrame with engineered features and returns a structured StrategySignal.
        Never executes trades directly.
        """
        pass
