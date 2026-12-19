"""State carried through the LangGraph workflow.

Everything the agent observes ends up here, so the final report can also show
*what the agent did* (tool_log), not just what it found.
"""

from __future__ import annotations

from typing import TypedDict


class AgentState(TypedDict, total=False):
    # inputs
    repo: str
    commit_limit: int
    max_steps: int  # hard cap on investigate iterations (cost / runaway protection)

    # working data
    commits: list[dict]        # CommitSummary dicts
    queue: list[str]           # SHAs still to investigate, riskiest first
    steps: int                 # investigate iterations used so far

    # outputs
    findings: list[dict]       # Finding dicts
    tool_log: list[dict]       # {"step", "tool", "args", "summary"}
    test_result: dict | None   # TestResult dict
    report: dict | None
