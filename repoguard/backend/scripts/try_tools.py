"""Manually exercise the tools against a real repository.

    python scripts/try_tools.py owner/name --limit 5
    python scripts/try_tools.py owner/name --limit 5 --semgrep
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.tools.github_client import GitHubClient  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--semgrep", action="store_true",
                        help="clone the newest commit and run Semgrep on its changed files")
    args = parser.parse_args()

    settings = get_settings()
    gh = GitHubClient(settings.github_token, settings.cache_dir)

    commits = gh.list_commits(args.repo, limit=args.limit)
    for c in commits:
        print(f"{c.sha[:8]}  {c.date}  {c.author:<20}  {c.message.splitlines()[0][:70]}")

    newest = commits[0]
    detail = gh.get_commit(args.repo, newest.sha)
    print(f"\nNewest commit {newest.sha[:8]}: {len(detail.files)} files, "
          f"+{detail.additions}/-{detail.deletions}")
    print(f"Full diff size: {len(gh.get_diff(args.repo, newest.sha))} chars")

    if args.semgrep:
        from app.tools.semgrep_tool import run_semgrep
        from app.tools.workspace import prepare_workspace

        work = prepare_workspace(args.repo, newest.sha, settings.workspace_dir)
        paths = [f.filename for f in detail.files if f.status != "removed"]
        result = run_semgrep(paths, cwd=work)
        print(f"\nSemgrep: {len(result.findings)} findings, {len(result.errors)} errors")
        for f in result.findings[:10]:
            print(f"  [{f.severity}] {f.path}:{f.line}  {f.rule_id}")


if __name__ == "__main__":
    main()
