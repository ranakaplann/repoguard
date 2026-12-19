"""LLM access. The agent only depends on `LLMClient.generate_json`, so the
provider can be swapped (Gemini now, Claude/OpenAI later) without touching nodes.
"""

from __future__ import annotations

import json
import re
import time
from typing import Callable, Protocol

import requests


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    def generate_json(self, system: str, prompt: str) -> dict | list:
        """Send a prompt and return the model's answer parsed as JSON."""
        ...


_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S)


def parse_json_text(text: str) -> dict | list:
    text = text.strip()
    match = _FENCE.match(text)
    if match:
        text = match.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"model returned invalid JSON: {exc}") from exc


class GeminiClient:
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    RETRY_STATUS = {429, 500, 503}

    def __init__(
        self,
        api_key: str,
        model: str,
        session: requests.Session | None = None,
        timeout: int = 60,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.api_key = api_key
        self.model = model
        self.session = session or requests.Session()
        self.timeout = timeout
        self.max_retries = max_retries
        self.sleep = sleep

    def generate_json(self, system: str, prompt: str) -> dict | list:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.2,
            },
        }
        # The key goes in a header, never in the URL, so it can't leak into logs.
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        url = self.URL.format(model=self.model)

        for attempt in range(self.max_retries + 1):
            resp = self.session.post(url, headers=headers, json=body, timeout=self.timeout)
            if resp.status_code in self.RETRY_STATUS and attempt < self.max_retries:
                self.sleep(2**attempt)  # rate limit / overloaded: wait 1s, 2s, 4s
                continue
            break

        if resp.status_code >= 400:
            raise LLMError(f"Gemini API {resp.status_code}: {resp.text[:200]}")

        try:
            data = json.loads(resp.text)
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"unexpected Gemini response (blocked or empty?): {resp.text[:200]}") from exc
        return parse_json_text(text)


def build_llm(api_key: str | None, model: str, provider: str = "gemini") -> LLMClient | None:
    """Return a client, or None when no key is configured (agent then uses heuristics)."""
    if not api_key:
        return None
    if provider != "gemini":
        raise ValueError(f"Unsupported LLM provider: {provider!r}")
    return GeminiClient(api_key=api_key, model=model)
