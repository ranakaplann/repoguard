"""Run the whole agent on a repo and print the report.

    python scripts/run_agent.py pallets/click --commits 10 --steps 3

Start small (few commits and steps): every step is one LLM call.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agent.deps import Deps  # noqa: E402
from app.agent.graph import run_analysis  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.llm import build_llm  # noqa: E402
from app.tools.github_client import GitHubClient  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo")
    parser.add_argument("--commits", type=int, default=10)
    parser.add_argument("--steps", type=int, default=3)
    args = parser.parse_args()

    s = get_settings()
    deps = Deps(
        github=GitHubClient(s.github_token, s.cache_dir),
        llm=build_llm(s.llm_api_key, s.llm_model, s.llm_provider),
    )
    print("LLM:", "on" if deps.llm else "OFF (heuristic only)")
    report = run_analysis(deps, args.repo, commit_limit=args.commits, max_steps=args.steps)

    print(f"\n{report['repo']}: {report['commits_seen']} commits seen, "
          f"{report['steps_used']} analysed\n")
    for f in report["findings"]:
        print(f"[{f['risk'].upper():6}] {f['commit_sha'][:8]}  {f['title']}")
        print(f"         {f['rationale']}")
        if f.get("suggestion"):
            print(f"         -> {f['suggestion']}")
    print("\nTool log:")
    for entry in report["tool_log"]:
        print(f"  step {entry['step']}: {entry['tool']:<15} {entry['summary']}")


if __name__ == "__main__":
    main()
