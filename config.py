"""Configuration. All secrets come from environment variables only."""
from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Middleware auth (the key the Custom GPT sends as X-API-Key) ---
    api_keys: str = ""  # comma-separated; allows rotation

    # --- Politeness / identification for open APIs ---
    contact_email: str = "you@example.ac.za"  # OpenAlex + Crossref polite pool
    user_agent: str = "DissertationResearchAPI/1.0"

    # --- Optional upstream keys (feature-flag the connectors) ---
    ted_api_key: str = ""          # EU procurement (TED) - optional
    core_api_key: str = ""         # CORE open-access full text - optional

    # --- Behaviour ---
    upstream_timeout_seconds: float = 12.0
    max_results_cap: int = 25
    allowed_origins: str = "https://chat.openai.com,https://chatgpt.com"
    log_level: str = "INFO"

    @property
    def api_key_set(self) -> set:
        return {k.strip() for k in self.api_keys.split(",") if k.strip()}

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
