from pathlib import Path
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE_PATH = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="askmeinsurance-backend")
    app_env: Literal["local", "dev", "staging", "prod"] = Field(default="local")
    app_debug: bool = Field(default=False)
    cors_allowed_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Auth
    auth_enabled: bool = Field(default=True)
    jwt_algorithm: str = Field(default="RS256")
    jwt_audience: str | None = Field(default=None)
    jwt_issuer: str | None = Field(default=None)
    jwt_public_key: str | None = Field(default=None)

    # Supabase
    supabase_url: str | None = Field(default=None)
    supabase_anon_key: str | None = Field(default=None)
    supabase_service_role_key: str | None = Field(default=None)
    supabase_jwt_secret: str | None = Field(default=None)

    # LLM providers
    openai_api_key: str | None = Field(default=None)
    gemini_api_key: str | None = Field(default=None)
    gemini_model: str = Field(default="gemini-2.0-flash-lite")
    openrouter_api_key: str | None = Field(default=None)

    # Vector store
    qdrant_url: str | None = Field(default=None)
    qdrant_api_key: str | None = Field(default=None)

    # Embeddings
    embedding_model: str = Field(default="gemini-embedding-001")
    embedding_dimension: int = Field(default=1536)

    # Retrieval tuning
    textbook_top_k: int = Field(default=5, ge=1, le=15)
    product_summary_top_k: int = Field(default=5, ge=1, le=15)
    textbook_score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    product_summary_score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    retrieval_use_bm25: bool = Field(default=True)
    retrieval_use_rrf: bool = Field(default=True)

    @model_validator(mode="after")
    def _rrf_requires_bm25(self) -> "Settings":
        if self.retrieval_use_rrf and not self.retrieval_use_bm25:
            raise ValueError("RETRIEVAL_USE_RRF cannot be true when RETRIEVAL_USE_BM25 is false")
        return self

    # Quickstart (mnemonic ID auth)
    quickstart_secret: str = Field(default="change-me-in-production")

    # Guardrails
    guardrails_enabled: bool = Field(default=False)
    guardrails_sample_rate: float = Field(default=1.0, ge=0.0, le=1.0)

    # Observability
    langfuse_public_key: str | None = Field(default=None)
    langfuse_secret_key: str | None = Field(default=None)
    langfuse_host: str | None = Field(default=None)
    langgraph_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(default="INFO")
    langgraph_log_state_excerpt_chars: int = Field(default=240)
    langgraph_log_include_payloads: bool = Field(default=False)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
