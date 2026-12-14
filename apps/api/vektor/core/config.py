"""Server configuration, read once from the environment (.env)."""

import json
from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# USD per million tokens (input, output). Override with AI_PRICES; unknown models are logged without cost.
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_url: str = "http://localhost:8080"
    allowed_origins: str = ""
    database_url: str = "postgresql+psycopg://vektor:vektor@db:5432/vektor"
    secret_key: str = ""
    session_days: int = 30
    min_age: int = 16
    registration: str = "open"  # open | invite | closed
    legal_dir: str = "/app/legal"

    ai_provider: str = "anthropic"
    ai_fallback_provider: str = ""
    anthropic_api_key: str = ""
    anthropic_model_smart: str = "claude-sonnet-5-5"
    anthropic_model_fast: str = "claude-haiku-5-5"
    gemini_api_key: str = ""
    gemini_model_smart: str = "gemini-flash-latest"
    gemini_model_fast: str = "gemini-flash-lite-latest"
    ai_currency: str = "USD"
    ai_prices: str = ""
    ai_monthly_budget: float = Field(default=20.0, ge=0)
    ai_user_daily_requests: int = Field(default=60, ge=0)
    ai_timeout_seconds: float = 90.0

    telegram_bot_token: str = ""
    # 64 hex characters; encrypts stored exchange API keys. Losing it means keys must be entered again.
    credentials_key: str = ""
    daily_report_hour_utc: int = 20
    # dead man's switch (e.g. healthchecks.io): pinged every few minutes; the outside service alerts when it stops
    healthcheck_url: str = ""
    # outgoing mail for sign-in and sign-up codes (e.g. Gmail with an app password); empty user = codes are off
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    exchange: str = "bybit"
    market_symbols: str = "BTC/USDT,ETH/USDT,SOL/USDT,BNB/USDT,XRP/USDT"
    market_sync_minutes: int = 15
    # strategy sides the owner trades in Demo as a forward test although the history has not proven them,
    # e.g. "donchian_slow.short" (comma-separated). Demo only; Paper and Live are not affected.
    demo_forward_families: str = ""

    upload_dir: str = "/data/uploads"
    upload_max_mb: int = 25

    @property
    def symbols(self) -> list[str]:
        return [s.strip() for s in self.market_symbols.split(",") if s.strip()]

    @property
    def forward_families(self) -> frozenset[str]:
        return frozenset(s.strip() for s in self.demo_forward_families.split(",") if s.strip())

    @property
    def secure_cookies(self) -> bool:
        return self.app_url.startswith("https://")

    @property
    def origins(self) -> set[str]:
        items = {self.app_url, *[o for o in self.allowed_origins.split(",") if o.strip()]}
        result = set()
        for item in items:
            parts = urlsplit(item.strip())
            if parts.scheme and parts.netloc:
                result.add(f"{parts.scheme}://{parts.netloc}")
        return result

    def prices(self) -> dict[str, tuple[float, float]]:
        prices = dict(DEFAULT_PRICES)
        if self.ai_prices.strip():
            for model, pair in json.loads(self.ai_prices).items():
                prices[model] = (float(pair[0]), float(pair[1]))
        return prices


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if len(settings.secret_key) < 32:
        raise RuntimeError("SECRET_KEY must be set (at least 32 characters)")
    return settings
