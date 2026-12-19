"""Clone a repository and check out a commit so file-based tools can run on it."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .github_client import parse_repo


def _git(args: list[str], cwd: Path | None = None, timeout: int = 300) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()[:300]}")
    return proc.stdout


def prepare_workspace(repo: str, sha: str, base_dir: Path | str) -> Path:
    """Return a working tree of `repo` at `sha`, cloning on first use.

    Public repositories only for now; private repos need credential handling.
    """
    repo = parse_repo(repo)
    dest = Path(base_dir) / repo.replace("/", "__")
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        _git(["clone", "--filter=blob:none", "--no-checkout",
              f"https://github.com/{repo}.git", str(dest)])
    _git(["fetch", "--quiet", "origin", sha], cwd=dest)
    _git(["checkout", "--quiet", "--force", sha], cwd=dest)
    return dest
