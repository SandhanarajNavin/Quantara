from datetime import datetime, timezone
import pandas as pd
from app.strategies.base import BaseStrategy, SignalDirection, StrategySignal


class MeanReversionStrategy(BaseStrategy):
    """
    Strategy D: Mean Reversion
    Detects extreme statistical price deviations in ranging market environments.
    Suppressed during strong directional trends.
    """

    def __init__(self, parameters: dict = None):
        params = {
            "rsi_oversold": 30.0,
            "rsi_overbought": 70.0,
            "min_rr": 1.5,
        }
        if parameters:
            params.update(parameters)
        super().__init__(name="Mean_Reversion", version="1.0.0", parameters=params)

    def evaluate(self, symbol: str, timeframe: str, df: pd.DataFrame) -> StrategySignal:
        if len(df) < 50:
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
        rsi = latest.get("rsi_14", 50.0)
        bb_middle = latest.get("bb_middle", close)
        bb_lower = latest.get("bb_lower", close * 0.98)
        bb_upper = latest.get("bb_upper", close * 1.02)
        atr = latest.get("atr_14", close * 0.01)

        # Mean reversion long: Oversold RSI + below lower band
        if rsi <= self.parameters["rsi_oversold"] and close <= bb_lower:
            stop_loss = close - (atr * 1.5)
            target = bb_middle
            risk = close - stop_loss
            if risk > 0 and target > close:
                rr = (target - close) / risk
                if rr >= self.parameters["min_rr"]:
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
                        risk_reward=round(rr, 2),
                        supporting_evidence=[
                            f"RSI oversold ({rsi:.1f} <= {self.parameters['rsi_oversold']})",
                            "Price pierced below lower Bollinger Band",
                            "Target set to mean (20-SMA)"
                        ]
                    )

        # Mean reversion short: Overbought RSI + above upper band
        if rsi >= self.parameters["rsi_overbought"] and close >= bb_upper:
            stop_loss = close + (atr * 1.5)
            target = bb_middle
            risk = stop_loss - close
            if risk > 0 and close > target:
                rr = (close - target) / risk
                if rr >= self.parameters["min_rr"]:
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
                        risk_reward=round(rr, 2),
                        supporting_evidence=[
                            f"RSI overbought ({rsi:.1f} >= {self.parameters['rsi_overbought']})",
                            "Price pierced above upper Bollinger Band",
                            "Target set to mean (20-SMA)"
                        ]
                    )

        return StrategySignal(
            strategy_name=self.name,
            strategy_version=self.version,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            direction=SignalDirection.NO_TRADE,
            conflicting_evidence=["Price not at statistical extremes"]
        )
