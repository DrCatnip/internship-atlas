from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.db import get_session, init_db
from app.ingest.greenhouse import fetch_board
from app.llm import analyze_match
from app.models import Job, Profile, utc_now
from app.resume import detect_skills, digest, extract_text
from app.scoring import score_job
from app.sources import configured_boards


def load_env() -> None:
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env")
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        key, _, value = line.strip().partition("=")
        if key and not key.startswith("#") and value and key not in os.environ:
            os.environ[key] = value


load_env()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Internship Atlas", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["*"])


def current_profile(session: Session) -> Profile | None:
    return session.exec(select(Profile).order_by(Profile.id.desc())).first()


def job_payload(job: Job) -> dict:
    return {
        "id": job.id, "company": job.company, "title": job.title, "location": job.location,
        "url": job.url, "source": job.source, "score": job.ai_score if job.ai_score is not None else job.local_score,
        "score_source": "AI" if job.ai_score is not None else "Local", "reason": job.ai_reason,
        "matched_skills": json.loads(job.matched_skills_json), "missing_skills": json.loads(job.missing_skills_json),
        "last_seen": job.last_seen.isoformat().replace("+00:00", "Z"),
    }


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/profile")
def get_profile(session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    if not profile:
        return {"uploaded": False}
    return {"uploaded": True, "filename": profile.filename, "skills": json.loads(profile.skills_json), "updated_at": profile.updated_at.isoformat().replace("+00:00", "Z")}


@app.post("/resume")
async def upload_resume(file: UploadFile = File(...), session: Session = Depends(get_session)) -> dict:
    content = await file.read(5_000_001)
    text = extract_text(file.filename or "", content)
    profile = current_profile(session)
    if not profile:
        profile = Profile(filename=file.filename or "resume.pdf", resume_text=text, resume_hash=digest(text))
    profile.filename = file.filename or "resume.pdf"
    profile.resume_text = text
    profile.resume_hash = digest(text)
    profile.skills_json = json.dumps(detect_skills(text))
    profile.updated_at = utc_now()
    session.add(profile)
    for job in session.exec(select(Job)).all():
        job.local_score, matched, missing = score_job(text, job.title, job.description)
        job.matched_skills_json = json.dumps(matched)
        job.missing_skills_json = json.dumps(missing)
        job.ai_score = None
        job.ai_reason = None
        session.add(job)
    session.commit()
    return {"uploaded": True, "filename": profile.filename, "skills": json.loads(profile.skills_json)}


@app.post("/jobs/refresh")
async def refresh_jobs(session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    if not profile:
        raise HTTPException(400, "Upload a resume first")
    boards = configured_boards()
    if not boards:
        raise HTTPException(400, "No company boards configured")
    results: list[dict] = []
    failures: list[str] = []
    sources: list[dict] = []
    semaphore = asyncio.Semaphore(4)
    async with httpx.AsyncClient(timeout=20) as client:
        async def collect(board: str) -> tuple[str, list[dict], str | None]:
            try:
                async with semaphore:
                    return board, await fetch_board(client, board), None
            except (httpx.HTTPError, ValueError) as exc:
                return board, [], type(exc).__name__

        for board, records, failure in await asyncio.gather(*(collect(board) for board in boards)):
            results.extend(records)
            sources.append({"board": board, "count": len(records), "status": "unavailable" if failure else "checked"})
            if failure:
                failures.append(f"{board}: {failure}")
    if failures and len(failures) == len(boards):
        raise HTTPException(502, "All job boards failed: " + ", ".join(failures))
    new_count = 0
    for record in results:
        job = session.exec(select(Job).where(Job.source_key == record["source_key"])).first()
        if not job:
            job = Job(**record)
            new_count += 1
        else:
            changed = job.content_hash != record["content_hash"]
            for key, value in record.items():
                setattr(job, key, value)
            if changed:
                job.ai_score = None
                job.ai_reason = None
        job.last_seen = utc_now()
        job.archived = False
        job.local_score, matched, missing = score_job(profile.resume_text, job.title, job.description)
        job.matched_skills_json = json.dumps(matched)
        job.missing_skills_json = json.dumps(missing)
        session.add(job)
    try:
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(500, "Could not save fetched jobs") from exc
    return {"fetched": len(results), "new": new_count, "boards": boards, "errors": failures, "sources": sources}


@app.get("/jobs")
def list_jobs(session: Session = Depends(get_session)) -> dict:
    jobs = session.exec(select(Job).where(Job.archived == False)).all()  # noqa: E712
    jobs.sort(key=lambda item: (item.ai_score if item.ai_score is not None else item.local_score or 0), reverse=True)
    coverage = [{"board": board, "count": sum(job.source_key.startswith(f"greenhouse:{board}:") for job in jobs)} for board in configured_boards()]
    return {"jobs": [job_payload(job) for job in jobs], "coverage": coverage}


@app.post("/jobs/{job_id}/analyze")
async def analyze_job(job_id: int, session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    job = session.get(Job, job_id)
    if not profile or not job:
        raise HTTPException(404, "Resume or job not found")
    if not os.getenv("GROQ_API_KEY"):
        raise HTTPException(400, "Add GROQ_API_KEY to .env to use AI analysis")
    if job.ai_score is not None and job.ai_profile_hash == profile.resume_hash and job.ai_job_hash == job.content_hash:
        return job_payload(job)
    try:
        result = await analyze_match(profile.resume_text, job.title, job.description)
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
        raise HTTPException(502, "AI analysis failed; try again later") from exc
    job.ai_score = result["score"]
    flags = result["eligibility_flags"]
    job.ai_reason = result["reason"] + (" Eligibility: " + "; ".join(flags) if flags else "")
    job.ai_profile_hash = profile.resume_hash
    job.ai_job_hash = job.content_hash
    session.add(job)
    session.commit()
    return job_payload(job)
