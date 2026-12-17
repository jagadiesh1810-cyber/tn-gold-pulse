"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-backed settings for TN Gold Pulse."""

    gold_api_key: str = ""
    forex_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    database_url: str = "sqlite:///./tn_gold_pulse.db"
    poll_interval_minutes: int = 5
    history_retention_days: int = 30
    stale_data_seconds: int = 900
    dashboard_url: str = "https://tn-gold-pulse-frontend.vercel.app/"
    model_version: str = "v2.0-hybrid"
    cors_origins: str = "*"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
