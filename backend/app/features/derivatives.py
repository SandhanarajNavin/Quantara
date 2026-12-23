import pandas as pd


class DerivativesFeatures:
    """Calculates funding rate momentum, annualization, and open interest changes."""

    @staticmethod
    def calculate_funding_momentum(funding_series: pd.Series, period: int = 3) -> pd.Series:
        """Tracks the trajectory of the 8-hour funding rates."""
        return funding_series.diff(period)

    @staticmethod
    def calculate_open_interest_delta(oi_series: pd.Series, period: int = 5) -> pd.Series:
        """Percentage change in open interest over the specified period."""
        return oi_series.pct_change(period)
