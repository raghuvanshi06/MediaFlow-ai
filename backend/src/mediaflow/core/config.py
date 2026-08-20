"""Centralised configuration.

This is the only module in the codebase permitted to read the environment.
Everything else receives a frozen ``Settings`` instance by injection.
"""

from __future__ import annotations

import functools
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/src/mediaflow/core/config.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[4]
ENV_FILE = REPO_ROOT / ".env"


class ModelRole(StrEnum):
    """Agents request a role; configuration resolves it to a concrete model."""

    FAST = "fast"
    QUALITY = "quality"
    CREATIVE = "creative"
    GROUNDED = "grounded"


class Settings(BaseSettings):
    """Effective application configuration, loaded once at startup."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        # Fields named model_role_* collide with pydantic's "model_" namespace.
        protected_namespaces=(),
    )

    # --- Core ---
    app_env: Literal["development", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["console", "json"] = "console"
    timezone: str = "Asia/Kolkata"

    # --- Server ---
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://127.0.0.1:3000,http://localhost:3000"
    internal_api_secret: SecretStr = SecretStr("")

    # --- Database ---
    database_url: str = "sqlite+aiosqlite:///./data/mediaflow.db"
    db_echo: bool = False

    # --- AI provider ---
    gemini_api_key: SecretStr = SecretStr("")
    ai_provider: Literal["gemini", "fake"] = "gemini"

    model_role_fast: str = "gemini-3.1-flash-lite"
    model_role_quality: str = "gemini-3.1-flash-lite"
    model_role_creative: str = "gemini-3.1-flash-lite"
    model_role_grounded: str = "gemini-3.1-flash-lite"

    ai_timeout_fast_s: int = 30
    ai_timeout_quality_s: int = 120
    ai_max_retries: int = Field(default=3, ge=0, le=5)
    ai_max_repairs: int = Field(default=1, ge=0, le=3)
    ai_max_concurrency: int = Field(default=4, ge=1)
    ai_enable_grounding: bool = False
    ai_log_raw_responses: bool = True

    # --- News ingestion ---
    # "fake" is a supported setting, not only a test hook: it exercises the
    # whole ingestion path offline without an API key.
    news_provider: Literal["newsapi", "fake"] = "newsapi"
    #: SECRET. Backend-only. NEWSAPI_KEY is accepted as the earlier name.
    news_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("NEWS_API_KEY", "NEWSAPI_KEY"),
    )
    news_api_base_url: str = "https://newsapi.org/v2"
    news_default_country: str = Field(default="us", min_length=2, max_length=2)
    news_default_language: str = Field(default="en", min_length=2, max_length=5)
    news_ingest_enabled: bool = True
    news_ingest_interval_minutes: int = Field(default=30, ge=1)
    news_fetch_timeout_s: int = 15
    news_max_items_per_source: int = Field(default=50, ge=1, le=100)
    news_dedup_similarity_threshold: float = Field(default=0.86, ge=0.0, le=1.0)

    # --- Jobs ---
    worker_mode: Literal["inprocess", "separate"] = "inprocess"
    worker_poll_interval_ms: int = Field(default=1000, ge=100)
    worker_concurrency: int = Field(default=2, ge=1)
    job_default_max_attempts: int = Field(default=3, ge=1)
    job_lock_timeout_s: int = Field(default=900, ge=1)

    # --- Opportunity scoring ---
    active_scoring_profile: str = "default_v1"
    channel_baseline_views: int = Field(default=5000, ge=0)
    channel_baseline_ctr: float = Field(default=0.05, ge=0.0, le=1.0)
    channel_baseline_avd_sec: int = Field(default=90, ge=0)
    opportunity_min_score_to_surface: float = Field(default=45.0, ge=0.0, le=100.0)

    @field_validator("database_url")
    @classmethod
    def _resolve_sqlite_path(cls, value: str) -> str:
        """Anchor relative SQLite paths to the repository root.

        Without this the database file would follow the working directory,
        so the API and the worker could silently open different databases.
        """
        prefix, sep, path = value.partition(":///")
        if not sep or not prefix.startswith("sqlite") or path.startswith("/"):
            return value
        resolved = (REPO_ROOT / path).resolve()
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return f"{prefix}:///{resolved.as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    def model_for_role(self, role: ModelRole) -> str:
        """Resolve a model role to a concrete model name.

        Agents call this. No agent ever names a model directly, so models are
        swapped through configuration alone.
        """
        return {
            ModelRole.FAST: self.model_role_fast,
            ModelRole.QUALITY: self.model_role_quality,
            ModelRole.CREATIVE: self.model_role_creative,
            ModelRole.GROUNDED: self.model_role_grounded,
        }[role]

    def timeout_for_role(self, role: ModelRole) -> int:
        return self.ai_timeout_fast_s if role is ModelRole.FAST else self.ai_timeout_quality_s

    def redacted(self) -> dict[str, object]:
        """Effective configuration with every secret removed.

        Backs ``GET /api/v1/system/config``. Secrets are reported only as
        present or absent, never echoed.
        """
        data: dict[str, object] = {}
        for name, value in self.model_dump().items():
            if isinstance(getattr(self, name), SecretStr):
                data[name] = "***set***" if getattr(self, name).get_secret_value() else None
            else:
                data[name] = value
        return data


@functools.lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton.

    Validation failures raise here, at startup, rather than mid-generation.
    """
    return Settings()
