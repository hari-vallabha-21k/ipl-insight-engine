"""Application configuration.

All runtime configuration is sourced from environment variables (or a local
``.env`` file) and validated once at import time. Nothing in the codebase reads
``os.environ`` directly -- everything goes through the ``settings`` singleton so
that configuration errors surface at boot rather than at request time.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "test", "staging", "production"]


class Settings(BaseSettings):
    """Strongly typed application settings."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ------------------------------------------------------------------ core
    project_name: str = "IPL Insight Engine"
    api_v1_prefix: str = "/api/v1"
    environment: Environment = "local"
    debug: bool = False

    # -------------------------------------------------------------- database
    database_url: PostgresDsn = Field(
        default="postgresql+psycopg://ipl:ipl@localhost:5432/ipl_insight",  # type: ignore[arg-type]
        description="SQLAlchemy connection URL. Must use the psycopg (v3) driver.",
    )
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=200)
    db_pool_timeout_seconds: int = Field(default=30, ge=1)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    db_echo: bool = False

    # ------------------------------------------------------------------- etl
    raw_data_dir: str = "data/raw"
    processed_data_dir: str = "data/processed"
    etl_chunk_size: int = Field(
        default=50_000,
        ge=1_000,
        description="Rows per COPY batch when loading deliveries.",
    )

    # -------------------------------------------------------------- logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_json: bool = Field(
        default=False,
        description="Emit structured JSON logs. Enable in deployed environments.",
    )

    @field_validator("database_url")
    @classmethod
    def _require_psycopg_driver(cls, value: PostgresDsn) -> PostgresDsn:
        """Neon/Render hand out ``postgres://`` URLs; SQLAlchemy needs a driver.

        We normalise rather than reject so that a copy-pasted provider URL works
        without the caller having to know about DBAPI naming.
        """
        raw = str(value)
        if raw.startswith("postgresql+"):
            return value
        normalised = raw.replace("postgresql://", "postgresql+psycopg://", 1)
        normalised = normalised.replace("postgres://", "postgresql+psycopg://", 1)
        return PostgresDsn(normalised)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def sync_database_url(self) -> str:
        """Plain string form, used by Alembic and the ETL loader."""
        return str(self.database_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached accessor so the environment is parsed exactly once per process."""
    return Settings()


settings = get_settings()
