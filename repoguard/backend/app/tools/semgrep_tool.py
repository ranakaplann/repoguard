"""Semgrep wrapper: run static analysis on a checked-out working tree."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ..schemas import SemgrepFinding, SemgrepResult


class ToolUnavailableError(RuntimeError):
    pass


def run_semgrep(
    paths: list[str],
    cwd: Path | str,
    config: str = "auto",
    timeout: int = 180,
) -> SemgrepResult:
    """Scan `paths` (relative to `cwd`) and return parsed findings.

    `config="auto"` downloads rules from the Semgrep registry (needs network).
    For offline or reproducible runs pass a local rules file/folder instead.
    """
    if not paths:
        return SemgrepResult()
    if shutil.which("semgrep") is None:
        raise ToolUnavailableError(
            "semgrep is not installed (pip install semgrep; on Windows use WSL or Docker)"
        )

    cmd = [
        "semgrep", "scan",
        "--config", config,
        "--json", "--quiet",
        "--metrics", "off",
        *paths,
    ]
    proc = subprocess.run(
        cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout
    )
    return parse_semgrep_output(proc.stdout, proc.returncode, proc.stderr)


def parse_semgrep_output(stdout: str, returncode: int, stderr: str = "") -> SemgrepResult:
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return SemgrepResult(
            errors=[f"semgrep exited {returncode} with unparsable output: {stderr[:300]}"]
        )

    findings = [
        SemgrepFinding(
            rule_id=r.get("check_id", "unknown"),
            path=r.get("path", ""),
            line=r.get("start", {}).get("line", 0),
            severity=r.get("extra", {}).get("severity", "INFO"),
            message=r.get("extra", {}).get("message", ""),
        )
        for r in data.get("results", [])
    ]
    errors = [e.get("message", str(e)) for e in data.get("errors", [])]
    return SemgrepResult(findings=findings, errors=errors)
