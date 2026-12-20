from app.agent.deps import Deps
from app.agent.investigate_tools import MAX_FILE_CHARS, run_tool, valid_path
from app.agent.nodes import make_investigate
from app.schemas import ChangedFile, CommitSummary
from tests.test_agent import FakeGitHub, _detail
from tests.test_agent_llm import FakeLLM


class ToolGitHub(FakeGitHub):
    def __init__(self, details, files=None, fail=False):
        super().__init__(details)
        self.files = files or {}
        self.fail = fail
        self.read_calls = []

    def read_file(self, repo, path, ref):
        self.read_calls.append((path, ref))
        if self.fail:
            raise RuntimeError("404 not found")
        return self.files[path]

    def get_file_history(self, repo, path, limit=10, ref=None):
        return [CommitSummary(sha="abcdef123456", message="Earlier change\nbody",
                              author="Ada", date="2026-01-01T00:00:00Z", url="u")]


def _deps(llm, **kw):
    big = _detail("big", [ChangedFile(filename="app/auth.py", status="modified",
                                      patch="@@ truncated hunk")], additions=30)
    return Deps(github=ToolGitHub([big], **kw), llm=llm)


def _run(deps):
    state = {"repo": "o/r", "queue": ["big"], "steps": 0, "findings": [], "tool_log": []}
    return make_investigate(deps)(state)


FINISH = {"action": "finish", "risk": "high", "title": "Auth bypass",
          "rationale": "Check removed.", "suggestion": "Restore it.", "evidence": ["auth.py:3"]}


def test_model_reads_file_then_finishes():
    llm = FakeLLM({"action": "read_file", "path": "app/auth.py", "reason": "need context"}, FINISH)
    deps = _deps(llm, files={"app/auth.py": "def check(user):\n    return True\n"})
    out = _run(deps)

    assert out["findings"][0]["risk"] == "high"
    assert deps.github.read_calls == [("app/auth.py", "big")]  # read at the commit's sha
    assert "def check(user)" in llm.calls[1][1]                # result fed back to the model
    assert "<observation>" in llm.calls[1][1]                  # and fenced as untrusted
    tools = [e["tool"] for e in out["tool_log"]]
    assert tools == ["read_file", "analyze_commit"]
    assert "1 tool call(s)" in out["tool_log"][-1]["summary"]


def test_file_history_tool():
    llm = FakeLLM({"action": "get_file_history", "path": "app/auth.py"}, FINISH)
    out = _run(_deps(llm))
    assert "abcdef12" in llm.calls[1][1] and "Earlier change" in llm.calls[1][1]
    assert out["tool_log"][0]["tool"] == "get_file_history"


def test_tool_failure_is_reported_to_model_not_fatal():
    llm = FakeLLM({"action": "read_file", "path": "gone.py"}, FINISH)
    out = _run(_deps(llm, fail=True))
    assert "tool error" in llm.calls[1][1]
    assert out["findings"][0]["risk"] == "high"
    assert out["tool_log"][0]["summary"] == "error"


def test_path_traversal_is_rejected_without_calling_github():
    llm = FakeLLM({"action": "read_file", "path": "../../etc/passwd"}, FINISH)
    deps = _deps(llm)
    _run(deps)
    assert deps.github.read_calls == []
    assert "invalid path" in llm.calls[1][1]


def test_tool_budget_is_enforced_and_falls_back():
    reads = [{"action": "read_file", "path": "a.py"}] * 6
    llm = FakeLLM(*reads)
    out = _run(_deps(llm, files={"a.py": "x"}))
    assert len(llm.calls) == 4                        # 3 tool turns + 1 more, then stop
    assert "No LLM analysis" in out["findings"][0]["rationale"]
    assert out["tool_log"][-1]["summary"].startswith("heuristic")
    assert sum(e["tool"] == "read_file" for e in out["tool_log"]) == 3


def test_last_prompt_demands_finish():
    reads = [{"action": "read_file", "path": "a.py"}] * 3 + [FINISH]
    llm = FakeLLM(*reads)
    out = _run(_deps(llm, files={"a.py": "x"}))
    assert "MUST reply with the finish action" in llm.calls[-1][1]
    assert out["findings"][0]["title"] == "Auth bypass"


def test_unknown_action_falls_back():
    out = _run(_deps(FakeLLM({"action": "rm -rf"})))
    assert "unusable action" in out["tool_log"][-1]["summary"]


def _truncated_deps(llm, **kw):
    big = _detail("big", [ChangedFile(filename="app/core.py", status="modified",
                                      patch="+" + "x" * 50_000)], additions=900)
    return Deps(github=ToolGitHub([big], **kw), llm=llm)


def test_truncated_diff_triggers_one_self_check_and_model_reads_file():
    llm = FakeLLM(FINISH, {"action": "read_file", "path": "app/core.py"}, FINISH)
    deps = _truncated_deps(llm, files={"app/core.py": "def f(): pass"})
    out = _run(deps)
    assert "Reviewer note" not in llm.calls[0][1]
    assert "Reviewer note" in llm.calls[1][1]          # second turn carries the nudge
    assert [e["tool"] for e in out["tool_log"]] == ["read_file", "analyze_commit"]
    assert out["findings"][0]["risk"] == "high"


def test_model_may_decline_the_nudge_and_finish_again():
    llm = FakeLLM(FINISH, FINISH)
    out = _run(_truncated_deps(llm))
    assert len(llm.calls) == 2                          # asked once more, then accepted
    assert out["findings"][0]["title"] == "Auth bypass"
    assert "0 tool call(s)" in out["tool_log"][-1]["summary"]


def test_complete_diff_is_not_nudged():
    llm = FakeLLM(FINISH)
    _run(_deps(llm))
    assert len(llm.calls) == 1


def test_valid_path_rules():
    assert valid_path("src/click/core.py")
    for bad in ["", None, "/etc/passwd", "../x", "a/../../b", "a\\b", "x" * 400, 5]:
        assert not valid_path(bad)


def test_large_files_are_truncated():
    gh = ToolGitHub([], files={"big.py": "x" * (MAX_FILE_CHARS + 500)})
    res = run_tool(Deps(github=gh), "o/r", "sha", "read_file", {"path": "big.py"})
    assert res["observation"].endswith("[file truncated]")
    assert len(res["observation"]) < MAX_FILE_CHARS + 50
