"""Dependencies injected into the agent nodes (makes them easy to fake in tests)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..llm import LLMClient
from ..schemas import TestResult
from ..tools.github_client import GitHubClient


@dataclass
class Deps:
    github: GitHubClient
    llm: LLMClient | None = None  # None -> nodes fall back to the heuristic
    # (repo, sha) -> TestResult; None -> the run_tests step is reported as not configured
    run_tests_fn: Callable[[str, str], TestResult] | None = None
