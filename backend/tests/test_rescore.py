from __future__ import annotations

import json
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine, select

from app.models import Job, Profile
from app.resume import detect_skills
from app.scoring import score_job
from scripts import rescore


RESUME_TEXT = "Python developer working with Spark and Tableau."
RESUME_HASH = "fixture-resume-hash"
RESCORE_FIELDS = {"local_score", "matched_skills_json", "missing_skills_json"}


def _database(tmp_path: Path, job_count: int = 21):
    engine = create_engine(f"sqlite:///{(tmp_path / 'rescore.db').as_posix()}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Profile(
            filename="resume.txt",
            resume_text=RESUME_TEXT,
            resume_hash=RESUME_HASH,
            skills_json='["old vocabulary"]',
        ))
        for index in range(job_count):
            is_new_top_candidate = index == job_count - 1
            session.add(Job(
                source_key=f"fixture:{index}",
                company=f"Company {index}",
                title="Python Spark Tableau Internship" if is_new_top_candidate else "Java Internship",
                description="Python Spark Tableau analysis" if is_new_top_candidate else "Java backend work",
                url=f"https://example.test/{index}",
                content_hash=f"hash-{index}",
                archived=index == 0,
                local_score=1 if is_new_top_candidate else 90,
                matched_skills_json='["stale match"]',
                missing_skills_json='["stale missing"]',
                ai_score=73 + index,
                ai_reason=f"AI reason {index}",
                ai_profile_hash=f"profile-{index}",
                ai_job_hash=f"job-{index}",
            ))
        session.commit()
    return engine


def _snapshot(engine):
    with Session(engine) as session:
        profile = session.exec(select(Profile)).one()
        jobs = session.exec(select(Job).order_by(Job.id)).all()
        return profile.model_dump(), [job.model_dump() for job in jobs]


def test_rescore_updates_only_local_fields_and_includes_archived_jobs(tmp_path: Path, monkeypatch, capsys):
    engine = _database(tmp_path)
    profile_before, jobs_before = _snapshot(engine)
    monkeypatch.setattr(rescore, "engine", engine)

    rescore.main([])
    output = capsys.readouterr().out
    assert "Jobs rescored: 21" in output
    assert "Average local score before:" in output
    assert "Average local score after:" in output
    assert "Top-20 jobs replaced: 1" in output

    jobs_before_by_id = {job["id"]: job for job in jobs_before}
    with Session(engine) as session:
        profile = session.exec(select(Profile)).one()
        jobs = session.exec(select(Job).order_by(Job.id)).all()
        assert json.loads(profile.skills_json) == detect_skills(RESUME_TEXT)
        assert profile.skills_json != profile_before["skills_json"]
        assert all(
            profile.model_dump()[key] == value
            for key, value in profile_before.items()
            if key != "skills_json"
        )
        assert sum(job.archived for job in jobs) == 1
        assert any(job.archived and job.local_score != jobs_before_by_id[job.id]["local_score"] for job in jobs)
        for job in jobs:
            expected = score_job(RESUME_TEXT, job.title, job.description)
            assert (job.local_score, json.loads(job.matched_skills_json), json.loads(job.missing_skills_json)) == expected
            assert all(
                job.model_dump()[key] == value
                for key, value in jobs_before_by_id[job.id].items()
                if key not in RESCORE_FIELDS
            )


def test_rescore_dry_run_writes_nothing(tmp_path: Path, monkeypatch, capsys):
    engine = _database(tmp_path, job_count=3)
    before = _snapshot(engine)
    monkeypatch.setattr(rescore, "engine", engine)

    rescore.main(["--dry-run"])

    output = capsys.readouterr().out
    assert "Dry run: no changes written." in output
    assert "Jobs rescored: 3" in output
    assert _snapshot(engine) == before
