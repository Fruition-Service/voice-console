"""Runtime settings, read from the environment (and `.env` in local dev)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["local", "test", "staging", "production"] = "local"
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://orchestrator:orchestrator@localhost:5432/orchestrator"
    redis_url: str = "redis://localhost:6379/0"

    elevenlabs_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    embedding_api_key: SecretStr | None = None  # OpenAI key for embeddings (ADR-024)
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    embedding_api_base: str = "https://api.openai.com/v1"

    # Outside production, calls may only go to these E.164 numbers (PRD FR-7.5, NFR-9).
    allowed_test_numbers: list[str] = Field(default_factory=list)

    decision_deadline_ms: int = 800

    # decide_next_step (docs/specs/decision-engine.md). Groq only labels objections/questions.
    groq_model: str = "llama-3.1-8b-instant"
    groq_timeout_ms: int = 450
    # Per-tenant shared secret the ElevenLabs tool sends as X-Tool-Secret, e.g.
    # TOOL_SECRETS='{"client-a": "long-random-string"}'. Optional in local/test only.
    tool_secrets: dict[str, SecretStr] = Field(default_factory=dict)

    # Browser test calls (ADR-020). Per-pack agent ids can also go in tenant.yaml `agents`.
    elevenlabs_agent_id: str | None = None
    elevenlabs_api_base: str = "https://api.elevenlabs.io"

    # Admin endpoints (lead import). Optional in local/test, required elsewhere.
    admin_api_key: SecretStr | None = None

    # Console login. Required outside local/test; a fixed dev secret is used locally.
    session_secret: SecretStr | None = None
    cookie_secure: bool = False  # true behind HTTPS

    tenants_dir: str = "tenants"
    packs_dir: str = "packs"
    markets_dir: str = "markets"
    use_worker: bool = True


LOCAL_DEV_SESSION_SECRET = "local-dev-only-session-secret"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def session_secret(settings: Settings) -> str:
    if settings.session_secret is not None:
        return settings.session_secret.get_secret_value()
    if settings.app_env in ("local", "test"):
        return LOCAL_DEV_SESSION_SECRET
    raise RuntimeError("SESSION_SECRET must be set outside local/test")
