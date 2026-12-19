"""Dependencies injected into the agent nodes (makes them easy to fake in tests)."""

from __future__ import annotations

from dataclasses import dataclass

from ..llm import LLMClient
from ..tools.github_client import GitHubClient


@dataclass
class Deps:
    github: GitHubClient
    llm: LLMClient | None = None  # None -> nodes fall back to the heuristic
    # TODO: workspace dir, semgrep/test runner configuration
