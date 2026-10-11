from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.main import app
from app.resume import extract_text


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def session_override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    monkeypatch.setenv("GREENHOUSE_BOARDS", "example")
    monkeypatch.setenv("LEVER_BOARDS", "")
    monkeypatch.setenv("ASHBY_BOARDS", "")
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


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
