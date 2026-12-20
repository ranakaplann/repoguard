"""Build the agent's dependencies from settings (shared by the API and the scripts)."""

from __future__ import annotations

from functools import partial

from .agent.deps import Deps
from .config import Settings
from .llm import build_llm
from .tools.github_client import GitHubClient
from .tools.test_runner import run_repo_tests


def build_deps(settings: Settings) -> Deps:
    return Deps(
        github=GitHubClient(settings.github_token, settings.cache_dir),
        llm=build_llm(settings.llm_api_key, settings.llm_model, settings.llm_provider),
        run_tests_fn=partial(
            run_repo_tests,
            workspace_dir=settings.workspace_dir,
            trusted_repos=settings.trusted_test_repos,
        ),
    )
