import json

import pytest

from app.llm import GeminiClient, LLMError, build_llm, parse_json_text
from tests.conftest import FakeResponse


class FakePostSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json})
        return self.responses.pop(0)


def gemini_reply(text):
    return FakeResponse({"candidates": [{"content": {"parts": [{"text": text}]}}]})


def make_client(*responses, **kw):
    session = FakePostSession(*responses)
    sleeps = []
    client = GeminiClient("SECRET", "model-x", session=session, sleep=sleeps.append, **kw)
    return client, session, sleeps


def test_parse_json_text_handles_code_fences():
    assert parse_json_text('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_text('{"a": 1}') == {"a": 1}
    with pytest.raises(LLMError):
        parse_json_text("not json")


def test_request_shape_and_key_in_header_not_url():
    client, session, _ = make_client(gemini_reply('{"ok": true}'))
    assert client.generate_json("sys", "hello") == {"ok": True}
    call = session.calls[0]
    assert call["headers"]["x-goog-api-key"] == "SECRET"
    assert "SECRET" not in call["url"] and "model-x" in call["url"]
    assert call["json"]["systemInstruction"]["parts"][0]["text"] == "sys"
    assert call["json"]["generationConfig"]["responseMimeType"] == "application/json"


def test_retries_on_rate_limit_with_backoff():
    client, session, sleeps = make_client(
        FakeResponse("busy", status=429), FakeResponse("busy", status=503),
        gemini_reply("[1, 2]"),
    )
    assert client.generate_json("s", "p") == [1, 2]
    assert sleeps == [1, 2] and len(session.calls) == 3


def test_gives_up_after_max_retries():
    client, _, _ = make_client(*[FakeResponse("busy", status=429)] * 4)
    with pytest.raises(LLMError, match="429"):
        client.generate_json("s", "p")


def test_client_error_is_not_retried():
    client, session, sleeps = make_client(FakeResponse("bad key", status=400))
    with pytest.raises(LLMError, match="400"):
        client.generate_json("s", "p")
    assert len(session.calls) == 1 and sleeps == []


def test_blocked_or_empty_response_raises():
    client, _, _ = make_client(FakeResponse(json.dumps({"candidates": []})))
    with pytest.raises(LLMError, match="unexpected"):
        client.generate_json("s", "p")


def test_build_llm_without_key_is_none():
    assert build_llm(None, "m") is None
    assert isinstance(build_llm("k", "m"), GeminiClient)
    with pytest.raises(ValueError):
        build_llm("k", "m", provider="nope")
