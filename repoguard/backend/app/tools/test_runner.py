"""Run a repository's tests, as safely as the machine allows.

Order of preference:
  1. Docker: locked-down container (no network, memory/CPU/PID limits, timeout).
  2. Local subprocess, ONLY for repositories you explicitly trust (TRUSTED_TEST_REPOS)
     and only when Docker is not available. Test code is arbitrary code, so it never runs
     locally for an untrusted repository.
  3. Otherwise the step is skipped and the report says why.

Limitation: with the network off, dependencies must already be installed (Docker image
or the current Python environment), so projects with many dependencies may fail to import.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from ..schemas import TestResult
from .github_client import parse_repo
from .semgrep_tool import ToolUnavailableError
from .workspace import prepare_workspace

_PYTEST_SUMMARY = re.compile(r"(\d+ \w+(?:, \d+ \w+)*) in [\d.]+s")
_SAFE_ENV_KEYS = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "TMPDIR", "HOME",
                  "USERPROFILE", "LANG")


def run_tests_in_docker(
    repo_dir: Path | str,
    image: str = "python:3.12-slim",
    command: list[str] | None = None,
    timeout: int = 300,
    memory: str = "1g",
    cpus: str = "1.0",
    network: bool = False,
) -> TestResult:
    if shutil.which("docker") is None:
        raise ToolUnavailableError("docker is not installed or not on PATH")

    name = f"repoguard-{uuid.uuid4().hex[:12]}"
    docker_cmd = [
        "docker", "run", "--rm", "--name", name,
        "--memory", memory, "--cpus", cpus, "--pids-limit", "256",
        "-v", f"{Path(repo_dir).resolve()}:/work",
        "-w", "/work",
    ]
    if not network:
        docker_cmd += ["--network", "none"]
    docker_cmd += [image, *(command or ["python", "-m", "pytest", "-x", "-q"])]

    try:
        proc = subprocess.run(
            docker_cmd, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        return TestResult(ran=True, passed=False, summary=f"timed out after {timeout}s")

    output = proc.stdout + proc.stderr
    return TestResult(
        ran=True,
        passed=proc.returncode == 0,
        exit_code=proc.returncode,
        summary=parse_pytest_summary(output),
        output_tail=output[-2000:],
    )


def run_tests_locally(repo_dir: Path | str, timeout: int = 180) -> TestResult:
    """Run pytest in a subprocess with a minimal environment (no API keys or tokens)."""
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"]
    try:
        proc = subprocess.run(cmd, cwd=str(repo_dir), env=env, capture_output=True,
                              text=True, timeout=timeout, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return TestResult(ran=True, passed=False, summary=f"timed out after {timeout}s")

    output = proc.stdout + proc.stderr
    summary = parse_pytest_summary(output)
    if not summary:
        summary = "no tests were collected" if proc.returncode == 5 else f"exit code {proc.returncode}"
    return TestResult(ran=True, passed=proc.returncode == 0, exit_code=proc.returncode,
                      summary=summary, output_tail=output[-2000:])


def run_repo_tests(
    repo: str,
    sha: str,
    *,
    workspace_dir: Path | str,
    trusted_repos: tuple[str, ...] = (),
    timeout: int = 180,
) -> TestResult:
    """Check out `repo` at `sha` and run its tests using the safest available method."""
    repo = parse_repo(repo)
    has_docker = shutil.which("docker") is not None
    if not has_docker and repo.lower() not in trusted_repos:
        return TestResult(
            ran=False,
            summary=("skipped: Docker is not available and this repository is not listed in "
                     "TRUSTED_TEST_REPOS, so its test code was not executed"),
        )
    try:
        work = prepare_workspace(repo, sha, workspace_dir)
    except Exception as exc:
        return TestResult(ran=False, summary=f"could not check out the repository: {str(exc)[:200]}")
    if has_docker:
        return run_tests_in_docker(work, timeout=timeout)
    return run_tests_locally(work, timeout=timeout)


def parse_pytest_summary(output: str) -> str:
    matches = _PYTEST_SUMMARY.findall(output)
    return matches[-1] if matches else ""
