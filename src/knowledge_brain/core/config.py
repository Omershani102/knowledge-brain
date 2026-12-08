"""The one place settings and secrets are read from: the environment or .env.

A missing required value fails at startup. SecretStr keeps secrets out of prints and logs.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Secrets
    anthropic_api_key: SecretStr
    voyage_api_key: SecretStr
    # A secret too: the URL carries the database password.
    database_url: SecretStr

    # Haiku for every call; a task moves to Sonnet only after a measured failure (maintenance/spec.md T-8).
    claude_model: str = "claude-haiku-5-5"
    embedding_model: str = "voyage-3.5"
    embedding_dimensions: int = 1024

    # Hybrid, top 10: the only setting that found every expected article with a margin (evals/retrieval_check.py).
    search_method: Literal["semantic", "keyword", "hybrid"] = "hybrid"
    search_k: int = 10
    # The agent's search: every answering article was in the top 3; 5 leaves a margin (evals/answer_retrieval_check.py).
    answer_search_k: int = 5

    # Relative to the repo root, or /app in the container.
    articles_path: str = "data/taskflow-kb-articles.json"
    changes_path: str = "data/taskflow-product-changes.csv"
    # Served only if the folder exists.
    web_dist_path: str = "web/dist"

    # Short enough for a demo.
    release_notes_interval_seconds: int = 60
    channel_check_seconds: int = 30
    # Read over HTTP like a real channel, though the mock lives in this app.
    release_notes_url: str = "http://localhost:8000/release-notes"


@lru_cache
def get_settings() -> Settings:
    """Read the settings once, on first use, and reuse them."""
    return Settings()
