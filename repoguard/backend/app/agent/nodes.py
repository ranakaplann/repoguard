"""Graph nodes.

Each `make_*` factory closes over `Deps` and returns a plain function
`state -> partial state update`, so nodes can be unit-tested without LangGraph.

`triage` and `investigate` use the LLM when `deps.llm` is set. If the LLM is
missing, fails, or returns something unusable, they fall back to the simple
heuristic so one bad model answer never kills a whole analysis. The tool_log
records which mode was used.

Still TODO: let the model choose tools (read_file, get_file_history, run_semgrep)
inside `investigate` instead of only reading the commit's patch.
"""

from __future__ import annotations

from ..schemas import Finding, RiskLevel, TestResult
from .deps import Deps
from .prompts import (
    SYSTEM_PROMPT,
    build_investigate_prompt,
    build_triage_prompt,
    shorten,
)
from .state import AgentState

TRIAGE_TOP_K = 5
_SENSITIVE_HINTS = ("auth", "security", "password", "token", "secret", "config",
                    "migration", "payment", "crypto", "permission")


def risk_score(detail) -> int:
    """Cheap heuristic risk score for a CommitDetail (also the LLM fallback)."""
    changed_lines = detail.additions + detail.deletions
    names = [f.filename.lower() for f in detail.files]
    touches_tests = any("test" in n for n in names)
    touches_source = any(n.endswith(".py") and "test" not in n for n in names)

    score = changed_lines + 10 * len(names)
    if any(h in n for n in names for h in _SENSITIVE_HINTS):
        score += 50
    if touches_source and not touches_tests:
        score += 30
    return score


def _level(score: int) -> RiskLevel:
    if score >= 200:
        return RiskLevel.HIGH
    if score >= 80:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


def make_fetch_commits(deps: Deps):
    def fetch_commits(state: AgentState) -> dict:
        commits = deps.github.list_commits(state["repo"], limit=state.get("commit_limit", 20))
        return {
            "commits": [c.model_dump() for c in commits],
            "steps": 0,
            "findings": [],
            "tool_log": [{
                "step": 0, "tool": "list_commits",
                "args": {"repo": state["repo"]},
                "summary": f"{len(commits)} commits fetched",
            }],
        }

    return fetch_commits


# --------------------------------------------------------------------- triage
def _llm_triage(llm, commits: list[dict], details: dict) -> dict[str, float]:
    """Ask the model to rate every commit 0-10. Returns {sha: risk}."""
    items = []
    for i, c in enumerate(commits, start=1):
        d = details[c["sha"]]
        items.append({
            "id": i,
            "message": shorten(c["message"]),
            "files": len(d.files),
            "additions": d.additions,
            "deletions": d.deletions,
            "filenames": [f.filename for f in d.files[:8]],
        })

    data = llm.generate_json(SYSTEM_PROMPT, build_triage_prompt(items))
    ratings = data.get("ratings") if isinstance(data, dict) else None
    if not isinstance(ratings, list):
        raise ValueError("triage answer has no 'ratings' list")

    scores: dict[str, float] = {}
    for r in ratings:
        try:
            idx, risk = int(r["id"]), float(r["risk"])
        except (KeyError, TypeError, ValueError):
            continue  # skip malformed entries
        if 1 <= idx <= len(commits):  # ignore ids the model made up
            scores[commits[idx - 1]["sha"]] = max(0.0, min(10.0, risk))
    if not scores:
        raise ValueError("triage answer contained no usable ratings")
    return scores


def make_triage(deps: Deps):
    def triage(state: AgentState) -> dict:
        repo, commits = state["repo"], state["commits"]
        details = {c["sha"]: deps.github.get_commit(repo, c["sha"]) for c in commits}
        heuristic = {sha: risk_score(d) for sha, d in details.items()}

        mode, note = "heuristic", ""
        llm_scores: dict[str, float] = {}
        if deps.llm is not None:
            try:
                llm_scores = _llm_triage(deps.llm, commits, details)
                mode = "llm"
            except Exception as exc:  # network, bad JSON, bad shape: never fatal
                note = f" (LLM failed: {type(exc).__name__}: {str(exc)[:120]})"

        # Primary key: LLM risk (unrated commits count as 0). Tie-break: heuristic.
        ranked = sorted(
            details,
            key=lambda sha: (llm_scores.get(sha, 0.0), heuristic[sha]),
            reverse=True,
        )
        queue = ranked[:TRIAGE_TOP_K]
        log = state.get("tool_log", []) + [{
            "step": 0, "tool": "triage", "args": {"mode": mode},
            "summary": f"{mode}: queued {len(queue)} of {len(ranked)} commits{note}",
        }]
        return {"queue": queue, "tool_log": log}

    return triage


# ---------------------------------------------------------------- investigate
def _heuristic_finding(sha: str, detail, note: str = "") -> Finding:
    score = risk_score(detail)
    return Finding(
        commit_sha=sha,
        risk=_level(score),
        title=detail.message.splitlines()[0][:100] if detail.message else sha[:8],
        rationale=(f"Heuristic score {score}: {len(detail.files)} files, "
                   f"+{detail.additions}/-{detail.deletions} lines. "
                   f"No LLM analysis{note}."),
    )


def _llm_finding(llm, sha: str, detail) -> Finding:
    data = llm.generate_json(SYSTEM_PROMPT, build_investigate_prompt(detail))
    if not isinstance(data, dict):
        raise ValueError("investigate answer is not a JSON object")

    evidence = data.get("evidence") or []
    if not isinstance(evidence, list):
        evidence = [str(evidence)]
    suggestion = data.get("suggestion")
    return Finding(
        commit_sha=sha,
        risk=str(data.get("risk", "")).strip().lower(),  # validated by the enum
        title=str(data.get("title") or detail.message.splitlines()[0] or sha[:8])[:150],
        rationale=str(data.get("rationale", "")),
        suggestion=str(suggestion) if suggestion else None,
        evidence=[str(e) for e in evidence][:10],
    )


def make_investigate(deps: Deps):
    def investigate(state: AgentState) -> dict:
        queue = list(state["queue"])
        sha = queue.pop(0)
        detail = deps.github.get_commit(state["repo"], sha)
        step = state.get("steps", 0) + 1

        mode, note = "heuristic", ""
        finding = None
        if deps.llm is not None:
            try:
                finding = _llm_finding(deps.llm, sha, detail)
                mode = "llm"
            except Exception as exc:  # includes pydantic ValidationError
                note = f" (LLM failed: {type(exc).__name__})"
        if finding is None:
            finding = _heuristic_finding(sha, detail, note)

        log = state.get("tool_log", []) + [{
            "step": step, "tool": "analyze_commit", "args": {"sha": sha, "mode": mode},
            "summary": f"{mode}: risk={finding.risk.value}{note}",
        }]
        return {
            "queue": queue,
            "steps": step,
            "findings": state.get("findings", []) + [finding.model_dump(mode="json")],
            "tool_log": log,
        }

    return investigate


def route_investigation(state: AgentState) -> str:
    """Loop while there is work left AND the step budget is not exhausted."""
    if state.get("queue") and state.get("steps", 0) < state.get("max_steps", 10):
        return "investigate"
    return "run_tests"


def make_run_tests(deps: Deps):
    def run_tests(state: AgentState) -> dict:
        # TODO: prepare_workspace(...) at the newest commit, then run_tests_in_docker(...)
        result = TestResult(ran=False, summary="test execution not wired up yet")
        return {"test_result": result.model_dump()}

    return run_tests


def make_report(deps: Deps):
    def report(state: AgentState) -> dict:
        order = {"high": 0, "medium": 1, "low": 2}
        findings = sorted(state.get("findings", []), key=lambda f: order[f["risk"]])
        return {
            "report": {
                "repo": state["repo"],
                "commits_seen": len(state.get("commits", [])),
                "steps_used": state.get("steps", 0),
                "findings": findings,
                "test_result": state.get("test_result"),
                "tool_log": state.get("tool_log", []),
            }
        }

    return report
