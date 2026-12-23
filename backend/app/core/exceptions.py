from typing import Any, Dict, Optional


class QuantBaseException(Exception):
    """Base class for all application domain exceptions."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class MarketDataException(QuantBaseException):
    """Raised when market data collection, validation or parsing fails."""
    pass


class StaleDataException(MarketDataException):
    """Raised when market candle or ticker timestamp exceeds acceptable freshness threshold."""
    pass


class FeatureCalculationError(QuantBaseException):
    """Raised when feature engineering or indicator calculation fails."""
    pass


class StrategyExecutionError(QuantBaseException):
    """Raised when quantitative strategy rule evaluation encounters an invalid state."""
    pass


class RiskLimitExceededException(QuantBaseException):
    """Raised when a proposed trade violates deterministic risk limits."""
    pass


class PaperTradingExecutionError(QuantBaseException):
    """Raised when simulated order placement, fill, or cancellation fails."""
    pass


class ModelInferenceError(QuantBaseException):
    """Raised when ML model prediction fails or requested model is untrained."""
    pass


class AgentExecutionError(QuantBaseException):
    """Raised when an AI research agent fails to execute or format response."""
    pass
