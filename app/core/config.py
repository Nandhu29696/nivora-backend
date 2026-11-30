from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# The repository root (this backend folder); .env lives here.
ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """All configuration comes from environment variables or the .env in this repository."""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["local", "test", "staging", "production"] = "local"

    database_url: str = "postgresql+asyncpg://nivora_app:change_me_app@localhost:5432/nivora_db"
    migration_database_url: str | None = None
    test_database_url: str | None = None

    google_web_client_id: str = ""
    google_web_client_secret: str = ""

    jwt_signing_key: str = Field(default="change_me_to_a_long_random_value", min_length=16)
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30

    cors_allowed_origins: Annotated[list[str], NoDecode] = []
    auth_dev_login_enabled: bool = False

    # Security: per-IP limits on sign-in and code endpoints. Trust X-Forwarded-For only
    # when the API runs behind your own reverse proxy that sets it.
    rate_limit_enabled: bool = True
    trust_proxy_headers: bool = False

    # Approvals
    approval_ttl_hours: int = 72

    # Google integrations (Calendar now, Gmail in Phase 2). Uses the Web OAuth client.
    google_integration_redirect_uri: str = (
        "http://localhost:8000/api/v1/integrations/google/callback"
    )
    # base64 (url-safe) of 32 random bytes; encrypts stored Google tokens
    token_encryption_key: str = ""
    # Where the OAuth callback may send the browser back to (the app's deep links).
    integration_return_prefixes: Annotated[list[str], NoDecode] = ["nivora://"]

    @field_validator("integration_return_prefixes", mode="before")
    @classmethod
    def _split_prefixes(cls, value: object) -> object:
        if isinstance(value, str):
            return [p.strip() for p in value.split(",") if p.strip()]
        return value

    @property
    def allowed_return_prefixes(self) -> list[str]:
        # Expo Go deep links (exp://…) are only accepted on a developer machine.
        return self.integration_return_prefixes + (["exp://"] if self.app_env == "local" else [])

    # Notification Agent — email channel (local: Mailpit on 1025, inbox UI on 8025)
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    smtp_from: str = "Nivora <no-reply@nivora.local>"

    # Notification Agent — push channel (Expo push service, delivers via FCM / APNs)
    expo_push_url: str = "https://exp.host/--/api/v2/push/send"
    expo_access_token: str = ""

    # Background worker
    worker_poll_seconds: int = 15
    notification_max_attempts: int = 5

    # Weather Agent (Open-Meteo: no key; free tier is for non-commercial use)
    open_meteo_base_url: str = "https://api.open-meteo.com/v1"
    open_meteo_geocoding_url: str = "https://geocoding-api.open-meteo.com/v1"
    weather_check_minutes: int = 30

    # Email Agent (Gmail)
    gmail_sync_interval_minutes: int = 5
    gmail_initial_sync_days: int = 14

    # News Agent: RSS feeds are fetched globally, then ranked per user.
    news_refresh_minutes: int = 30
    news_max_age_hours: int = 48
    news_llm_summaries_per_run: int = 20

    # Travel Agent. Estimates are in this currency; nothing is ever booked or paid.
    travel_currency: str = "GBP"
    travel_check_minutes: int = 60

    # Notification Agent — WhatsApp Cloud API (Meta). Templates must be approved in
    # WhatsApp Manager; each has one body variable {{1}}.
    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_api_version: str = "v21.0"
    whatsapp_template_alert: str = "nivora_alert"
    whatsapp_template_code: str = "nivora_code"
    whatsapp_template_language: str = "en"

    # Model gateway: any OpenAI-compatible Chat Completions API (OpenAI, Ollama, LiteLLM…).
    # Leave LLM_BASE_URL empty to run without a model (rule-based fallbacks).
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model_fast: str = ""
    llm_model_general: str = ""
    llm_timeout_seconds: int = 45

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [o.strip() for o in value.split(",") if o.strip()]
        return value

    def production_problems(self) -> list[str]:
        """Settings that are fine on a laptop but unsafe on a server. Empty when OK."""
        if self.app_env not in {"staging", "production"}:
            return []
        problems = []
        if len(self.jwt_signing_key) < 32 or "change_me" in self.jwt_signing_key:
            problems.append("JWT_SIGNING_KEY must be a random value of at least 32 characters")
        if not self.token_encryption_key:
            problems.append("TOKEN_ENCRYPTION_KEY must be set")
        if self.auth_dev_login_enabled:
            problems.append("AUTH_DEV_LOGIN_ENABLED must be false")
        if "*" in self.cors_allowed_origins:
            problems.append("CORS_ALLOWED_ORIGINS must list origins, not *")
        if "change_me" in self.database_url:
            problems.append("DATABASE_URL still uses the example password")
        if not self.google_integration_redirect_uri.startswith("https://"):
            problems.append("GOOGLE_INTEGRATION_REDIRECT_URI must use https")
        if self.llm_base_url and not self.llm_base_url.startswith("https://"):
            problems.append("LLM_BASE_URL must use https")
        if self.smtp_host in {"", "127.0.0.1", "localhost"}:
            problems.append("SMTP_HOST must point at your email provider")
        if not self.rate_limit_enabled:
            problems.append("RATE_LIMIT_ENABLED must be true")
        if any(p.startswith(("http:", "exp:")) for p in self.integration_return_prefixes):
            problems.append("INTEGRATION_RETURN_PREFIXES must not allow http:// or exp://")
        return problems

    def require_safe(self) -> None:
        problems = self.production_problems()
        if problems:
            raise RuntimeError(f"Unsafe {self.app_env} settings: " + "; ".join(problems))

    @property
    def dev_login_allowed(self) -> bool:
        # Never available outside a local machine, whatever the flag says.
        return self.app_env == "local" and self.auth_dev_login_enabled


@lru_cache
def get_settings() -> Settings:
    return Settings()
