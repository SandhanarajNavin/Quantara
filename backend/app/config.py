from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )

    # General
    ENVIRONMENT: str = "development"
    APP_NAME: str = "Crypto Quant AI Platform"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"

    # API
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    API_V1_PREFIX: str = "/api/v1"

    # Database
    POSTGRES_USER: str = "quant_user"
    POSTGRES_PASSWORD: str = "quant_password"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "quant_trading_db"
    DATABASE_URL: str = "postgresql+asyncpg://quant_user:quant_password@localhost:5432/quant_trading_db"
    DATABASE_URL_SYNC: str = "postgresql://quant_user:quant_password@localhost:5432/quant_trading_db"

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_URL: str = "redis://localhost:6379/0"

    # Market Data
    DEFAULT_EXCHANGE: str = "binance"
    SUPPORTED_SYMBOLS: List[str] = Field(default_factory=lambda: ["BTC/USDT", "ETH/USDT"])
    DEFAULT_TIMEFRAMES: List[str] = Field(default_factory=lambda: ["1m", "5m", "15m", "1h"])

    # Paper Trading & Risk
    PAPER_INITIAL_BALANCE: float = 100000.0
    MAX_RISK_PER_TRADE_PCT: float = 0.01  # 1%
    MAX_DAILY_LOSS_PCT: float = 0.03       # 3%
    MAX_PORTFOLIO_EXPOSURE_PCT: float = 0.25 # 25%
    MAX_OPEN_POSITIONS: int = 3
    DEFAULT_SLIPPAGE_BPS: float = 5.0      # 5 basis points
    TAKER_FEE_RATE: float = 0.0005         # 0.05%
    MAKER_FEE_RATE: float = 0.0002         # 0.02%

    # AI Agent Configuration
    AI_PROVIDER: str = "openai"
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    AI_MODEL_NAME: str = "gpt-4o-mini"
    AGENT_TIMEOUT_SECONDS: int = 30


settings = Settings()
