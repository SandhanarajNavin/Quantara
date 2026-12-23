import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional
from pydantic import BaseModel

from app.core.exceptions import RiskLimitExceededException
from app.risk.limits import RiskLimitsConfig
from app.signals.schemas import TradeProposal
from app.strategies.base import SignalDirection

logger = logging.getLogger(__name__)


class RiskValidationResult(BaseModel):
    is_approved: bool
    rejection_reason: Optional[str] = None
    calculated_quantity: float = 0.0
    risk_dollars: float = 0.0
    notional_value_usd: float = 0.0


class RiskEngine:
    """
    Deterministic Risk Management Engine:
    Independent of LLM availability. AI agents cannot override any risk rejection.
    Strictly enforces:
    - Max risk per trade
    - Max daily loss limit
    - Max open positions & exposure
    - Minimum R:R ratio
    - Stale market data rejection
    - Consecutive loss cooldowns
    """

    def __init__(self, config: Optional[RiskLimitsConfig] = None):
        self.config = config or RiskLimitsConfig()
        self.consecutive_losses = 0
        self.daily_realized_loss = 0.0

    def record_trade_result(self, pnl: float) -> None:
        if pnl < 0:
            self.consecutive_losses += 1
            self.daily_realized_loss += abs(pnl)
        else:
            self.consecutive_losses = 0

    def reset_daily_metrics(self) -> None:
        self.daily_realized_loss = 0.0
        self.consecutive_losses = 0

    def validate_proposal(
        self,
        proposal: TradeProposal,
        account_equity: float,
        open_positions_count: int,
        total_open_exposure_usd: float,
        current_market_time: Optional[datetime] = None
    ) -> RiskValidationResult:
        # 1. Direction check
        if proposal.direction == SignalDirection.NO_TRADE:
            return RiskValidationResult(is_approved=False, rejection_reason="Signal is NO_TRADE")

        # 2. Stale data check
        now = current_market_time or datetime.now(timezone.utc)
        sig_time = proposal.signal_timestamp
        if sig_time.tzinfo is None:
            sig_time = sig_time.replace(tzinfo=timezone.utc)
        data_age = (now - sig_time).total_seconds()
        if data_age > self.config.max_data_age_seconds:
            return RiskValidationResult(
                is_approved=False,
                rejection_reason=f"Stale market data: age {data_age:.0f}s exceeds limit {self.config.max_data_age_seconds}s"
            )

        # 3. Consecutive losses cooldown
        if self.consecutive_losses >= self.config.consecutive_loss_cooldown_threshold:
            return RiskValidationResult(
                is_approved=False,
                rejection_reason=f"Cool-off active after {self.consecutive_losses} consecutive losses"
            )

        # 4. Daily loss limit check
        max_daily_loss = account_equity * self.config.max_daily_loss_pct
        if self.daily_realized_loss >= max_daily_loss:
            return RiskValidationResult(
                is_approved=False,
                rejection_reason=f"Daily loss limit reached (${self.daily_realized_loss:.2f} >= ${max_daily_loss:.2f})"
            )

        # 5. Open positions limit
        if open_positions_count >= self.config.max_open_positions:
            return RiskValidationResult(
                is_approved=False,
                rejection_reason=f"Max open positions limit ({self.config.max_open_positions}) reached"
            )

        # 6. Minimum Risk/Reward validation
        if not proposal.risk_reward or proposal.risk_reward < self.config.min_risk_reward_ratio:
            return RiskValidationResult(
                is_approved=False,
                rejection_reason=f"Risk:Reward ratio ({proposal.risk_reward}) below required minimum {self.config.min_risk_reward_ratio}"
            )

        # 7. Position sizing & Stop Loss validation
        entry = proposal.proposed_entry
        stop = proposal.stop_loss
        if not entry or not stop:
            return RiskValidationResult(is_approved=False, rejection_reason="Missing entry or stop-loss level")

        risk_dist = abs(entry - stop)
        if risk_dist <= 0:
            return RiskValidationResult(is_approved=False, rejection_reason="Stop-loss cannot equal entry price")

        allowed_risk_dollars = account_equity * self.config.max_risk_per_trade_pct
        quantity = allowed_risk_dollars / risk_dist
        notional_value = quantity * entry

        # 8. Portfolio exposure limit check: bound by remaining allowable portfolio exposure
        max_allowed_notional = (account_equity * self.config.max_portfolio_exposure_pct) - total_open_exposure_usd
        if max_allowed_notional <= 0:
            return RiskValidationResult(
                is_approved=False,
                rejection_reason=f"Max portfolio exposure ({self.config.max_portfolio_exposure_pct:.0%}) already reached"
            )

        if notional_value > max_allowed_notional:
            # Scale down position to respect max portfolio exposure ceiling
            quantity = max_allowed_notional / entry
            notional_value = max_allowed_notional
            allowed_risk_dollars = quantity * risk_dist

        # Risk checks fully passed
        return RiskValidationResult(
            is_approved=True,
            calculated_quantity=round(quantity, 4),
            risk_dollars=round(allowed_risk_dollars, 2),
            notional_value_usd=round(notional_value, 2)
        )
