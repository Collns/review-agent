"""Settings from environment variables (ARCHITECTURE.md §11).

Secrets (private keys, webhook secrets, Claude API keys) are NOT settings here:
in Azure they are read from Key Vault via managed identity; locally they come
from `.env`. A Key Vault loader is added at build step 6.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    review_app_id: int | None = None
    setup_app_id: int | None = None
    key_vault_url: str | None = None
    storage_account_url: str | None = None
    storage_connection_string: str | None = None  # local Azurite only
    review_queue: str = "review-jobs"
    setup_queue: str = "setup-jobs"
    claude_model: str | None = None
    max_agent_turns: int = 20
    onboarding_max_attempts: int = 3
    check_run_name: str = "AI Review"


def get_settings() -> Settings:
    return Settings()
