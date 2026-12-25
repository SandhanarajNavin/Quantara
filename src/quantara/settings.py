"""Application settings, loaded from environment variables and an optional .env file."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="QUANTARA_", extra="ignore")

    environment: Literal["development", "production"] = "development"
    log_level: str = "INFO"

    # Research and paper trading only. There is deliberately no live-trading switch.
    exchange: str = "NSE"
    benchmark_symbol: str = "^NSEI"
    paper_initial_capital_inr: float = Field(default=1_000_000.0, gt=0)

    # Optional Kite Connect credentials for market data (read from env, never committed).
    kite_api_key: str | None = None
    kite_access_token: str | None = None

    # LLM provider for the agent layer (keys come from the environment, never from code).
    ai_provider: Literal["gemini", "groq", "ollama", "anthropic", "openai"] = "gemini"
    ai_model_name: str = "gemini-2.0-flash"
    agent_timeout_seconds: int = Field(default=60, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
