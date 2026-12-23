from datetime import datetime, timedelta, timezone
from typing import List, Optional
from app.regime.base import MarketRegimeType
from app.signals.schemas import TradeProposal
from app.strategies.base import SignalDirection, StrategySignal
from app.ml.inference import PredictionResult


class SignalAggregator:
    """
    Centralized Signal Aggregator:
    Combines Strategy Signals, ML Calibrated Probabilities, and Regime Alignment.
    Disciplined: Confidently outputs NO_TRADE if confirmation criteria are not satisfied.
    """

    @classmethod
    def aggregate(
        cls,
        signals: List[StrategySignal],
        current_regime: MarketRegimeType,
        ml_prediction: Optional[PredictionResult] = None,
        min_ml_probability: float = 0.50,
    ) -> TradeProposal:
        # Filter for executable signals
        executable = [s for s in signals if s.is_executable]

        if not executable:
            return TradeProposal(
                symbol=signals[0].symbol if signals else "BTC/USDT",
                direction=SignalDirection.NO_TRADE,
                strategy_name="None",
                strategy_version="1.0.0",
                timeframe="1m",
                market_regime=current_regime.value,
                conflicting_evidence=["No strategies generated an executable setup."],
                signal_timestamp=datetime.now(timezone.utc),
            )

        # Select primary signal
        primary = executable[0]

        # 1. Regime compatibility check
        regime_conflicts: List[str] = []
        if primary.direction == SignalDirection.LONG and current_regime == MarketRegimeType.TRENDING_DOWN:
            regime_conflicts.append("Long signal generated during TRENDING_DOWN macro regime.")
        elif primary.direction == SignalDirection.SHORT and current_regime == MarketRegimeType.TRENDING_UP:
            regime_conflicts.append("Short signal generated during TRENDING_UP macro regime.")

        # 2. ML Probability check (if trained)
        ml_prob = ml_prediction.target_hit_prob if ml_prediction and ml_prediction.is_trained else None
        if ml_prediction and ml_prediction.is_trained and ml_prob is not None:
            if ml_prob < min_ml_probability:
                regime_conflicts.append(f"ML calibrated target probability ({ml_prob:.2%}) is below threshold ({min_ml_probability:.2%})")

        # If any hard gating conflict exists, return NO_TRADE
        if regime_conflicts:
            return TradeProposal(
                symbol=primary.symbol,
                direction=SignalDirection.NO_TRADE,
                strategy_name=primary.strategy_name,
                strategy_version=primary.strategy_version,
                timeframe=primary.timeframe,
                market_regime=current_regime.value,
                conflicting_evidence=regime_conflicts,
                signal_timestamp=primary.timestamp,
            )

        # Approved proposal
        return TradeProposal(
            symbol=primary.symbol,
            direction=primary.direction,
            strategy_name=primary.strategy_name,
            strategy_version=primary.strategy_version,
            timeframe=primary.timeframe,
            proposed_entry=primary.entry_price,
            stop_loss=primary.stop_loss,
            target=primary.target,
            risk_reward=primary.risk_reward,
            ml_target_hit_prob=ml_prob,
            market_regime=current_regime.value,
            supporting_evidence=primary.supporting_evidence,
            conflicting_evidence=primary.conflicting_evidence,
            signal_timestamp=primary.timestamp,
            expires_at=primary.timestamp + timedelta(minutes=15),
        )
