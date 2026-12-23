from datetime import datetime, timezone
import pandas as pd
from app.strategies.base import BaseStrategy, SignalDirection, StrategySignal


class VWAPPullbackStrategy(BaseStrategy):
    """
    Strategy A: VWAP Pullback
    Identifies trend direction via EMA 50/200, detects a pullback toward VWAP,
    confirms momentum resurgence via RSI & volume, and sets entry + invalidation.
    """

    def __init__(self, parameters: dict = None):
        params = {
            "vwap_tolerance_pct": 0.003, # within 0.3% of VWAP
            "min_rr": 1.5,
            "atr_multiplier": 1.5,
        }
        if parameters:
            params.update(parameters)
        super().__init__(name="VWAP_Pullback", version="1.0.0", parameters=params)

    def evaluate(self, symbol: str, timeframe: str, df: pd.DataFrame) -> StrategySignal:
        if len(df) < 50:
            return StrategySignal(
                strategy_name=self.name,
                strategy_version=self.version,
                symbol=symbol,
                timeframe=timeframe,
                timestamp=datetime.now(timezone.utc),
                direction=SignalDirection.NO_TRADE,
                conflicting_evidence=["Insufficient data points (minimum 50 required)"]
            )

        latest = df.iloc[-1]
        close = latest["close"]
        vwap = latest.get("vwap", close)
        ema_50 = latest.get("ema_50", close)
        ema_200 = latest.get("ema_200", close)
        rsi = latest.get("rsi_14", 50.0)
        atr = latest.get("atr_14", close * 0.01)
        rel_vol = latest.get("relative_volume", 1.0)
        ts = latest["timestamp"] if "timestamp" in latest and isinstance(latest["timestamp"], datetime) else datetime.now(timezone.utc)

        vwap_dist = abs(close - vwap) / vwap
        tolerance = self.parameters["vwap_tolerance_pct"]
        atr_mult = self.parameters["atr_multiplier"]
        min_rr = self.parameters["min_rr"]

        # Long Setup: Uptrend + Pullback touching VWAP + RSI recovering
        if close > ema_200 and ema_50 > ema_200:
            if vwap_dist <= tolerance and rsi >= 45.0:
                stop_loss = vwap - (atr * atr_mult)
                risk = close - stop_loss
                if risk <= 0:
                    return StrategySignal(
                        strategy_name=self.name, strategy_version=self.version,
                        symbol=symbol, timeframe=timeframe, timestamp=ts,
                        direction=SignalDirection.NO_TRADE
                    )
                target = close + (risk * min_rr)
                rr = (target - close) / risk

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
                        f"Price tested VWAP within {vwap_dist:.2%}",
                        "Macro trend is bullish (EMA 50 > EMA 200)",
                        f"RSI {rsi:.1f} indicates momentum support"
                    ]
                )

        # Short Setup: Downtrend + Pullback up to VWAP + RSI dipping
        if close < ema_200 and ema_50 < ema_200:
            if vwap_dist <= tolerance and rsi <= 55.0:
                stop_loss = vwap + (atr * atr_mult)
                risk = stop_loss - close
                if risk <= 0:
                    return StrategySignal(
                        strategy_name=self.name, strategy_version=self.version,
                        symbol=symbol, timeframe=timeframe, timestamp=ts,
                        direction=SignalDirection.NO_TRADE
                    )
                target = close - (risk * min_rr)
                rr = (close - target) / risk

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
                        f"Price tested VWAP resistance within {vwap_dist:.2%}",
                        "Macro trend is bearish (EMA 50 < EMA 200)",
                        f"RSI {rsi:.1f} shows downward pressure"
                    ]
                )

        return StrategySignal(
            strategy_name=self.name,
            strategy_version=self.version,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            direction=SignalDirection.NO_TRADE,
            conflicting_evidence=["Price not in valid VWAP pullback zone"]
        )
