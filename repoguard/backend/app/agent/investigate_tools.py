"""Tools the model may call while investigating one commit.

The model only *asks* for a tool (as JSON); this module decides whether the request
is valid and runs it. Anything the tools return is untrusted repository content.
"""

from __future__ import annotations

from .deps import Deps

MAX_TOOL_CALLS = 3          # per commit: bounds cost and prevents endless loops
MAX_FILE_CHARS = 6_000
MAX_PATH_CHARS = 300
HISTORY_LIMIT = 5
TOOL_NAMES = {"read_file", "get_file_history"}


def valid_path(path) -> bool:
    """Only plain relative repo paths: no absolute paths, no '..', no odd characters."""
    if not isinstance(path, str) or not path or len(path) > MAX_PATH_CHARS:
        return False
    if path.startswith("/") or "\\" in path or "\x00" in path:
        return False
    return ".." not in path.split("/")


def run_tool(deps: Deps, repo: str, sha: str, action: str, data: dict) -> dict:
    """Run one tool. Never raises: failures come back as an observation the model can read.

    Returns {"path", "observation", "summary"}.
    """
    path = data.get("path")
    if not valid_path(path):
        return {"path": str(path)[:100], "observation": "tool error: invalid path",
                "summary": "invalid path"}

    try:
        if action == "read_file":
            text = deps.github.read_file(repo, path, sha)
            note = ""
            if len(text) > MAX_FILE_CHARS:
                text, note = text[:MAX_FILE_CHARS], "\n[file truncated]"
            return {"path": path, "observation": text + note,
                    "summary": f"read {len(text)} chars"}

        if action == "get_file_history":
            commits = deps.github.get_file_history(repo, path, limit=HISTORY_LIMIT, ref=sha)
            lines = [f"{c.sha[:8]} {c.date[:10]} {c.author}: "
                     f"{c.message.splitlines()[0][:100] if c.message else ''}"
                     for c in commits]
            return {"path": path, "observation": "\n".join(lines) or "(no history found)",
                    "summary": f"{len(commits)} earlier commits"}
    except Exception as exc:  # network, 404 (file did not exist at this commit), etc.
        msg = f"tool error: {type(exc).__name__}: {str(exc)[:150]}"
        return {"path": path, "observation": msg, "summary": "error"}

    return {"path": path, "observation": "tool error: unknown tool", "summary": "unknown tool"}
