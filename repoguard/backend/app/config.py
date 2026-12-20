"""Application settings, read from environment variables (and .env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # python-dotenv is optional at import time
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


@dataclass(frozen=True)
class Settings:
    github_token: str | None
    cache_dir: Path
    workspace_dir: Path
    llm_api_key: str | None = None
    llm_model: str = "gemini-3.5-flash-lite"
    llm_provider: str = "gemini"
    # SQLite file by default; set DATABASE_URL to use Microsoft SQL Server instead.
    database_url: str = "sqlite:///repoguard.db"
    # Repos whose tests may run directly on this machine when Docker is unavailable.
    trusted_test_repos: tuple[str, ...] = ()


def _split(value: str) -> tuple[str, ...]:
    return tuple(v.strip().lower() for v in value.split(",") if v.strip())


def get_settings() -> Settings:
    return Settings(
        github_token=os.environ.get("GITHUB_TOKEN") or None,
        cache_dir=Path(os.environ.get("CACHE_DIR", ".cache/github")),
        workspace_dir=Path(os.environ.get("WORKSPACE_DIR", "workspaces")),
        llm_api_key=os.environ.get("LLM_API_KEY") or None,
        llm_model=os.environ.get("LLM_MODEL", "gemini-3.5-flash-lite"),
        llm_provider=os.environ.get("LLM_PROVIDER", "gemini"),
        database_url=os.environ.get("DATABASE_URL") or "sqlite:///repoguard.db",
        trusted_test_repos=_split(os.environ.get("TRUSTED_TEST_REPOS", "")),
    )
