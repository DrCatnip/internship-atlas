from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, select

from app.config import DEMO_MODE, NO_AI, load_env

from app.db import engine, get_session, init_db
from app.ingest.greenhouse import fetch_board
from app.ingest.lever import fetch_board as fetch_lever_board
from app.ingest.ashby import fetch_board as fetch_ashby_board
from app.ingest.common import FetchResult
from app.llm import analyze_match, review_cache_key
from app.models import Job, Profile, ResearchRun, ReviewCache, utc_now
from app.resume import detect_skills, digest, extract_text
from app.scoring import rank_jobs, score_job
from app.evaluation import router as evaluation_router
from app.sources import SourceBoard, configured_sources
from app.search_links import external_searches
from app.eligibility import check_eligibility
from app.research import active_jobs, execute_run, expire_run, profile_evidence, public_run, research_key
from datetime import timedelta


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if DEMO_MODE:
        from app.demo_seed import seed_demo_data

        seed_demo_data(engine)
    yield


app = FastAPI(title="Internship Atlas", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_credentials=False, allow_methods=["GET", "POST", "PUT"], allow_headers=["*"])
app.include_router(evaluation_router)


def require_not_demo() -> None:
    if DEMO_MODE:
        raise HTTPException(403, "Disabled in demo mode")


def require_ai_enabled() -> None:
    if DEMO_MODE:
        raise HTTPException(403, "Disabled in demo mode")
    if NO_AI:
        raise HTTPException(403, "AI is disabled by NO_AI")


def current_profile(session: Session) -> Profile | None:
    return session.exec(select(Profile).order_by(Profile.id.desc())).first()


def job_payload(job: Job, evidence: dict | None = None) -> dict:
    return {
        "id": job.id, "company": job.company, "title": job.title, "location": job.location,
        "url": job.url, "source": job.source, "score": job.ai_score if job.ai_score is not None else job.local_score,
        "score_source": "AI" if job.ai_score is not None else "Local", "reason": job.ai_reason,
        "matched_skills": json.loads(job.matched_skills_json), "missing_skills": json.loads(job.missing_skills_json),
        "last_seen": job.last_seen.isoformat().replace("+00:00", "Z"),
        "eligibility": check_eligibility(evidence, job.title, job.description) if evidence is not None else None,
    }


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/config")
def get_config() -> dict:
    return {"demo": DEMO_MODE, "ai_enabled": not DEMO_MODE and not NO_AI}


@app.get("/profile")
def get_profile(session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    if not profile:
        return {"uploaded": False}
    return {"uploaded": True, "filename": profile.filename, "skills": json.loads(profile.skills_json), "resume_version": profile.resume_hash[:12], "updated_at": profile.updated_at.isoformat().replace("+00:00", "Z")}


@app.post("/resume", dependencies=[Depends(require_not_demo)])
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
    return {"uploaded": True, "filename": profile.filename, "skills": json.loads(profile.skills_json), "resume_version": profile.resume_hash[:12]}


@app.post("/jobs/refresh", dependencies=[Depends(require_not_demo)])
async def refresh_jobs(force_archive: bool = False, session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    if not profile:
        raise HTTPException(400, "Upload a resume first")
    boards = configured_sources()
    if not boards:
        raise HTTPException(400, "No company boards configured")
    try:
        archive_grace_days = int(os.getenv("ARCHIVE_GRACE_DAYS", "14"))
        if archive_grace_days < 0:
            raise ValueError
    except ValueError as exc:
        raise HTTPException(500, "ARCHIVE_GRACE_DAYS must be a non-negative integer") from exc
    try:
        archive_min_ratio = float(os.getenv("ARCHIVE_MIN_RATIO", "0.5"))
        if not 0 <= archive_min_ratio <= 1:
            raise ValueError
    except ValueError as exc:
        raise HTTPException(500, "ARCHIVE_MIN_RATIO must be between 0 and 1") from exc
    previous_counts = {board.key: 0 for board in boards}
    for job in session.exec(select(Job).where(Job.archived == False)).all():  # noqa: E712
        for board in boards:
            if job.source_key.startswith(f"{board.key}:"):
                previous_counts[board.key] += 1
                break
    results: list[dict] = []
    failures: list[str] = []
    sources: list[dict] = []
    successful_boards: set[str] = set()
    suspicious_boards: list[dict] = []
    semaphore = asyncio.Semaphore(4)
    async with httpx.AsyncClient(timeout=20) as client:
        fetchers = {"Greenhouse": fetch_board, "Lever": fetch_lever_board, "Ashby": fetch_ashby_board}

        async def collect(board: SourceBoard) -> tuple[SourceBoard, FetchResult | None, str | None]:
            try:
                async with semaphore:
                    result = await fetchers[board.provider](client, board.board)
                    if not isinstance(result, FetchResult):
                        raise ValueError("Invalid source result")
                    return board, result, None
            except (httpx.HTTPError, ValueError) as exc:
                return board, None, type(exc).__name__

        for board, fetch_result, failure in await asyncio.gather(*(collect(board) for board in boards)):
            records = fetch_result.records if fetch_result else []
            results.extend(records)
            suspicious = bool(not force_archive and fetch_result and previous_counts[board.key] >= 4 and len(records) < archive_min_ratio * previous_counts[board.key])
            if suspicious:
                suspicious_boards.append({"board": board.key, "previous": previous_counts[board.key], "current": len(records)})
            if fetch_result is None:
                status = "unavailable"
            elif fetch_result.complete is not True:
                failure = "IncompleteFetch"
                status = "partial"
            elif suspicious:
                status = "suspicious"
            else:
                successful_boards.add(board.key)
                status = "checked"
            sources.append(board.summary(len(records), status))
            if failure:
                failures.append(f"{board.key}: {failure}")
    if failures and len(failures) == len(boards):
        raise HTTPException(502, "All job boards failed: " + ", ".join(failures))
    new_count = 0
    restored_count = 0
    for record in results:
        job = session.exec(select(Job).where(Job.source_key == record["source_key"])).first()
        if not job:
            job = Job(**record)
            new_count += 1
        else:
            if job.archived:
                restored_count += 1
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
        session.flush()
        returned_keys = {record["source_key"] for record in results}
        cutoff = utc_now() - timedelta(days=archive_grace_days)
        archived_count = 0
        if successful_boards:
            candidates = session.exec(select(Job).where(Job.archived == False, Job.last_seen < cutoff)).all()  # noqa: E712
            for job in candidates:
                if job.source_key in returned_keys:
                    continue
                if any(job.source_key.startswith(f"{board_key}:") for board_key in successful_boards):
                    job.archived = True
                    session.add(job)
                    archived_count += 1
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(500, "Could not save fetched jobs") from exc
    return {"fetched": len(results), "new": new_count, "archived": archived_count, "restored": restored_count, "forced": force_archive, "suspicious_boards": suspicious_boards, "boards": [board.key for board in boards], "errors": failures, "sources": sources}


@app.get("/jobs")
def list_jobs(session: Session = Depends(get_session)) -> dict:
    jobs = session.exec(select(Job).where(Job.archived == False)).all()  # noqa: E712
    coverage = [] if DEMO_MODE else [board.summary(sum(job.source_key.startswith(f"{board.key}:") for job in jobs)) for board in configured_sources()]
    profile = current_profile(session)
    evidence = profile_evidence(session, profile) if profile else None
    jobs = rank_jobs(jobs, evidence)
    links = [] if DEMO_MODE else external_searches(json.loads(profile.skills_json) if profile else [])
    return {"jobs": [job_payload(job, evidence) for job in jobs], "coverage": coverage, "external_searches": links}


@app.get("/jobs/archived")
def list_archived_jobs(session: Session = Depends(get_session)) -> dict:
    jobs = session.exec(select(Job).where(Job.archived == True).order_by(Job.last_seen.desc())).all()  # noqa: E712
    return {"jobs": [{
        "id": job.id,
        "company": job.company,
        "title": job.title,
        "url": job.url,
        "source": job.source,
        "last_seen": job.last_seen.isoformat().replace("+00:00", "Z"),
    } for job in jobs]}


@app.post("/jobs/{job_id}/analyze", dependencies=[Depends(require_ai_enabled)])
async def analyze_job(job_id: int, session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    job = session.get(Job, job_id)
    if not profile or not job:
        raise HTTPException(404, "Resume or job not found")
    if not os.getenv("GROQ_API_KEY"):
        raise HTTPException(400, "Add GROQ_API_KEY to .env to use AI analysis")
    cache_key = review_cache_key(profile.resume_hash, job.content_hash)
    cached = session.get(ReviewCache, cache_key)
    if cached:
        result = json.loads(cached.payload_json)
    elif job.ai_score is not None and job.ai_profile_hash == profile.resume_hash and job.ai_job_hash == job.content_hash:
        result = {
            "score": job.ai_score,
            "reason": job.ai_reason or "",
            "eligibility_flags": [],
        }
        session.add(ReviewCache(cache_key=cache_key, payload_json=json.dumps(result), method="legacy"))
        session.commit()
    else:
        try:
            result = await analyze_match(profile.resume_text, job.title, job.description)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in {401, 403}:
                raise HTTPException(status, "Groq authentication failed; check GROQ_API_KEY") from exc
            if status == 429:
                raise HTTPException(429, "Groq quota or rate limit reached; local ranking remains available") from exc
            raise HTTPException(502, "AI analysis failed; try again later") from exc
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            raise HTTPException(502, "AI analysis failed; try again later") from exc
        session.add(ReviewCache(cache_key=cache_key, payload_json=json.dumps(result), method="validated"))
    job.ai_score = result["score"]
    flags = result["eligibility_flags"]
    job.ai_reason = result["reason"] + (" Eligibility: " + "; ".join(flags) if flags else "")
    job.ai_profile_hash = profile.resume_hash
    job.ai_job_hash = job.content_hash
    session.add(job)
    session.commit()
    return job_payload(job, profile_evidence(session, profile))


@app.post("/research", status_code=202, dependencies=[Depends(require_ai_enabled)])
async def start_research(background_tasks: BackgroundTasks, force: bool = False, session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    if not profile:
        raise HTTPException(400, "Upload a resume first")
    jobs = active_jobs(session)
    if not jobs:
        raise HTTPException(400, "Fetch internships before starting research")
    running = session.exec(select(ResearchRun).where(ResearchRun.resume_hash == profile.resume_hash, ResearchRun.status.in_(["running", "queued"]))).all()
    for run in running:
        expire_run(run)
        session.add(run)
        if run.status != "failed":
            session.commit()
            return {**public_run(run), "cached": False}
    session.commit()
    key = research_key(profile, jobs)
    run = session.exec(select(ResearchRun).where(ResearchRun.cache_key == key)).first()
    if run and run.status == "completed" and not force and utc_now() - run.updated_at < timedelta(hours=6):
        return {**public_run(run), "cached": True}
    if not run:
        run = ResearchRun(cache_key=key, resume_hash=profile.resume_hash)
    else:
        run.status, run.mode = "queued", "pending"
        run.trace_json, run.result_json = "[]", "{}"
        run.model_calls = run.tool_calls = 0
        run.created_at = run.updated_at = utc_now()
    session.add(run)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        run = session.exec(select(ResearchRun).where(ResearchRun.cache_key == key)).one()
        return {**public_run(run), "cached": run.status == "completed"}
    session.refresh(run)
    response = {**public_run(run), "cached": False}
    background_tasks.add_task(execute_run, run.id, session.get_bind())
    return response


@app.get("/research/latest")
def latest_research(session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    if not profile:
        return {"status": "not_started"}
    run = session.exec(select(ResearchRun).where(ResearchRun.resume_hash == profile.resume_hash).order_by(ResearchRun.updated_at.desc())).first()
    if not run:
        return {"status": "not_started"}
    expire_run(run)
    session.add(run)
    session.commit()
    return {**public_run(run), "stale": run.cache_key != research_key(profile, active_jobs(session))}


@app.get("/research/{run_id}")
def get_research(run_id: int, session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    run = session.get(ResearchRun, run_id)
    if not profile or not run or run.resume_hash != profile.resume_hash:
        raise HTTPException(404, "Research for the current resume was not found")
    expire_run(run)
    session.add(run)
    session.commit()
    return {**public_run(run), "stale": run.cache_key != research_key(profile, active_jobs(session))}
