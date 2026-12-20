import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402

REPORT = {
    "repo": "o/r", "commits_seen": 3, "steps_used": 1, "test_result": None, "tool_log": [],
    "findings": [{"commit_sha": "a" * 40, "risk": "high", "title": "t", "rationale": "r",
                  "suggestion": None, "evidence": []}],
}


@pytest.fixture()
def client(monkeypatch):
    main._RUNS.clear()
    return TestClient(main.app)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_index_page_is_served(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "RepoGuard" in res.text and "/vendor/react.production.min.js" in res.text


def test_vendor_files_are_served(client):
    assert client.get("/vendor/htm.umd.js").status_code == 200


def test_invalid_repo_is_rejected(client):
    res = client.post("/analyses", json={"repo": "not a repo"})
    assert res.status_code == 422


def test_limits_are_validated(client):
    assert client.post("/analyses", json={"repo": "o/r", "commit_limit": 0}).status_code == 422
    assert client.post("/analyses", json={"repo": "o/r", "max_steps": 999}).status_code == 422


def test_analysis_runs_and_result_is_readable(client, monkeypatch):
    seen = {}

    def fake_run(deps, repo, commit_limit, max_steps):
        seen.update(repo=repo, commit_limit=commit_limit, max_steps=max_steps)
        return REPORT

    monkeypatch.setattr(main, "run_analysis", fake_run)
    created = client.post("/analyses", json={"repo": "https://github.com/o/r", "commit_limit": 4,
                                             "max_steps": 2})
    assert created.status_code == 202
    assert created.json()["repo"] == "o/r" and created.json()["status"] == "running"

    done = client.get(f"/analyses/{created.json()['id']}").json()  # background task already ran
    assert done["status"] == "done" and done["report"] == REPORT
    assert seen == {"repo": "o/r", "commit_limit": 4, "max_steps": 2}


def test_failed_analysis_reports_error(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("GitHub exploded")

    monkeypatch.setattr(main, "run_analysis", boom)
    run_id = client.post("/analyses", json={"repo": "o/r"}).json()["id"]
    run = client.get(f"/analyses/{run_id}").json()
    assert run["status"] == "failed" and "GitHub exploded" in run["error"]


def test_unknown_analysis_is_404(client):
    assert client.get("/analyses/nope").status_code == 404
