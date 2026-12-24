"""Application settings (environment variables / .env)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Seeded demo users get this password unless DEMO_PASSWORD is set; refused in production.
DEFAULT_DEMO_PASSWORD = "Ojji@2026"
# Published defaults, all refused in production. The second dates from when Ojji was called Vaani.
PUBLIC_DEMO_PASSWORDS = (DEFAULT_DEMO_PASSWORD, "Vaani@2026")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_mode: Literal["simulation", "browser", "phone"] = "simulation"
    app_name: str = "Winfin Ojji"
    default_tenant_slug: str = "winfin-demo"

    database_url: str = "postgresql+asyncpg://winfin:winfin@localhost:5432/winfin_vaani"
    redis_url: str | None = None
    temporal_address: str | None = None
    temporal_namespace: str = "default"
    temporal_task_queue: str = "winfin-ojji"

    stt_provider: str = "sarvam"
    tts_provider: str = "sarvam"
    llm_provider: str = "openai"
    telephony_provider: str = "exotel"
    vad_provider: str = "energy"

    sarvam_api_key: str | None = None
    sarvam_stt_model: str = "saaras:v4"
    sarvam_tts_model: str = "bulbul:v4-flash"
    assemblyai_api_key: str | None = None
    openai_api_key: str | None = None
    openai_model: str | None = "gpt-5.4-mini"
    openai_base_url: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = "gemini-2.5-flash"

    exotel_account_sid: str | None = None
    exotel_api_key: str | None = None
    exotel_api_token: str | None = None
    exotel_caller_id: str | None = None
    exotel_region: str = "in"
    exotel_api_base_url: str | None = None
    exotel_sample_rate: int = 8000
    public_websocket_url: str | None = None
    public_base_url: str | None = None

    allowed_test_numbers: str = ""
    enable_real_calls: bool = False
    enable_bulk_calls: bool = False
    enable_recording: bool = False
    enable_translation: bool = False
    calling_window_start: str = "09:00"
    calling_window_end: str = "21:00"
    max_call_duration_s: int = 600

    jwt_secret: str = Field(default="dev-only-change-me-dev-only-change-me")
    jwt_ttl_minutes: int = 720
    field_encryption_key: str | None = None
    webhook_secret: str | None = None
    cors_origins: str = "http://localhost:5173,http://localhost:8080,http://localhost"
    rate_limit_per_minute: int = 240
    log_level: str = "INFO"
    otel_exporter_otlp_endpoint: str | None = None
    seed_demo_data: bool = True
    demo_password: str = DEFAULT_DEMO_PASSWORD

    @property
    def allowlist(self) -> tuple[str, ...]:
        return tuple(n.strip() for n in self.allowed_test_numbers.split(",") if n.strip())

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
