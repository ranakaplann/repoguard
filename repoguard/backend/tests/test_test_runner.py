import os

import pytest

from app.agent.deps import Deps
from app.agent.nodes import make_run_tests
from app.schemas import TestResult
from app.tools import test_runner
from app.tools.test_runner import run_repo_tests, run_tests_locally
from tests.test_agent import FakeGitHub


def make_project(path, body):
    path.mkdir(parents=True, exist_ok=True)
    (path / "test_sample.py").write_text(body, encoding="utf-8")
    return path


def test_local_run_passes(tmp_path):
    res = run_tests_locally(make_project(tmp_path / "ok", "def test_a():\n    assert 1 + 1 == 2\n"))
    assert res.ran and res.passed and res.summary == "1 passed"


def test_local_run_reports_failures(tmp_path):
    res = run_tests_locally(make_project(tmp_path / "bad", "def test_a():\n    assert False\n"))
    assert res.ran and res.passed is False and "1 failed" in res.summary
    assert "assert False" in res.output_tail


def test_local_run_without_tests(tmp_path):
    (tmp_path / "empty").mkdir()
    res = run_tests_locally(tmp_path / "empty")
    assert res.passed is False and res.summary == "no tests were collected"


def test_local_run_times_out(tmp_path):
    body = "import time\n\ndef test_slow():\n    time.sleep(30)\n"
    res = run_tests_locally(make_project(tmp_path / "slow", body), timeout=2)
    assert res.ran and res.passed is False and "timed out" in res.summary


def test_local_run_does_not_leak_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "super-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    body = ("import os\n\ndef test_env():\n"
            "    assert 'LLM_API_KEY' not in os.environ\n"
            "    assert 'GITHUB_TOKEN' not in os.environ\n")
    res = run_tests_locally(make_project(tmp_path / "env", body))
    assert res.passed, res.output_tail


def test_untrusted_repo_is_not_executed_without_docker(monkeypatch, tmp_path):
    monkeypatch.setattr(test_runner.shutil, "which", lambda _: None)
    called = []
    monkeypatch.setattr(test_runner, "prepare_workspace", lambda *a, **k: called.append(1))
    res = run_repo_tests("evil/repo", "a" * 40, workspace_dir=tmp_path, trusted_repos=("me/mine",))
    assert res.ran is False and "TRUSTED_TEST_REPOS" in res.summary
    assert called == []                                    # nothing was even cloned


def test_trusted_repo_runs_locally_without_docker(monkeypatch, tmp_path):
    project = make_project(tmp_path / "proj", "def test_a():\n    assert True\n")
    monkeypatch.setattr(test_runner.shutil, "which", lambda _: None)
    monkeypatch.setattr(test_runner, "prepare_workspace", lambda repo, sha, base: project)
    res = run_repo_tests("Me/Mine", "a" * 40, workspace_dir=tmp_path, trusted_repos=("me/mine",))
    assert res.ran and res.passed


def test_checkout_failure_is_reported_not_raised(monkeypatch, tmp_path):
    monkeypatch.setattr(test_runner.shutil, "which", lambda _: None)

    def boom(*a, **k):
        raise RuntimeError("git clone failed: repository not found")

    monkeypatch.setattr(test_runner, "prepare_workspace", boom)
    res = run_repo_tests("me/mine", "a" * 40, workspace_dir=tmp_path, trusted_repos=("me/mine",))
    assert res.ran is False and "could not check out" in res.summary


# ------------------------------------------------------------------ agent node
def _state():
    return {"repo": "o/r", "commits": [{"sha": "n" * 40}, {"sha": "o" * 40}], "steps": 2,
            "tool_log": []}


def test_node_tests_the_newest_commit_and_logs_it():
    seen = []

    def fn(repo, sha):
        seen.append((repo, sha))
        return TestResult(ran=True, passed=True, summary="7 passed")

    out = make_run_tests(Deps(github=FakeGitHub([]), run_tests_fn=fn))(_state())
    assert seen == [("o/r", "n" * 40)]
    assert out["test_result"]["passed"] is True
    assert out["tool_log"][-1]["tool"] == "run_tests" and "passed: 7 passed" in out["tool_log"][-1]["summary"]


def test_node_survives_a_crashing_test_runner():
    def fn(repo, sha):
        raise OSError("disk full")

    out = make_run_tests(Deps(github=FakeGitHub([]), run_tests_fn=fn))(_state())
    assert out["test_result"]["ran"] is False and "disk full" in out["test_result"]["summary"]


def test_node_without_configuration():
    out = make_run_tests(Deps(github=FakeGitHub([])))(_state())
    assert out["test_result"]["ran"] is False and "not configured" in out["test_result"]["summary"]
