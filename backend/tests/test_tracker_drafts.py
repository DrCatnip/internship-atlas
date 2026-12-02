from __future__ import annotations

import io
import json
from datetime import date

import httpx
import pytest

from app import clock, dependencies


RESUME = (
    "Built FastAPI services with Python for student labs, and improved data collection. "
    "I also collaborated with designers to improve the onboarding experience."
)
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class FakeGroqResponse:
    def __init__(self, content: dict | str, status_code: int = 200) -> None:
        self.content = json.dumps(content) if isinstance(content, dict) else content
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("POST", GROQ_URL)
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError(
                "provider error",
                request=request,
                response=response,
            )

    def json(self) -> dict:
        return {"choices": [{"message": {"content": self.content}}]}


def _mock_groq(monkeypatch, responses: list[FakeGroqResponse]) -> list[dict]:
    requests = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            assert url == GROQ_URL
            requests.append(kwargs["json"])
            if not responses:
                pytest.fail("Unexpected extra Groq request")
            return responses.pop(0)

    monkeypatch.setattr("app.llm.httpx.AsyncClient", FakeClient)
    return requests


def _create_application(client, monkeypatch, *, status: str = "saved") -> int:
    monkeypatch.setattr(dependencies, "DEMO_MODE", False)
    monkeypatch.setattr(dependencies, "NO_AI", False)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    uploaded = client.post(
        "/resume",
        files={"file": ("resume.txt", io.BytesIO(RESUME.encode()), "text/plain")},
    )
    assert uploaded.status_code == 200
    response = client.post(
        "/applications",
        json={
            "company": "Example Labs",
            "title": "Software Intern",
            "url": "https://example.test/role",
            "status": status,
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _outreach_payload(quote: str) -> dict:
    return {
        "email_subject": "Software internship",
        "email_body": "I built FastAPI services with Python.",
        "linkedin_note": "Hello, I am interested in the role.",
        "cover_paragraph": "My API experience could support your team.",
        "evidence": [
            {"claim": "Built FastAPI services", "resume_quote": quote},
        ],
    }


def test_outreach_draft_grounding_prompt_contact_and_edit_preserve_payload(
    client,
    monkeypatch,
):
    application_id = _create_application(client, monkeypatch)
    contact = client.post(
        f"/applications/{application_id}/contacts",
        json={
            "name": "Alex Example",
            "role": "University Recruiter",
            "email": "alex@example.test",
        },
    )
    assert contact.status_code == 201
    calls = _mock_groq(
        monkeypatch,
        [
            FakeGroqResponse(
                _outreach_payload("Built FastAPI services\nwith Python"),
            ),
            FakeGroqResponse(_outreach_payload("Led a team of ten")),
        ],
    )

    first = client.post(
        f"/applications/{application_id}/drafts",
        json={"tone": "friendly", "contact_id": contact.json()["id"]},
    )
    assert first.status_code == 200, first.text
    assert first.json()["grounded"] is True
    assert first.json()["email_subject"] == "Software internship"
    assert first.json()["failing_claims"] == []

    request_body = calls[0]
    request_context = json.loads(request_body["messages"][1]["content"])
    assert request_body["response_format"]["type"] == "json_schema"
    assert request_body["response_format"]["json_schema"]["name"] == "internship_outreach_draft"
    assert request_context["tone"] == "friendly"
    assert request_context["contact_name"] == "Alex Example"
    assert request_context["contact_role"] == "University Recruiter"

    second = client.post(
        f"/applications/{application_id}/drafts",
        json={"tone": "formal"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["grounded"] is False
    assert second.json()["failing_claims"] == ["Built FastAPI services"]

    original_payload = first.json()["payload"]
    edited = client.patch(
        f"/drafts/{first.json()['id']}",
        json={"edited_text": "My edited version"},
    )
    assert edited.status_code == 200
    assert edited.json()["edited_text"] == "My edited version"
    assert edited.json()["payload"] == original_payload
    details = client.get(f"/applications/{application_id}").json()
    assert details["outreach_drafts"][0]["payload"] == original_payload
    assert details["outreach_drafts"][0]["edited_text"] == "My edited version"
    assert len(calls) == 2


def test_linkedin_note_length_retries_once_then_returns_clean_error(client, monkeypatch):
    application_id = _create_application(client, monkeypatch)
    overlong = _outreach_payload("Built FastAPI services with Python")
    overlong["linkedin_note"] = "x" * 301
    valid = _outreach_payload("Built FastAPI services with Python")
    retry_calls = _mock_groq(
        monkeypatch,
        [FakeGroqResponse(overlong), FakeGroqResponse(valid)],
    )
    accepted = client.post(
        f"/applications/{application_id}/drafts",
        json={"tone": "concise"},
    )
    assert accepted.status_code == 200
    assert len(retry_calls) == 2
    assert retry_calls[1]["messages"][-1]["content"].startswith(
        "The previous response failed schema validation"
    )

    failed_calls = _mock_groq(
        monkeypatch,
        [FakeGroqResponse(overlong), FakeGroqResponse(overlong)],
    )
    failed = client.post(
        f"/applications/{application_id}/drafts",
        json={"tone": "concise"},
    )
    assert failed.status_code == 502
    assert failed.json() == {"detail": "AI analysis failed; try again later"}
    assert len(failed_calls) == 2
    details = client.get(f"/applications/{application_id}").json()
    assert len(details["outreach_drafts"]) == 1


@pytest.mark.parametrize(
    ("status_code", "expected_status", "message"),
    [
        (401, 401, "Groq authentication failed; check GROQ_API_KEY"),
        (403, 403, "Groq authentication failed; check GROQ_API_KEY"),
        (
            429,
            429,
            "Groq quota or rate limit reached; local ranking remains available",
        ),
    ],
)
def test_provider_auth_and_quota_errors_match_review_and_are_not_retried(
    client,
    monkeypatch,
    status_code,
    expected_status,
    message,
):
    application_id = _create_application(client, monkeypatch)
    calls = _mock_groq(
        monkeypatch,
        [FakeGroqResponse("{}", status_code=status_code)],
    )
    response = client.post(
        f"/applications/{application_id}/drafts",
        json={"tone": "concise"},
    )
    assert response.status_code == expected_status
    assert response.json() == {"detail": message}
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("demo", "no_ai", "error"),
    [
        (True, False, "Disabled in demo mode"),
        (False, True, "AI is disabled by NO_AI"),
    ],
)
def test_both_drafting_endpoints_require_ai_enabled(
    client,
    monkeypatch,
    demo,
    no_ai,
    error,
):
    application_id = _create_application(client, monkeypatch, status="applied")
    follow_up_id = client.get(f"/applications/{application_id}").json()["follow_ups"][0]["id"]
    monkeypatch.setattr(dependencies, "DEMO_MODE", demo)
    monkeypatch.setattr(dependencies, "NO_AI", no_ai)

    def unexpected_http_client(*args, **kwargs):
        raise AssertionError("Draft routes must be rejected before making HTTP requests")

    monkeypatch.setattr("app.llm.httpx.AsyncClient", unexpected_http_client)
    outreach = client.post(
        f"/applications/{application_id}/drafts",
        json={"tone": "concise"},
    )
    follow_up = client.post(f"/followups/{follow_up_id}/draft")
    assert outreach.status_code == follow_up.status_code == 403
    assert outreach.json()["detail"] == follow_up.json()["detail"] == error


def test_follow_up_draft_retries_word_limit_and_persists_message(client, monkeypatch):
    application_id = _create_application(client, monkeypatch, status="applied")
    frozen_today = date(2026, 12, 12)
    monkeypatch.setattr(clock, "today", lambda: frozen_today)
    client.patch(
        f"/applications/{application_id}",
        json={"applied_on": "2026-12-02"},
    )
    follow_up_id = client.get(f"/applications/{application_id}").json()["follow_ups"][0]["id"]
    too_long = {
        "message": " ".join(["follow-up"] * 120),
        "evidence": [],
    }
    valid = {
        "message": "I am checking in about my application and would be glad to share more.",
        "evidence": [
            {
                "claim": "Built FastAPI services",
                "resume_quote": "Built FastAPI services with Python",
            }
        ],
    }
    calls = _mock_groq(
        monkeypatch,
        [FakeGroqResponse(too_long), FakeGroqResponse(valid)],
    )
    response = client.post(f"/followups/{follow_up_id}/draft")
    assert response.status_code == 200, response.text
    assert response.json()["grounded"] is True
    assert response.json()["days_overdue"] == 3
    assert len(response.json()["draft_text"].split()) < 120
    assert len(calls) == 2
    assert calls[0]["response_format"]["json_schema"]["name"] == "internship_follow_up_draft"
    details = client.get(f"/applications/{application_id}").json()
    saved = next(item for item in details["follow_ups"] if item["id"] == follow_up_id)
    assert saved["draft_text"] == response.json()["draft_text"]
