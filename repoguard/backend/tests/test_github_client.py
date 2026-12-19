import pytest

from app.tools.github_client import (
    GitHubClient,
    GitHubError,
    GitHubRateLimitError,
    parse_repo,
)
from tests.conftest import FakeResponse, FakeSession, commit_json


def test_parse_repo_variants():
    assert parse_repo("owner/name") == "owner/name"
    assert parse_repo("https://github.com/owner/name") == "owner/name"
    assert parse_repo("https://github.com/owner/name.git") == "owner/name"
    assert parse_repo("https://github.com/owner/name/") == "owner/name"
    with pytest.raises(ValueError):
        parse_repo("not a repo")


def test_list_commits_parses_and_sends_auth():
    session = FakeSession(FakeResponse([commit_json("1" * 40), commit_json("2" * 40)]))
    gh = GitHubClient(token="tok", session=session)
    commits = gh.list_commits("o/r", limit=2)
    assert [c.sha[0] for c in commits] == ["1", "2"]
    assert commits[0].author == "Ada"
    assert session.calls[0]["headers"]["Authorization"] == "Bearer tok"
    assert session.calls[0]["params"]["per_page"] == 2


def test_get_commit_maps_files():
    files = [{"filename": "a.py", "status": "modified", "additions": 3,
              "deletions": 1, "patch": "@@ -1 +1 @@"}]
    gh = GitHubClient(session=FakeSession(FakeResponse(commit_json(files=files))))
    detail = gh.get_commit("o/r", "a" * 40)
    assert detail.additions == 3 and detail.files[0].filename == "a.py"


def test_full_sha_responses_are_cached(tmp_path):
    sha = "b" * 40
    session = FakeSession(FakeResponse(commit_json(sha, files=[])))
    gh = GitHubClient(session=session, cache_dir=tmp_path)
    gh.get_commit("o/r", sha)
    gh.get_commit("o/r", sha)  # would pop from an empty list if it hit the network
    assert len(session.calls) == 1


def test_branch_refs_are_not_cached(tmp_path):
    session = FakeSession(FakeResponse("v1"), FakeResponse("v2"))
    gh = GitHubClient(session=session, cache_dir=tmp_path)
    assert gh.read_file("o/r", "x.py", "main") == "v1"
    assert gh.read_file("o/r", "x.py", "main") == "v2"


def test_rate_limit_raises():
    resp = FakeResponse({"message": "rate limited"}, status=403,
                        headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "123"})
    gh = GitHubClient(session=FakeSession(resp))
    with pytest.raises(GitHubRateLimitError) as exc:
        gh.list_commits("o/r")
    assert exc.value.reset_at == 123


def test_http_error_raises():
    gh = GitHubClient(session=FakeSession(FakeResponse("nope", status=404)))
    with pytest.raises(GitHubError):
        gh.get_diff("o/r", "abc")
