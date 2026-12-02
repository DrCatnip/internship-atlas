from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import get_session
from app.ingest.common import FetchResult
from app.ingest.greenhouse import normalize as normalize_greenhouse
from app.models import Job

FROZEN_NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def _freeze_refresh_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.main.utc_now", lambda: FROZEN_NOW)


def _mock_refresh_http(monkeypatch: pytest.MonkeyPatch, handler) -> list[str]:
    requests: list[str] = []
    actual_async_client = httpx.AsyncClient

    def handle(request):
        requests.append(str(request.url))
        return handler(request)

    def make_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handle)
        return actual_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", make_client)
    return requests


def _greenhouse_request(request: httpx.Request, jobs: dict[str, list[dict]]) -> httpx.Response:
    board = request.url.path.split("/")[3]
    return httpx.Response(200, json={"jobs": jobs.get(board, [])})


def _greenhouse_roles(board: str, count: int) -> list[dict]:
    return [{
        "id": f"{board}-{index}",
        "title": f"Python Intern {index}",
        "absolute_url": f"https://example.com/{board}/{index}",
        "content": "Python APIs",
        "location": {"name": "Remote"},
    } for index in range(count)]


def _seed_old_greenhouse_roles(client: TestClient, board: str, count: int) -> list[int]:
    return [
        _insert_old_job(client, record["source_key"], 20, record=record)
        for raw in _greenhouse_roles(board, count)
        if (record := normalize_greenhouse(board, raw))
    ]


def test_resume_fetch_rank_and_dedupe(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    async def fake_fetch(_client, board):
        assert board == "example"
        return FetchResult([{
            "source_key": "greenhouse:example:42", "company": "Example", "title": "Python Software Engineer Intern",
            "location": "Remote", "description": "Build Python APIs with FastAPI and SQL.",
            "url": "https://example.com/jobs/42", "content_hash": "abc",
        }], complete=True)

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
        return FetchResult([{"source_key": "greenhouse:good:1", "company": "Good", "title": "Python Intern", "description": "Python SQL", "url": "https://example.com/1", "content_hash": "one"}], complete=True)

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
        return FetchResult([{"source_key": "lever:example:42", "source": "Lever", "company": "Example", "title": "Python Intern", "description": "Python", "url": "https://example.com/lever/42", "content_hash": "lever"}], complete=True)

    async def ashby_fetch(_client, _board):
        return FetchResult([{"source_key": "ashby:example:42", "source": "Ashby", "company": "Example", "title": "SQL Intern", "description": "SQL", "url": "https://example.com/ashby/42", "content_hash": "ashby"}], complete=True)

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
        return FetchResult([{
            "source_key": "greenhouse:example:42",
            "company": "Example",
            "title": "Python Intern",
            "location": "Remote",
            "description": "Build Python services.",
            "url": "https://example.com/42",
            "content_hash": "job-v1",
        }], complete=True)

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


def _insert_old_job(client: TestClient, source_key: str, age_days: int, ai_score: int = 73, record: dict | None = None, archived: bool = False) -> int:
    dependency = client.app.dependency_overrides[get_session]()
    session = next(dependency)
    fields = record or {
        "source_key": source_key,
        "company": "Example",
        "title": "Python Intern",
        "description": "Build Python services.",
        "url": f"https://example.com/{source_key.rsplit(':', 1)[-1]}",
        "content_hash": f"hash-{source_key}",
    }
    job = Job(**fields, last_seen=FROZEN_NOW - timedelta(days=age_days), archived=archived, ai_score=ai_score, ai_reason="Existing review")
    session.add(job)
    session.commit()
    job_id = job.id
    dependency.close()
    return job_id


def _read_job(client: TestClient, job_id: int) -> Job:
    dependency = client.app.dependency_overrides[get_session]()
    session = next(dependency)
    job = session.get(Job, job_id)
    session.expunge(job)
    dependency.close()
    return job


def _stored_time(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _upload_refresh_resume(client: TestClient) -> None:
    response = client.post("/resume", files={"file": ("resume.txt", b"Python developer with FastAPI and SQL projects. " * 3, "text/plain")})
    assert response.status_code == 200


def test_refresh_archives_only_jobs_strictly_older_than_fourteen_days(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("ARCHIVE_GRACE_DAYS", raising=False)
    monkeypatch.setenv("ARCHIVE_MIN_RATIO", "0")
    _freeze_refresh_time(monkeypatch)
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"example": []}))
    _upload_refresh_resume(client)
    under_id = _insert_old_job(client, "greenhouse:example:under", 13)
    boundary_id = _insert_old_job(client, "greenhouse:example:boundary", 14)
    old_id = _insert_old_job(client, "greenhouse:example:old", 15)
    recent_id = _insert_old_job(client, "greenhouse:example:recent", 13)

    result = client.post("/jobs/refresh").json()
    assert result["archived"] == 1
    assert result["restored"] == 0
    old_job = _read_job(client, old_id)
    assert old_job.archived is True
    assert old_job.source_key == "greenhouse:example:old"
    assert old_job.title == "Python Intern"
    assert old_job.description == "Build Python services."
    assert old_job.url == "https://example.com/old"
    assert old_job.ai_score == 73
    assert old_job.ai_reason == "Existing review"
    assert _read_job(client, under_id).archived is False
    assert _read_job(client, boundary_id).archived is False
    assert _read_job(client, recent_id).archived is False
    visible_ids = {job["id"] for job in client.get("/jobs").json()["jobs"]}
    assert old_id not in visible_ids
    assert {under_id, boundary_id, recent_id}.issubset(visible_ids)

    repeated = client.post("/jobs/refresh").json()
    assert repeated["archived"] == 0
    assert repeated["restored"] == 0
    assert _read_job(client, old_id).archived is True


def test_refresh_failed_board_does_not_archive_its_jobs_and_does_not_block_successful_board(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("GREENHOUSE_BOARDS", "good,failed")

    def handler(request):
        board = request.url.path.split("/")[3]
        if board == "failed":
            return httpx.Response(503, json={"error": "temporarily unavailable"})
        return _greenhouse_request(request, {"good": []})

    _mock_refresh_http(monkeypatch, handler)
    _upload_refresh_resume(client)
    good_id = _insert_old_job(client, "greenhouse:good:stale", 20)
    failed_id = _insert_old_job(client, "greenhouse:failed:stale", 20)

    response = client.post("/jobs/refresh")
    assert response.status_code == 200
    assert response.json()["archived"] == 1
    assert response.json()["errors"] == ["greenhouse:failed: HTTPStatusError"]
    assert _read_job(client, good_id).archived is True
    assert _read_job(client, failed_id).archived is False


@pytest.mark.parametrize("force_archive", [False, True])
def test_refresh_does_not_archive_jobs_from_unconfigured_boards(client: TestClient, monkeypatch: pytest.MonkeyPatch, force_archive: bool):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("GREENHOUSE_BOARDS", "good")
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"good": []}))
    _upload_refresh_resume(client)
    stale_id = _insert_old_job(client, "greenhouse:disabled:stale", 30)

    response = client.post(f"/jobs/refresh?force_archive={str(force_archive).lower()}")
    assert response.status_code == 200
    assert response.json()["archived"] == 0
    assert response.json()["forced"] is force_archive
    assert _read_job(client, stale_id).archived is False


@pytest.mark.parametrize("force_archive", [False, True])
def test_refresh_incomplete_lever_pagination_does_not_archive_that_board(client: TestClient, monkeypatch: pytest.MonkeyPatch, force_archive: bool):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("GREENHOUSE_BOARDS", "good")
    monkeypatch.setenv("LEVER_BOARDS", "partial")

    def handler(request):
        if "boards-api.greenhouse.io" in request.url.host:
            return _greenhouse_request(request, {"good": []})
        if int(request.url.params["skip"]) == 0:
            return httpx.Response(200, json=[{"id": str(i), "text": "Senior Engineer"} for i in range(100)])
        return httpx.Response(200, json=[{
            "id": "malformed-intern",
            "text": "Python Intern",
            "categories": {"commitment": "Internship"},
            "hostedUrl": "not-a-url",
        }])

    requests = _mock_refresh_http(monkeypatch, handler)
    _upload_refresh_resume(client)
    good_id = _insert_old_job(client, "greenhouse:good:stale", 20)
    partial_id = _insert_old_job(client, "lever:partial:stale", 20)

    response = client.post(f"/jobs/refresh?force_archive={str(force_archive).lower()}")
    assert response.status_code == 200
    assert response.json()["archived"] == 1
    assert response.json()["forced"] is force_archive
    assert "lever:partial: IncompleteFetch" in response.json()["errors"]
    assert next(source for source in response.json()["sources"] if source["key"] == "lever:partial")["status"] == "partial"
    assert any("skip=100" in request_url for request_url in requests)
    assert _read_job(client, good_id).archived is True
    assert _read_job(client, partial_id).archived is False


def test_refresh_uses_configured_archive_grace_days(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("ARCHIVE_GRACE_DAYS", "3")
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"example": []}))
    _upload_refresh_resume(client)
    stale_id = _insert_old_job(client, "greenhouse:example:stale", 4)

    response = client.post("/jobs/refresh")
    assert response.status_code == 200
    assert response.json()["archived"] == 1
    assert _read_job(client, stale_id).archived is True


def test_refresh_small_snapshot_guard_blocks_30_percent_snapshot(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("ARCHIVE_MIN_RATIO", "0.5")
    returning_role = {
        "id": "returning",
        "title": "Python Intern",
        "absolute_url": "https://example.com/example/returning",
        "content": "Python APIs",
        "location": {"name": "Remote"},
    }
    raw_roles = _greenhouse_roles("example", 2) + [returning_role]
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"example": raw_roles}))
    _upload_refresh_resume(client)
    job_ids = _seed_old_greenhouse_roles(client, "example", 10)
    returning_record = normalize_greenhouse("example", returning_role)
    returning_id = _insert_old_job(client, returning_record["source_key"], 20, record=returning_record, archived=True)

    response = client.post("/jobs/refresh")

    assert response.status_code == 200
    assert response.json()["archived"] == 0
    assert response.json()["forced"] is False
    assert response.json()["restored"] == 1
    assert response.json()["suspicious_boards"] == [{"board": "greenhouse:example", "previous": 10, "current": 3}]
    assert all(_read_job(client, job_id).archived is False for job_id in job_ids)
    assert all(_stored_time(_read_job(client, job_id).last_seen) == FROZEN_NOW for job_id in job_ids[:2])
    assert _read_job(client, returning_id).archived is False
    assert _stored_time(_read_job(client, returning_id).last_seen) == FROZEN_NOW


def test_force_archive_skips_guard_for_complete_suspicious_snapshot(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("ARCHIVE_MIN_RATIO", "0.5")
    raw_roles = _greenhouse_roles("example", 3)
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"example": raw_roles}))
    _upload_refresh_resume(client)
    job_ids = _seed_old_greenhouse_roles(client, "example", 10)

    response = client.post("/jobs/refresh?force_archive=true")

    assert response.status_code == 200
    assert response.json()["forced"] is True
    assert response.json()["archived"] == 7
    assert response.json()["suspicious_boards"] == []
    assert all(_read_job(client, job_id).archived is False for job_id in job_ids[:3])
    assert all(_read_job(client, job_id).archived is True for job_id in job_ids[3:])


def test_force_archive_never_archives_jobs_from_failed_board(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("GREENHOUSE_BOARDS", "healthy,failed")

    def handler(request):
        board = request.url.path.split("/")[3]
        if board == "failed":
            return httpx.Response(503, json={"error": "temporarily unavailable"})
        return _greenhouse_request(request, {"healthy": []})

    _mock_refresh_http(monkeypatch, handler)
    _upload_refresh_resume(client)
    healthy_id = _insert_old_job(client, "greenhouse:healthy:stale", 20)
    failed_ids = [
        _insert_old_job(client, f"greenhouse:failed:stale-{index}", 20)
        for index in range(4)
    ]

    response = client.post("/jobs/refresh?force_archive=true")

    assert response.status_code == 200
    assert response.json()["forced"] is True
    assert response.json()["archived"] == 1
    assert response.json()["errors"] == ["greenhouse:failed: HTTPStatusError"]
    assert _read_job(client, healthy_id).archived is True
    assert all(_read_job(client, job_id).archived is False for job_id in failed_ids)


def test_refresh_80_percent_snapshot_archives_old_absent_roles(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("ARCHIVE_MIN_RATIO", "0.5")
    raw_roles = _greenhouse_roles("example", 8)
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"example": raw_roles}))
    _upload_refresh_resume(client)
    job_ids = _seed_old_greenhouse_roles(client, "example", 10)

    response = client.post("/jobs/refresh")

    assert response.status_code == 200
    assert response.json()["archived"] == 2
    assert response.json()["suspicious_boards"] == []
    assert all(_read_job(client, job_id).archived is False for job_id in job_ids[:8])
    assert all(_read_job(client, job_id).archived is True for job_id in job_ids[8:])


def test_refresh_small_snapshot_guard_does_not_apply_below_four_previous_roles(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("ARCHIVE_MIN_RATIO", "0.5")
    raw_roles = _greenhouse_roles("example", 1)
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"example": raw_roles}))
    _upload_refresh_resume(client)
    job_ids = _seed_old_greenhouse_roles(client, "example", 3)

    response = client.post("/jobs/refresh")

    assert response.status_code == 200
    assert response.json()["archived"] == 2
    assert response.json()["suspicious_boards"] == []
    assert _read_job(client, job_ids[0]).archived is False
    assert all(_read_job(client, job_id).archived is True for job_id in job_ids[1:])


def test_refresh_small_snapshot_guard_can_be_disabled(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("ARCHIVE_MIN_RATIO", "0")
    raw_roles = _greenhouse_roles("example", 3)
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"example": raw_roles}))
    _upload_refresh_resume(client)
    job_ids = _seed_old_greenhouse_roles(client, "example", 10)

    response = client.post("/jobs/refresh")

    assert response.status_code == 200
    assert response.json()["archived"] == 7
    assert response.json()["suspicious_boards"] == []
    assert all(_read_job(client, job_id).archived is False for job_id in job_ids[:3])
    assert all(_read_job(client, job_id).archived is True for job_id in job_ids[3:])


def test_refresh_small_snapshot_guard_does_not_block_healthy_board_archiving(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("GREENHOUSE_BOARDS", "healthy,small")
    monkeypatch.setenv("ARCHIVE_MIN_RATIO", "0.5")
    healthy_roles = _greenhouse_roles("healthy", 8)
    small_roles = _greenhouse_roles("small", 3)
    _mock_refresh_http(monkeypatch, lambda request: _greenhouse_request(request, {"healthy": healthy_roles, "small": small_roles}))
    _upload_refresh_resume(client)
    healthy_ids = _seed_old_greenhouse_roles(client, "healthy", 10)
    small_ids = _seed_old_greenhouse_roles(client, "small", 10)

    response = client.post("/jobs/refresh")

    assert response.status_code == 200
    assert response.json()["archived"] == 2
    assert response.json()["suspicious_boards"] == [{"board": "greenhouse:small", "previous": 10, "current": 3}]
    assert all(_read_job(client, job_id).archived is False for job_id in healthy_ids[:8])
    assert all(_read_job(client, job_id).archived is True for job_id in healthy_ids[8:])
    assert all(_read_job(client, job_id).archived is False for job_id in small_ids)


@pytest.mark.parametrize("value", ["-0.01", "1.01", "not-a-number", "nan"])
def test_refresh_rejects_invalid_archive_min_ratio(client: TestClient, monkeypatch: pytest.MonkeyPatch, value: str):
    monkeypatch.setenv("ARCHIVE_MIN_RATIO", value)
    _upload_refresh_resume(client)

    response = client.post("/jobs/refresh")

    assert response.status_code == 500
    assert response.json()["detail"] == "ARCHIVE_MIN_RATIO must be between 0 and 1"


def test_refresh_later_lever_http_error_discards_partial_snapshot_for_archiving(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    monkeypatch.setenv("GREENHOUSE_BOARDS", "healthy")
    monkeypatch.setenv("LEVER_BOARDS", "example")

    def handler(request):
        if request.url.host == "api.lever.co":
            if request.url.params["skip"] == "0":
                return httpx.Response(200, json=[{"id": str(index), "text": "Senior Engineer"} for index in range(100)])
            return httpx.Response(503, json={"error": "temporarily unavailable"})
        return _greenhouse_request(request, {"healthy": []})

    requests = _mock_refresh_http(monkeypatch, handler)
    _upload_refresh_resume(client)
    lever_ids = [
        _insert_old_job(client, f"lever:example:{index}", 20)
        for index in range(5)
    ]

    response = client.post("/jobs/refresh")

    assert response.status_code == 200
    assert response.json()["archived"] == 0
    assert response.json()["errors"] == ["lever:example: HTTPStatusError"]
    assert any("skip=0" in url for url in requests)
    assert any("skip=100" in url for url in requests)
    assert all(_read_job(client, job_id).archived is False for job_id in lever_ids)


def test_refresh_restores_reappearing_job_and_preserves_its_data(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _freeze_refresh_time(monkeypatch)
    include_role = False
    raw_job = {"id": "reappeared", "title": "Python Intern", "absolute_url": "https://example.com/reappeared", "content": "Python APIs", "location": {"name": "Remote"}}
    record = normalize_greenhouse("example", raw_job)

    def handler(request):
        return _greenhouse_request(request, {"example": [raw_job] if include_role else []})

    _mock_refresh_http(monkeypatch, handler)
    _upload_refresh_resume(client)
    job_id = _insert_old_job(client, "greenhouse:example:reappeared", 20, record=record)

    archived = client.post("/jobs/refresh").json()
    assert archived["archived"] == 1
    assert client.get("/jobs").json()["jobs"] == []

    include_role = True
    restored = client.post("/jobs/refresh").json()
    row = _read_job(client, job_id)
    assert restored["restored"] == 1
    assert restored["archived"] == 0
    assert row.archived is False
    assert _stored_time(row.last_seen) == FROZEN_NOW
    assert row.ai_score == 73
    assert row.ai_reason == "Existing review"
    assert {job["id"] for job in client.get("/jobs").json()["jobs"]} == {job_id}

    repeated = client.post("/jobs/refresh").json()
    assert repeated["restored"] == 0
    assert repeated["archived"] == 0


def test_archived_jobs_endpoint_returns_only_archived_job_fields(client: TestClient):
    dependency = client.app.dependency_overrides[get_session]()
    session = next(dependency)
    archived = Job(
        source_key="greenhouse:example:archived",
        company="Example Co",
        title="Python Intern",
        location="Remote",
        description="Build Python services.",
        url="https://example.com/archived",
        source="Greenhouse",
        content_hash="archived-hash",
        last_seen=FROZEN_NOW - timedelta(days=20),
        archived=True,
    )
    active = Job(
        source_key="greenhouse:example:active",
        company="Example Co",
        title="Data Intern",
        description="Analyze data.",
        url="https://example.com/active",
        content_hash="active-hash",
        archived=False,
    )
    session.add(archived)
    session.add(active)
    session.commit()
    archived_id = archived.id
    dependency.close()

    response = client.get("/jobs/archived")

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["jobs"]) == 1
    result = payload["jobs"][0]
    assert set(result) == {"id", "company", "title", "url", "source", "last_seen"}
    assert result["id"] == archived_id
    assert result["company"] == "Example Co"
    assert result["title"] == "Python Intern"
    assert result["url"] == "https://example.com/archived"
    assert result["source"] == "Greenhouse"
    assert datetime.fromisoformat(result["last_seen"]) == FROZEN_NOW - timedelta(days=20)
