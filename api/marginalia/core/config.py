"""Settings, read once at startup. The app refuses to start when a production rule fails."""

from __future__ import annotations

from collections.abc import MutableMapping
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The handbook snapshot every ingest and eval run reads, so results are reproducible.
HANDBOOK_PROJECT = "gitlab-com/content-sites/handbook"
HANDBOOK_REF = "b14f73c44aabb89ca74fc038da39e45374da2914"
HANDBOOK_SECTIONS = (
    "people-group",
    "people-policies",
    "total-rewards",
    "hiring",
    "company",
    "communication",
    "leadership",
    "security",
    "finance",
)


def normalize_database_url(value: str | None) -> str | None:
    """Hosts hand out postgres:// URLs; SQLAlchemy needs the async psycopg driver named."""
    if not value:
        return None
    if value.startswith("postgres://"):
        value = "postgresql://" + value.removeprefix("postgres://")
    if value.startswith("postgresql://"):
        value = "postgresql+psycopg://" + value.removeprefix("postgresql://")
    return value


class DatabaseSettings(BaseSettings):
    """Only the database URL, for Alembic, which must not need the app's secrets."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str | None = None

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, value: str | None) -> str | None:
        return normalize_database_url(value)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    # True on a host that freezes the process between requests: Vercel Functions, which set
    # VERCEL=1, so it switches on by itself there. Uploads are then read inside the upload
    # request, no expiry timers are set (the expires_at filter and the hourly purge cover
    # them), and the embedding model is cached in /tmp, the only writable folder.
    serverless: bool = Field(default=False, validation_alias=AliasChoices("serverless", "vercel"))

    # Unset: the in-memory store, loaded from the snapshot the ingest CLI writes.
    database_url: str | None = None
    snapshot_path: Path = Path("var/snapshot")

    web_origins: str = "http://localhost:3000"
    public_web_url: str = "http://localhost:3000"

    # Unset tokens switch their routes off (404) instead of leaving them open.
    admin_token: SecretStr | None = None
    maintenance_token: SecretStr | None = None

    embedder: Literal["fastembed", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    model_cache_dir: Path | None = None
    # bge-small-en-v1.5's model card recommends this prefix for short queries against passages.
    query_instruction: str = "Represent this sentence for searching relevant passages: "

    retrieval_candidates: int = Field(default=20, ge=5, le=100)
    passages_in_prompt: int = Field(default=6, ge=1, le=12)
    rrf_k: int = Field(default=60, ge=1)
    # Best cosine similarity a question needs before the model is asked. Chosen with the eval
    # sweep (evals/run.py) for bge-small-en-v1.5 on the handbook subset: every answerable question
    # scored at least 0.665 and most off-topic ones under 0.64. Questions on nearby topics pass
    # the gate and are refused by the model instead. Tuned on the same 50 questions it is
    # scored on, so the published refusal numbers are in-sample; see docs/DECISIONS.md.
    min_similarity: float = Field(default=0.64, ge=0.0, le=1.0)

    llm_provider: Literal["auto", "fake"] = "auto"
    groq_api_key: SecretStr | None = None
    groq_answer_model: str = "openai/gpt-oss-120b"
    groq_rewrite_model: str = "openai/gpt-oss-20b"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_timeout_seconds: float = Field(default=12.0, gt=0)
    # Reasoning models spend part of this on hidden reasoning before they answer.
    llm_max_output_tokens: int = Field(default=1024, ge=128, le=4096)
    llm_daily_call_limit: int = Field(default=1500, ge=1)

    upstash_redis_rest_url: str | None = None
    upstash_redis_rest_token: SecretStr | None = None
    ask_per_minute: int = 8
    ask_per_day: int = 80
    upload_per_hour: int = 4
    handoff_per_hour: int = 5
    read_per_minute: int = 120
    # How many proxies in front of the API append to X-Forwarded-For. 0 trusts no header.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)

    session_ttl_minutes: int = Field(default=60, ge=1, le=24 * 60)
    # Vercel Functions refuse a request body over 4.5 MB before the app sees it.
    upload_max_bytes: int = Field(default=4 * 1024 * 1024, ge=1024)
    upload_max_pages: int = Field(default=300, ge=1)
    upload_max_chunks: int = Field(default=400, ge=1)
    upload_parse_seconds: float = Field(default=60.0, gt=0)

    resend_api_key: SecretStr | None = None
    handoff_to: str | None = None
    handoff_from: str = "Marginalia <onboarding@resend.dev>"
    handoff_max_attempts: int = Field(default=5, ge=1, le=20)

    retention_days: int = Field(default=90, ge=1)

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, value: str | None) -> str | None:
        return normalize_database_url(value)

    @field_validator("admin_token", "maintenance_token")
    @classmethod
    def _long_token(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value():
            return None
        if len(value.get_secret_value()) < 24:
            raise ValueError("tokens must be at least 24 characters")
        return value

    @model_validator(mode="after")
    def _production_rules(self) -> Settings:
        if self.environment == "production":
            if not self.database_url:
                raise ValueError("Production needs a Postgres DATABASE_URL")
            if "localhost" in self.web_origins:
                raise ValueError("Production WEB_ORIGINS must not include localhost")
            if self.llm_provider == "fake" or self.embedder == "hash":
                raise ValueError("Production must not use the fake model or the hash embedder")
            if not self.admin_token or not self.maintenance_token:
                raise ValueError("Production needs ADMIN_TOKEN and MAINTENANCE_TOKEN")
        return self

    @model_validator(mode="after")
    def _serverless_cache(self) -> Settings:
        if self.serverless and self.model_cache_dir is None:
            self.model_cache_dir = Path("/tmp/fastembed")  # noqa: S108 - the host's scratch space
        return self

    @property
    def origins(self) -> list[str]:
        return [origin.strip() for origin in self.web_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def size_label(size: int) -> str:
    """A byte count as readers see it: 4194304 is "4 MB", 1572864 is "1.5 MB"."""
    return f"{size / 1024 / 1024:.1f}".removesuffix(".0") + " MB"


SCRATCH_HF_HOME = "/tmp/huggingface"  # noqa: S108 - the host's scratch space


def use_scratch_space(environ: MutableMapping[str, str]) -> None:
    """On Vercel only /tmp is writable. The model download (huggingface_hub and hf_xet) caches
    and logs under HF_HOME, which defaults to ~/.cache, so it fails there unless moved. Call this
    before anything imports huggingface_hub, which reads HF_HOME once at import."""
    if environ.get("VERCEL"):
        environ.setdefault("HF_HOME", SCRATCH_HF_HOME)
