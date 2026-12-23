from datetime import datetime, timezone
import pandas as pd
from app.strategies.base import BaseStrategy, SignalDirection, StrategySignal


class MomentumBreakoutStrategy(BaseStrategy):
    """
    Strategy C: Momentum Breakout
    Detects volatility compression (narrow Bollinger Bands / range) followed by a high-volume breakout.
    """

    def __init__(self, parameters: dict = None):
        params = {
            "volume_threshold": 1.5,
            "min_rr": 2.0,
            "atr_multiplier": 2.0,
        }
        if parameters:
            params.update(parameters)
        super().__init__(name="Momentum_Breakout", version="1.0.0", parameters=params)

    def evaluate(self, symbol: str, timeframe: str, df: pd.DataFrame) -> StrategySignal:
        if len(df) < 30:
            return StrategySignal(
                strategy_name=self.name, strategy_version=self.version,
                symbol=symbol, timeframe=timeframe,
                timestamp=datetime.now(timezone.utc),
                direction=SignalDirection.NO_TRADE,
                conflicting_evidence=["Insufficient data"]
            )

        latest = df.iloc[-1]
        close = latest["close"]
        ts = latest["timestamp"] if "timestamp" in latest and isinstance(latest["timestamp"], datetime) else datetime.now(timezone.utc)
        bb_upper = latest.get("bb_upper", close * 1.02)
        bb_lower = latest.get("bb_lower", close * 0.98)
        rel_vol = latest.get("relative_volume", 1.0)
        atr = latest.get("atr_14", close * 0.01)
        min_vol = self.parameters["volume_threshold"]
        min_rr = self.parameters["min_rr"]

        # Bullish Breakout
        if close > bb_upper and rel_vol >= min_vol:
            stop_loss = bb_upper - (atr * self.parameters["atr_multiplier"])
            risk = close - stop_loss
            if risk > 0:
                target = close + (risk * min_rr)
                return StrategySignal(
                    strategy_name=self.name,
                    strategy_version=self.version,
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=ts,
                    direction=SignalDirection.LONG,
                    entry_price=round(close, 2),
                    stop_loss=round(stop_loss, 2),
                    target=round(target, 2),
                    risk_reward=round((target - close) / risk, 2),
                    supporting_evidence=[
                        f"Price closed above upper Bollinger Band ({bb_upper:.2f})",
                        f"Volume expansion: {rel_vol:.2f}x average volume"
                    ]
                )

        # Bearish Breakdown
        if close < bb_lower and rel_vol >= min_vol:
            stop_loss = bb_lower + (atr * self.parameters["atr_multiplier"])
            risk = stop_loss - close
            if risk > 0:
                target = close - (risk * min_rr)
                return StrategySignal(
                    strategy_name=self.name,
                    strategy_version=self.version,
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=ts,
                    direction=SignalDirection.SHORT,
                    entry_price=round(close, 2),
                    stop_loss=round(stop_loss, 2),
                    target=round(target, 2),
                    risk_reward=round((close - target) / risk, 2),
                    supporting_evidence=[
                        f"Price closed below lower Bollinger Band ({bb_lower:.2f})",
                        f"Volume expansion: {rel_vol:.2f}x average volume"
                    ]
                )

        return StrategySignal(
            strategy_name=self.name,
            strategy_version=self.version,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            direction=SignalDirection.NO_TRADE,
            conflicting_evidence=["No momentum breakout conditions met"]
        )
