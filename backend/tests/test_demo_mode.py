from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine, select

from app.db import get_session
from app.demo_seed import COMPANIES, DEMO_RESUME_FILENAME, seed_demo_data
from app import clock
from app.ingest.common import FetchResult
from app.models import (
    Application,
    ApplicationEvent,
    Contact,
    Evaluation,
    FollowUp,
    Job,
    OutreachDraft,
    Profile,
)
from app.resume import detect_skills, digest
from app.scoring import score_job
from app.profile_analysis import validate_excerpts


BACKEND = Path(__file__).resolve().parents[1]


def _client_engine(client) -> Engine:
    dependency = client.app.dependency_overrides[get_session]()
    session = next(dependency)
    engine = session.get_bind()
    session.close()
    dependency.close()
    return engine


def test_demo_database_selection_ignores_personal_database_url(tmp_path: Path):
    personal_db = tmp_path / "normal" / "tracker.db"
    personal_db.parent.mkdir()
    personal_db.write_bytes(b"normal database must remain untouched")
    original_contents = personal_db.read_bytes()
    original_mtime = personal_db.stat().st_mtime_ns
    database_url = f"sqlite:///{personal_db.as_posix()}"
    normal_environment = os.environ.copy()
    normal_environment.update({"DEMO_MODE": "false", "DATABASE_URL": database_url})
    normal_result = subprocess.run(
        [sys.executable, "-c", "from app.db import engine; print(engine.url.database)"],
        cwd=BACKEND,
        env=normal_environment,
        check=True,
        capture_output=True,
        text=True,
    )
    normal_db = Path(normal_result.stdout.strip())

    demo_root = tmp_path / "isolated-demo-root"
    demo_environment = os.environ.copy()
    demo_environment.update({"DEMO_MODE": "true", "DATABASE_URL": database_url})
    startup_script = """
import json
import sys
from pathlib import Path
import httpx
import app.config as config
config.ROOT = Path(sys.argv[1])
from fastapi.testclient import TestClient
from sqlmodel import Session, select
import app.db as db
import app.main as main
from app.models import Evaluation, Job, Profile

def fail_on_http(*args, **kwargs):
    raise AssertionError("Unexpected outbound HTTP request")

httpx.AsyncClient = fail_on_http
counts = []
for _ in range(2):
    with TestClient(main.app) as client:
        assert client.get("/config").json() == {"demo": True, "ai_enabled": False}
        assert len(client.get("/jobs").json()["jobs"]) == 36
        assert len(client.get("/jobs/archived").json()["jobs"]) == 4
        assert client.post("/evaluations").status_code == 201
        with Session(db.engine) as session:
            counts.append({
                "jobs": len(session.exec(select(Job)).all()),
                "profiles": len(session.exec(select(Profile)).all()),
                "evaluations": len(session.exec(select(Evaluation)).all()),
            })
print(json.dumps({"selected_db": db.engine.url.database, "counts": counts}))
"""
    demo_result = subprocess.run(
        [sys.executable, "-c", startup_script, str(demo_root)],
        cwd=BACKEND,
        env=demo_environment,
        check=True,
        capture_output=True,
        text=True,
    )
    result = json.loads(demo_result.stdout.strip())
    demo_db = Path(result["selected_db"])
    assert normal_db == personal_db
    assert demo_db == demo_root / "data" / "demo.db"
    assert demo_db != normal_db
    assert result["counts"] == [
        {"jobs": 40, "profiles": 1, "evaluations": 1},
        {"jobs": 40, "profiles": 1, "evaluations": 2},
    ]
    assert personal_db.read_bytes() == original_contents
    assert personal_db.stat().st_mtime_ns == original_mtime


def test_demo_seed_is_idempotent_and_uses_resume_processing(tmp_path: Path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'demo.db').as_posix()}")
    SQLModel.metadata.create_all(engine)

    seed_demo_data(engine)
    seed_demo_data(engine)

    with Session(engine) as session:
        profiles = session.exec(select(Profile)).all()
        jobs = session.exec(select(Job)).all()
        assert len(profiles) == 1
        assert len(jobs) == 40
        profile = profiles[0]
        assert profile.filename == DEMO_RESUME_FILENAME
        assert profile.resume_hash == digest(profile.resume_text)
        assert profile.skills_json == json.dumps(detect_skills(profile.resume_text))
        assert {job.source for job in jobs} == {"Demo"}
        assert {job.company for job in jobs}.issubset({name for name, _ in COMPANIES})
        assert sum(job.archived for job in jobs) == 4
        assert all(job.url == "#" for job in jobs)
        assert any("must be final-year students" in job.description for job in jobs)
        assert any("currently enrolled" in job.description for job in jobs)
        for job in jobs:
            assert (job.local_score, json.loads(job.matched_skills_json), json.loads(job.missing_skills_json)) == score_job(
                profile.resume_text, job.title, job.description
            )


def test_demo_tracker_seed_is_idempotent_and_uses_fake_grounded_data(
    tmp_path: Path,
    monkeypatch,
):
    today = date(2026, 12, 3)
    monkeypatch.setattr(clock, "today", lambda: today)
    engine = create_engine(f"sqlite:///{(tmp_path / 'demo-tracker.db').as_posix()}")
    SQLModel.metadata.create_all(engine)

    seed_demo_data(engine)
    with Session(engine) as session:
        first_counts = {
            "applications": len(session.exec(select(Application)).all()),
            "events": len(session.exec(select(ApplicationEvent)).all()),
            "contacts": len(session.exec(select(Contact)).all()),
            "followups": len(session.exec(select(FollowUp)).all()),
            "drafts": len(session.exec(select(OutreachDraft)).all()),
        }
    seed_demo_data(engine)

    with Session(engine) as session:
        applications = session.exec(select(Application)).all()
        events = session.exec(select(ApplicationEvent)).all()
        contacts = session.exec(select(Contact)).all()
        followups = session.exec(select(FollowUp)).all()
        drafts = session.exec(select(OutreachDraft)).all()
        profile = session.exec(
            select(Profile).where(Profile.filename == DEMO_RESUME_FILENAME)
        ).one()
        second_counts = {
            "applications": len(applications),
            "events": len(events),
            "contacts": len(contacts),
            "followups": len(followups),
            "drafts": len(drafts),
        }

        assert first_counts == second_counts == {
            "applications": 6,
            "events": 13,
            "contacts": 2,
            "followups": 8,
            "drafts": 1,
        }
        assert {application.status for application in applications} >= {
            "saved",
            "shortlisted",
            "applied",
            "followed_up",
            "interview",
        }
        assert all(application.company in {name for name, _ in COMPANIES} for application in applications)
        assert {application.applied_on for application in applications if application.applied_on} == {
            date(2026, 11, 13),
            date(2026, 11, 23),
            date(2026, 11, 26),
            date(2026, 12, 1),
        }
        assert all(contact.name.startswith(("Demo ", "Sample ")) for contact in contacts)
        assert all(contact.email.endswith("@example.com") for contact in contacts)
        pending = [follow_up for follow_up in followups if follow_up.status == "pending"]
        assert any(follow_up.due_on == today for follow_up in pending)
        assert any(follow_up.due_on < today for follow_up in pending)
        assert any(follow_up.due_on > today for follow_up in pending)
        assert sum(follow_up.status == "cancelled" for follow_up in followups) == 2
        assert len({event.id for event in events}) == 13
        assert drafts[0].grounded is True
        evidence = json.loads(drafts[0].payload_json)["evidence"]
        assert validate_excerpts(
            {"projects": [evidence[0]["resume_quote"]]},
            profile.resume_text,
        )["projects"] == [evidence[0]["resume_quote"]]


def test_demo_routes_are_blocked_but_browsing_and_evaluations_work(client, monkeypatch):
    from app import main
    from app import dependencies

    monkeypatch.setattr(main, "DEMO_MODE", True)
    monkeypatch.setattr(main, "NO_AI", False)
    monkeypatch.setattr(dependencies, "DEMO_MODE", True)
    monkeypatch.setattr(dependencies, "NO_AI", False)
    monkeypatch.setattr(main.httpx, "AsyncClient", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Unexpected outbound HTTP request")))
    seed_demo_data(_client_engine(client))

    assert client.get("/config").json() == {"demo": True, "ai_enabled": False}
    resume = b"Fictional Python developer with FastAPI, SQL, React, and Docker project experience. " * 2
    response = client.post("/resume", files={"file": ("resume.txt", io.BytesIO(resume), "text/plain")})
    assert response.status_code == 403
    assert response.json() == {"detail": "Disabled in demo mode"}
    for path in ("/jobs/refresh", "/jobs/refresh?force_archive=true", "/jobs/1/analyze", "/research"):
        response = client.post(path)
        assert response.status_code == 403
        assert response.json() == {"detail": "Disabled in demo mode"}

    listing = client.get("/jobs").json()
    archived = client.get("/jobs/archived").json()["jobs"]
    assert len(listing["jobs"]) == 36
    assert listing["coverage"] == []
    assert listing["external_searches"] == []
    assert len(archived) == 4
    ordering = [
        (job["eligibility"]["status"] == "potential_mismatch", -(job["score"] or 0), job["id"])
        for job in listing["jobs"]
    ]
    assert ordering == sorted(ordering)
    assert all(job["score_source"] == "Local" for job in listing["jobs"])
    evaluation = client.post("/evaluations")
    assert evaluation.status_code == 201, evaluation.text
    assert len(client.get("/evaluations/latest").json()["roles"]) == 20
    with Session(_client_engine(client)) as session:
        saved = session.exec(select(Evaluation)).one()
        assert json.loads(saved.snapshot_json)["dataset_kind"] == "demo"


def test_no_ai_blocks_only_review_and_research(client, monkeypatch):
    from app import main
    from app import dependencies
    import httpx

    monkeypatch.setattr(main, "DEMO_MODE", False)
    monkeypatch.setattr(main, "NO_AI", False)
    monkeypatch.setattr(dependencies, "DEMO_MODE", False)
    monkeypatch.setattr(dependencies, "NO_AI", False)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    assert client.get("/config").json() == {"demo": False, "ai_enabled": True}
    monkeypatch.setattr(main, "NO_AI", True)
    monkeypatch.setattr(dependencies, "NO_AI", True)
    assert client.get("/config").json() == {"demo": False, "ai_enabled": False}
    for path in ("/jobs/1/analyze", "/research"):
        response = client.post(path)
        assert response.status_code == 403
        assert response.json() == {"detail": "AI is disabled by NO_AI"}

    resume = b"Python developer with FastAPI, SQL, React, and Docker project experience. " * 2
    uploaded = client.post("/resume", files={"file": ("resume.txt", io.BytesIO(resume), "text/plain")})
    assert uploaded.status_code == 200

    requests = []
    actual_async_client = httpx.AsyncClient

    def mock_async_client(*args, **kwargs):
        def respond(request):
            requests.append(str(request.url))
            return httpx.Response(200, json={"jobs": [{
                "id": "local-rank",
                "title": "Python FastAPI Intern",
                "absolute_url": "https://example.test/roles/local-rank",
                "content": "Build Python APIs with FastAPI and SQL.",
                "location": {"name": "Remote"},
            }]})

        kwargs["transport"] = httpx.MockTransport(respond)
        return actual_async_client(*args, **kwargs)

    monkeypatch.setattr(main.httpx, "AsyncClient", mock_async_client)
    refreshed = client.post("/jobs/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["fetched"] == 1
    assert len(requests) == 1
    ranked = client.get("/jobs").json()["jobs"]
    assert len(ranked) == 1
    assert ranked[0]["score_source"] == "Local"
    assert ranked[0]["score"] > 0
