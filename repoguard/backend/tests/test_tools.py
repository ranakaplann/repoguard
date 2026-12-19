import json
import subprocess

import pytest

from app.tools import semgrep_tool, test_runner
from app.tools.semgrep_tool import ToolUnavailableError, parse_semgrep_output, run_semgrep

SEMGREP_JSON = json.dumps({
    "results": [{
        "check_id": "python.lang.security.audit.eval-detected",
        "path": "app/x.py",
        "start": {"line": 12},
        "extra": {"severity": "ERROR", "message": "eval is dangerous"},
    }],
    "errors": [{"message": "could not parse y.py"}],
})


def test_parse_semgrep_output():
    result = parse_semgrep_output(SEMGREP_JSON, 0)
    assert result.findings[0].line == 12
    assert result.findings[0].severity == "ERROR"
    assert result.errors == ["could not parse y.py"]


def test_parse_semgrep_garbage_reports_error():
    result = parse_semgrep_output("not json", 2, "boom")
    assert not result.findings and "unparsable" in result.errors[0]


def test_run_semgrep_without_binary(monkeypatch):
    monkeypatch.setattr(semgrep_tool.shutil, "which", lambda _: None)
    with pytest.raises(ToolUnavailableError):
        run_semgrep(["a.py"], cwd=".")


def test_run_semgrep_with_fake_process(monkeypatch):
    monkeypatch.setattr(semgrep_tool.shutil, "which", lambda _: "/usr/bin/semgrep")
    monkeypatch.setattr(
        semgrep_tool.subprocess, "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, SEMGREP_JSON, ""),
    )
    assert len(run_semgrep(["app/x.py"], cwd=".").findings) == 1


def test_run_semgrep_no_paths_short_circuits():
    assert run_semgrep([], cwd=".").findings == []


def test_parse_pytest_summary():
    out = "....F\n1 failed, 4 passed in 0.31s\n"
    assert test_runner.parse_pytest_summary(out) == "1 failed, 4 passed"
    assert test_runner.parse_pytest_summary("garbage") == ""


def test_docker_command_is_sandboxed(monkeypatch, tmp_path):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, "2 passed in 0.01s", "")

    monkeypatch.setattr(test_runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(test_runner.subprocess, "run", fake_run)

    result = test_runner.run_tests_in_docker(tmp_path)
    cmd = captured["cmd"]
    assert result.passed and result.summary == "2 passed"
    assert "--network" in cmd and cmd[cmd.index("--network") + 1] == "none"
    assert "--memory" in cmd and "--pids-limit" in cmd


def test_docker_timeout_kills_container(monkeypatch, tmp_path):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[1] == "run":
            raise subprocess.TimeoutExpired(cmd, 1)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(test_runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(test_runner.subprocess, "run", fake_run)

    result = test_runner.run_tests_in_docker(tmp_path, timeout=1)
    assert result.passed is False and "timed out" in result.summary
    assert calls[-1][:3] == ["docker", "rm", "-f"]
