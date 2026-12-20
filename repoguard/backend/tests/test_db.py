from sqlalchemy import text

from app.db import RunStore

REPORT = {
    "repo": "o/r", "commits_seen": 2, "steps_used": 2, "test_result": None, "tool_log": [],
    "findings": [
        {"commit_sha": "a" * 40, "risk": "high", "title": "Backdoor", "rationale": "bad",
         "suggestion": "remove", "evidence": ["auth.py:3", "ünïcode ✓"]},
        {"commit_sha": "b" * 40, "risk": "low", "title": "Typo", "rationale": "ok",
         "suggestion": None, "evidence": []},
    ],
}


def test_run_lifecycle_and_report_roundtrip():
    store = RunStore("sqlite://")
    created = store.create_run("r1", "o/r", 10, 5)
    assert created["status"] == "running" and created["created_at"].endswith("Z")

    store.finish_run("r1", REPORT)
    run = store.get_run("r1")
    assert run["status"] == "done" and run["report"] == REPORT   # unicode survives
    assert run["finished_at"] is not None


def test_findings_are_queryable_with_sql():
    store = RunStore("sqlite://")
    store.create_run("r1", "o/r", 10, 5)
    store.finish_run("r1", REPORT)
    with store.engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT commit_sha, risk, title FROM findings WHERE risk = 'high'")).all()
    assert [(r.risk, r.title) for r in rows] == [("high", "Backdoor")]


def test_failed_run_keeps_error():
    store = RunStore("sqlite://")
    store.create_run("r1", "o/r", 10, 5)
    store.fail_run("r1", "GitHub API 404")
    run = store.get_run("r1")
    assert run["status"] == "failed" and run["error"] == "GitHub API 404"


def test_list_runs_newest_first_with_counts():
    store = RunStore("sqlite://")
    store.create_run("old", "o/old", 10, 5)
    store.create_run("new", "o/new", 10, 5)
    store.finish_run("new", REPORT)
    runs = store.list_runs()
    assert [r["id"] for r in runs] == ["new", "old"]
    assert runs[0]["counts"] == {"high": 1, "medium": 0, "low": 1}


def test_unknown_run_is_none():
    assert RunStore("sqlite://").get_run("missing") is None


def test_stale_running_runs_are_failed_on_startup(tmp_path):
    url = f"sqlite:///{tmp_path / 'x.db'}"
    first = RunStore(url)
    first.create_run("r1", "o/r", 10, 5)      # server "crashes" while this is running
    second = RunStore(url)                    # restart
    run = second.get_run("r1")
    assert run["status"] == "failed" and "restarted" in run["error"]
