from pydantic import BaseModel, Field


class RiskLimitsConfig(BaseModel):
    max_risk_per_trade_pct: float = Field(default=0.01, ge=0.001, le=0.05)       # 1%
    max_daily_loss_pct: float = Field(default=0.03, ge=0.01, le=0.10)           # 3%
    max_portfolio_exposure_pct: float = Field(default=0.25, ge=0.05, le=1.0)    # 25%
    max_open_positions: int = Field(default=3, ge=1, le=10)
    min_risk_reward_ratio: float = Field(default=1.5, ge=1.0)
    max_data_age_seconds: int = Field(default=120, ge=30)
    consecutive_loss_cooldown_threshold: int = Field(default=3, ge=1)
