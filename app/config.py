"""Central settings loaded from environment / .env (never hardcode secrets)."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for GuardRailBench."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    groq_api_key: str = ""
    gemini_api_key: str = ""
    guard_model: str = "meta-llama/llama-prompt-guard-2-86m"
    chat_model: str = "openai/gpt-oss-20b"

    # Injection thresholds: >= block -> blocked; [ambiguous_low, block) -> ask classifier
    injection_block_threshold: float = 0.50
    injection_ambiguous_low: float = 0.20
    remote_guard_timeout_s: float = 1.5

    # PII
    use_presidio: bool = True
    ner_min_score: float = 0.6

    max_prompt_chars: int = 20000
    db_path: str = "traces.db"
    cache_ttl_s: int = 3600


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
