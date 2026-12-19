import pytest

from app.agent.deps import Deps
from app.agent.nodes import (
    make_fetch_commits,
    make_investigate,
    make_report,
    make_triage,
    risk_score,
    route_investigation,
)
from app.schemas import ChangedFile, CommitDetail, CommitSummary


def _detail(sha, files, additions=1, deletions=0, message="msg"):
    return CommitDetail(sha=sha, message=message, author="a", date="d", url="u",
                        additions=additions, deletions=deletions, files=files)


class FakeGitHub:
    def __init__(self, details):
        self.details = {d.sha: d for d in details}

    def list_commits(self, repo, limit=20, **_):
        return [CommitSummary(**{k: getattr(d, k) for k in
                                 ("sha", "message", "author", "date", "url")})
                for d in self.details.values()][:limit]

    def get_commit(self, repo, sha):
        return self.details[sha]


def _deps():
    small = _detail("small", [ChangedFile(filename="tests/test_a.py", status="modified")])
    big = _detail("big", [ChangedFile(filename="app/auth.py", status="modified")] * 3,
                  additions=300, deletions=50)
    return Deps(github=FakeGitHub([small, big]))


def test_risk_score_flags_sensitive_untested_source():
    risky = _detail("x", [ChangedFile(filename="app/auth.py", status="modified")], additions=10)
    safe = _detail("y", [ChangedFile(filename="tests/test_a.py", status="modified")], additions=10)
    assert risk_score(risky) > risk_score(safe)


def test_triage_ranks_riskiest_first():
    deps = _deps()
    state = make_fetch_commits(deps)({"repo": "o/r", "commit_limit": 10})
    state = {"repo": "o/r", **state}
    update = make_triage(deps)(state)
    assert update["queue"][0] == "big"


def test_route_respects_step_budget_and_queue():
    assert route_investigation({"queue": ["a"], "steps": 0, "max_steps": 3}) == "investigate"
    assert route_investigation({"queue": ["a"], "steps": 3, "max_steps": 3}) == "run_tests"
    assert route_investigation({"queue": [], "steps": 0, "max_steps": 3}) == "run_tests"


def test_manual_loop_produces_sorted_report():
    deps = _deps()
    state = {"repo": "o/r", "commit_limit": 10, "max_steps": 10}
    state.update(make_fetch_commits(deps)(state))
    state.update(make_triage(deps)(state))
    while route_investigation(state) == "investigate":
        state.update(make_investigate(deps)(state))
    state.update(make_report(deps)(state))

    findings = state["report"]["findings"]
    assert state["steps"] == 2 and len(findings) == 2
    assert findings[0]["commit_sha"] == "big"  # highest risk first


def test_full_langgraph_run():
    pytest.importorskip("langgraph")
    from app.agent.graph import run_analysis

    report = run_analysis(_deps(), "o/r", commit_limit=10, max_steps=10)
    assert report["steps_used"] == 2
    assert report["test_result"]["ran"] is False
