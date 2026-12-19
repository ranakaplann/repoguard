"""LangGraph workflow:

    fetch_commits -> triage -> investigate (loop) -> run_tests -> report
"""

from __future__ import annotations

from .deps import Deps
from .nodes import (
    make_fetch_commits,
    make_investigate,
    make_report,
    make_run_tests,
    make_triage,
    route_investigation,
)
from .state import AgentState


def build_graph(deps: Deps):
    # Imported lazily so the nodes stay importable/testable without langgraph.
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(AgentState)
    g.add_node("fetch_commits", make_fetch_commits(deps))
    g.add_node("triage", make_triage(deps))
    g.add_node("investigate", make_investigate(deps))
    g.add_node("run_tests", make_run_tests(deps))
    g.add_node("report", make_report(deps))

    g.add_edge(START, "fetch_commits")
    g.add_edge("fetch_commits", "triage")
    g.add_conditional_edges("triage", route_investigation,
                            {"investigate": "investigate", "run_tests": "run_tests"})
    g.add_conditional_edges("investigate", route_investigation,
                            {"investigate": "investigate", "run_tests": "run_tests"})
    g.add_edge("run_tests", "report")
    g.add_edge("report", END)
    return g.compile()


def run_analysis(deps: Deps, repo: str, commit_limit: int = 20, max_steps: int = 10) -> dict:
    graph = build_graph(deps)
    final = graph.invoke(
        {"repo": repo, "commit_limit": commit_limit, "max_steps": max_steps},
        # each loop iteration is one graph step; leave headroom for the other nodes
        config={"recursion_limit": max_steps + 20},
    )
    return final["report"]
