"""Thin GitHub REST client used by the agent's tools.

Responses that can never change (a commit by full SHA, a file at a full SHA)
are cached on disk, which keeps rate-limit usage and development cost low.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote

import requests

from ..schemas import ChangedFile, CommitDetail, CommitSummary

API_ROOT = "https://api.github.com"
_FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
_REPO = re.compile(r"^(?:https?://github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


class GitHubError(RuntimeError):
    pass


class GitHubRateLimitError(GitHubError):
    def __init__(self, reset_at: int):
        super().__init__(f"GitHub rate limit exhausted; resets at unix time {reset_at}")
        self.reset_at = reset_at


def parse_repo(value: str) -> str:
    """Accept 'owner/name' or a github.com URL and return 'owner/name'."""
    match = _REPO.match(value.strip())
    if not match:
        raise ValueError(f"Not a valid GitHub repository: {value!r}")
    return f"{match.group(1)}/{match.group(2)}"


def _is_full_sha(ref: str) -> bool:
    return bool(_FULL_SHA.match(ref))


class GitHubClient:
    def __init__(
        self,
        token: str | None = None,
        cache_dir: Path | str | None = None,
        session: requests.Session | None = None,
        timeout: int = 30,
    ):
        self.token = token
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.session = session or requests.Session()
        self.timeout = timeout

    # ------------------------------------------------------------------ core
    def _cache_file(self, key: str) -> Path | None:
        if not self.cache_dir:
            return None
        digest = hashlib.sha256(key.encode()).hexdigest()
        return self.cache_dir / digest[:2] / digest

    def _request(
        self,
        path: str,
        *,
        params: dict | None = None,
        accept: str = "application/vnd.github+json",
        cacheable: bool = False,
    ) -> str:
        key = f"{path}|{sorted((params or {}).items())}|{accept}"
        cache_file = self._cache_file(key) if cacheable else None
        if cache_file and cache_file.exists():
            return cache_file.read_text(encoding="utf-8")

        headers = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        resp = self.session.get(
            API_ROOT + path, headers=headers, params=params, timeout=self.timeout
        )
        if resp.status_code in (403, 429) and resp.headers.get("X-RateLimit-Remaining") == "0":
            raise GitHubRateLimitError(int(resp.headers.get("X-RateLimit-Reset", 0)))
        if resp.status_code >= 400:
            raise GitHubError(f"GitHub API {resp.status_code} for {path}: {resp.text[:200]}")

        text = resp.text
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(text, encoding="utf-8")
        return text

    # ----------------------------------------------------------------- tools
    def list_commits(
        self,
        repo: str,
        limit: int = 20,
        branch: str | None = None,
        path: str | None = None,
    ) -> list[CommitSummary]:
        repo = parse_repo(repo)
        per_page = min(100, limit)
        commits: list[CommitSummary] = []
        page = 1
        while len(commits) < limit:
            params: dict = {"per_page": per_page, "page": page}
            if branch:
                params["sha"] = branch
            if path:
                params["path"] = path
            items = json.loads(self._request(f"/repos/{repo}/commits", params=params))
            if not items:
                break
            commits.extend(_to_summary(item) for item in items)
            if len(items) < per_page:
                break
            page += 1
        return commits[:limit]

    def get_commit(self, repo: str, sha: str) -> CommitDetail:
        """Commit metadata plus per-file patches (GitHub returns at most 300 files)."""
        repo = parse_repo(repo)
        data = json.loads(
            self._request(f"/repos/{repo}/commits/{sha}", cacheable=_is_full_sha(sha))
        )
        summary = _to_summary(data)
        stats = data.get("stats", {})
        files = [
            ChangedFile(
                filename=f["filename"],
                status=f.get("status", "modified"),
                additions=f.get("additions", 0),
                deletions=f.get("deletions", 0),
                patch=f.get("patch"),
            )
            for f in data.get("files", [])
        ]
        return CommitDetail(
            **summary.model_dump(),
            additions=stats.get("additions", 0),
            deletions=stats.get("deletions", 0),
            files=files,
        )

    def get_diff(self, repo: str, sha: str) -> str:
        """The full unified diff of a commit as text."""
        repo = parse_repo(repo)
        return self._request(
            f"/repos/{repo}/commits/{sha}",
            accept="application/vnd.github.diff",
            cacheable=_is_full_sha(sha),
        )

    def read_file(self, repo: str, path: str, ref: str) -> str:
        """Raw file content at a given ref (use a full SHA to get caching)."""
        repo = parse_repo(repo)
        return self._request(
            f"/repos/{repo}/contents/{quote(path)}",
            params={"ref": ref},
            accept="application/vnd.github.raw+json",
            cacheable=_is_full_sha(ref),
        )

    def get_file_history(
        self, repo: str, path: str, limit: int = 10, ref: str | None = None
    ) -> list[CommitSummary]:
        """Recent commits that touched a single file."""
        return self.list_commits(repo, limit=limit, branch=ref, path=path)


def _to_summary(item: dict) -> CommitSummary:
    commit = item["commit"]
    author = commit.get("author") or {}
    return CommitSummary(
        sha=item["sha"],
        message=commit.get("message", ""),
        author=author.get("name", "unknown"),
        date=author.get("date", ""),
        url=item.get("html_url", ""),
    )
