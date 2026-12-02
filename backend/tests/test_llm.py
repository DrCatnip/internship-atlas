from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.llm import analyze_match, review_cache_key, structured_completion
from app.tracker import OutreachDraftResponse


class FakeResponse:
    def __init__(self, content: str, status_code: int = 200) -> None:
        self.status_code = status_code
        self._content = content

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError("provider error", request=request, response=response)

    def json(self) -> dict:
        return {"choices": [{"message": {"content": self._content}}]}


def test_review_retries_once_after_schema_failure(monkeypatch):
    calls = 0

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            nonlocal calls
            calls += 1
            content = '{"score":"high","reason":"Grounded","eligibility_flags":[]}' if calls == 1 else '{"score":82,"reason":"Grounded","eligibility_flags":[]}'
            return FakeResponse(content)

    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr("app.llm.httpx.AsyncClient", FakeClient)
    result = asyncio.run(analyze_match("Python resume", "Python Intern", "Build Python services"))
    assert result["score"] == 82
    assert calls == 2


def test_review_stops_after_two_schema_failures(monkeypatch):
    calls = 0

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            nonlocal calls
            calls += 1
            return FakeResponse('{"score":101,"reason":"Invalid","eligibility_flags":[]}')

    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr("app.llm.httpx.AsyncClient", FakeClient)
    with pytest.raises(ValueError, match="expected format"):
        asyncio.run(analyze_match("Resume", "Intern", "Description"))
    assert calls == 2


@pytest.mark.parametrize("status", [401, 403, 429])
def test_review_auth_and_quota_failures_do_not_retry(monkeypatch, status):
    calls = 0

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            nonlocal calls
            calls += 1
            return FakeResponse("{}", status)

    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr("app.llm.httpx.AsyncClient", FakeClient)
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(analyze_match("Resume", "Intern", "Description"))
    assert calls == 1


def test_review_cache_key_tracks_resume_job_model_and_rubric(monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", "model-a")
    first = review_cache_key("resume-a", "job-a")
    monkeypatch.setenv("GROQ_MODEL", "model-b")
    second = review_cache_key("resume-a", "job-a")
    assert first != second
    assert review_cache_key("resume-b", "job-a") != first
    assert review_cache_key("resume-a", "job-b") != first


def test_structured_outreach_retry_enforces_linkedin_note_schema(monkeypatch):
    calls = []
    valid = {
        "email_subject": "Internship role",
        "email_body": "I would be glad to discuss my experience.",
        "linkedin_note": "Hello, I am interested in the internship.",
        "cover_paragraph": "I have relevant project experience.",
        "evidence": [],
    }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            calls.append(kwargs["json"])
            content = dict(valid, linkedin_note="x" * 301) if len(calls) == 1 else valid
            return FakeResponse(json.dumps(content))

    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr("app.llm.httpx.AsyncClient", FakeClient)
    result = asyncio.run(
        structured_completion(
            [{"role": "user", "content": "Draft outreach"}],
            OutreachDraftResponse,
            "internship_outreach_draft",
            "Retry with a shorter LinkedIn note",
        )
    )
    assert result.linkedin_note == valid["linkedin_note"]
    assert len(calls) == 2
    schema = calls[0]["response_format"]["json_schema"]["schema"]
    assert schema["properties"]["linkedin_note"]["maxLength"] == 300
    assert calls[1]["messages"][-1]["content"] == "Retry with a shorter LinkedIn note"
