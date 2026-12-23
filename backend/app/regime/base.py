from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Dict
import pandas as pd
from pydantic import BaseModel


class MarketRegimeType(str, Enum):
    TRENDING_UP = "TRENDING_UP"
    TRENDING_DOWN = "TRENDING_DOWN"
    RANGING = "RANGING"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    LOW_VOLATILITY = "LOW_VOLATILITY"
    BREAKOUT = "BREAKOUT"
    UNKNOWN = "UNKNOWN"


class RegimeResult(BaseModel):
    regime: MarketRegimeType
    confidence: float
    timeframe: str
    classifier_version: str
    metrics: Dict[str, Any]


class BaseRegimeClassifier(ABC):
    """Abstract interface for multi-timeframe regime detection."""

    def __init__(self, version: str):
        self.version = version

    @abstractmethod
    def classify(self, df: pd.DataFrame, timeframe: str) -> RegimeResult:
        """Evaluates latest feature set to determine regime state."""
        pass
