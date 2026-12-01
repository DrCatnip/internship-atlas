from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient


def test_resume_fetch_rank_and_dedupe(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    async def fake_fetch(_client, board):
        assert board == "example"
        return [{
            "source_key": "greenhouse:example:42", "company": "Example", "title": "Python Software Engineer Intern",
            "location": "Remote", "description": "Build Python APIs with FastAPI and SQL.",
            "url": "https://example.com/jobs/42", "content_hash": "abc",
        }]

    monkeypatch.setattr("app.main.fetch_board", fake_fetch)
    assert client.post("/jobs/refresh").status_code == 400
    resume = ("Python FastAPI SQL developer. Built software projects with Python and SQL. " * 3).encode()
    uploaded = client.post("/resume", files={"file": ("resume.txt", io.BytesIO(resume), "text/plain")})
    assert uploaded.status_code == 200
    assert "python" in uploaded.json()["skills"]
    assert client.post("/jobs/refresh").json()["new"] == 1
    assert client.post("/jobs/refresh").json()["new"] == 0
    jobs = client.get("/jobs").json()["jobs"]
    assert len(jobs) == 1
    assert jobs[0]["score"] > 0
    assert "python" in jobs[0]["matched_skills"]


def test_reject_unreadable_resume(client: TestClient):
    response = client.post("/resume", files={"file": ("blank.pdf", io.BytesIO(b"not a pdf"), "application/pdf")})
    assert response.status_code == 400
    assert client.get("/profile").json() == {"uploaded": False}


def test_partial_source_failure_keeps_successful_results(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    import httpx

    monkeypatch.setenv("GREENHOUSE_BOARDS", "good,broken,good")

    async def fake_fetch(_client, board):
        if board == "broken":
            raise httpx.ConnectError("Unavailable")
        return [{"source_key": "greenhouse:good:1", "company": "Good", "title": "Python Intern", "description": "Python SQL", "url": "https://example.com/1", "content_hash": "one"}]

    monkeypatch.setattr("app.main.fetch_board", fake_fetch)
    client.post("/resume", files={"file": ("resume.txt", b"Python and SQL developer with several software projects and experience building web applications.", "text/plain")})
    result = client.post("/jobs/refresh")
    assert result.status_code == 200
    assert result.json()["boards"] == ["greenhouse:good", "greenhouse:broken"]
    assert [(source["source"], source["board"], source["count"], source["status"]) for source in result.json()["sources"]] == [("Greenhouse", "good", 1, "checked"), ("Greenhouse", "broken", 0, "unavailable")]
    assert [(source["key"], source["count"]) for source in client.get("/jobs").json()["coverage"]] == [("greenhouse:good", 1), ("greenhouse:broken", 0)]


def test_multi_provider_refresh_preserves_provenance(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GREENHOUSE_BOARDS", "")
    monkeypatch.setenv("LEVER_BOARDS", "example")
    monkeypatch.setenv("ASHBY_BOARDS", "example")

    async def lever_fetch(_client, _board):
        return [{"source_key": "lever:example:42", "source": "Lever", "company": "Example", "title": "Python Intern", "description": "Python", "url": "https://example.com/lever/42", "content_hash": "lever"}]

    async def ashby_fetch(_client, _board):
        return [{"source_key": "ashby:example:42", "source": "Ashby", "company": "Example", "title": "SQL Intern", "description": "SQL", "url": "https://example.com/ashby/42", "content_hash": "ashby"}]

    monkeypatch.setattr("app.main.fetch_lever_board", lever_fetch)
    monkeypatch.setattr("app.main.fetch_ashby_board", ashby_fetch)
    client.post("/resume", files={"file": ("resume.txt", b"Python and SQL developer with several software projects and experience building web applications.", "text/plain")})
    assert client.post("/jobs/refresh").json()["new"] == 2
    assert client.post("/jobs/refresh").json()["new"] == 0
    data = client.get("/jobs").json()
    assert {job["source"] for job in data["jobs"]} == {"Lever", "Ashby"}
    assert len(data["jobs"]) == 2
    assert {link["name"] for link in data["external_searches"]} >= {"LinkedIn", "Indeed", "Internshala"}


def test_validated_review_cache_reuses_across_resume_switches(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    async def fake_fetch(_client, board):
        return [{
            "source_key": "greenhouse:example:42",
            "company": "Example",
            "title": "Python Intern",
            "location": "Remote",
            "description": "Build Python services.",
            "url": "https://example.com/42",
            "content_hash": "job-v1",
        }]

    calls = 0

    async def fake_analyze(resume_text, title, description):
        nonlocal calls
        calls += 1
        return {"score": 88, "reason": "Validated local evidence", "eligibility_flags": []}

    monkeypatch.setattr("app.main.fetch_board", fake_fetch)
    monkeypatch.setattr("app.main.analyze_match", fake_analyze)
    monkeypatch.setenv("GROQ_API_KEY", "test")
    client.post("/resume", files={"file": ("resume.txt", b"Python developer with FastAPI and SQL projects. " * 3, "text/plain")})
    refresh = client.post("/jobs/refresh")
    assert refresh.status_code == 200, refresh.text
    job_id = client.get("/jobs").json()["jobs"][0]["id"]

    first = client.post(f"/jobs/{job_id}/analyze")
    second = client.post(f"/jobs/{job_id}/analyze")
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["score"] == 88
    assert calls == 1

    client.post("/resume", files={"file": ("resume.txt", b"Java developer with Spring and SQL projects. " * 3, "text/plain")})
    third = client.post(f"/jobs/{job_id}/analyze")
    assert third.status_code == 200
    assert calls == 2
