import json


class FakeResponse:
    def __init__(self, payload, status=200, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self.text = payload if isinstance(payload, str) else json.dumps(payload)


class FakeSession:
    """Stands in for requests.Session; returns queued responses and records calls."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "params": params})
        return self.responses.pop(0)


def commit_json(sha="a" * 40, message="Fix bug\n\nlonger body", files=None,
                additions=3, deletions=1):
    data = {
        "sha": sha,
        "html_url": f"https://github.com/o/r/commit/{sha}",
        "commit": {"message": message,
                   "author": {"name": "Ada", "date": "2026-01-01T00:00:00Z"}},
        "stats": {"additions": additions, "deletions": deletions},
    }
    if files is not None:
        data["files"] = files
    return data
