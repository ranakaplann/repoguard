"""Run a repository's tests inside a locked-down Docker container.

Untrusted code must never run directly on the host. The container gets no
network by default, capped memory/CPU/PIDs, and a hard timeout.

Limitation: with the network off, dependencies must already be in the image.
A later iteration can build a per-repo image (network on) and then run the
tests (network off).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import uuid
from pathlib import Path

from ..schemas import TestResult
from .semgrep_tool import ToolUnavailableError

_PYTEST_SUMMARY = re.compile(r"(\d+ \w+(?:, \d+ \w+)*) in [\d.]+s")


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


def parse_pytest_summary(output: str) -> str:
    matches = _PYTEST_SUMMARY.findall(output)
    return matches[-1] if matches else ""
