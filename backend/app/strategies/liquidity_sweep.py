from datetime import datetime, timezone
import pandas as pd
from app.strategies.base import BaseStrategy, SignalDirection, StrategySignal


class LiquiditySweepStrategy(BaseStrategy):
    """
    Strategy B: Liquidity Sweep and Reclaim
    Detects false breakouts (turtle soup) beyond recent swing highs/lows where price sweeps
    liquidity and swiftly reclaims the key level.
    """

    def __init__(self, parameters: dict = None):
        params = {
            "lookback": 20,
            "min_rr": 2.0,
        }
        if parameters:
            params.update(parameters)
        super().__init__(name="Liquidity_Sweep_Reclaim", version="1.0.0", parameters=params)

    def evaluate(self, symbol: str, timeframe: str, df: pd.DataFrame) -> StrategySignal:
        if len(df) < self.parameters["lookback"] + 5:
            return StrategySignal(
                strategy_name=self.name, strategy_version=self.version,
                symbol=symbol, timeframe=timeframe,
                timestamp=datetime.now(timezone.utc),
                direction=SignalDirection.NO_TRADE,
                conflicting_evidence=["Insufficient bars for sweep lookback"]
            )

        latest = df.iloc[-1]
        close = latest["close"]
        low = latest["low"]
        high = latest["high"]
        ts = latest["timestamp"] if "timestamp" in latest and isinstance(latest["timestamp"], datetime) else datetime.now(timezone.utc)
        min_rr = self.parameters["min_rr"]
        sweep = latest.get("liquidity_sweep", 0)

        # Bullish Sweep: Swept previous lows, closed back above
        if sweep == 1:
            stop_loss = low * 0.998 # Just below sweep low
            risk = close - stop_loss
            target = close + (risk * min_rr)
            rr = (target - close) / (risk + 1e-10)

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
                    f"Bullish liquidity sweep detected at {low}",
                    "Candle successfully closed back inside range",
                    f"Risk-reward meets minimum {min_rr}R"
                ]
            )

        # Bearish Sweep: Swept previous highs, closed back below
        if sweep == -1:
            stop_loss = high * 1.002 # Just above sweep high
            risk = stop_loss - close
            target = close - (risk * min_rr)
            rr = (close - target) / (risk + 1e-10)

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
                    f"Bearish liquidity sweep detected at {high}",
                    "Candle rejected higher prices and closed back inside range",
                    f"Risk-reward meets minimum {min_rr}R"
                ]
            )

        return StrategySignal(
            strategy_name=self.name,
            strategy_version=self.version,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            direction=SignalDirection.NO_TRADE,
            conflicting_evidence=["No liquidity sweep detected on latest bar"]
        )
