from __future__ import annotations

import json
import os
import random
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, select

from app.db import get_session
from app.eligibility import RULE_VERSION, check_eligibility
from app.evaluation_metrics import markdown_report, metrics_for_export
from app.models import Evaluation, Job, Profile, ResearchRun, utc_now
from app.research import active_jobs, profile_evidence, research_key
from app.scoring import rank_jobs
from app.skills_vocab import SKILLS_VERSION

router = APIRouter(prefix="/evaluations", tags=["evaluation"])
SAMPLE_SIZE = 20
SAMPLING_METHOD = "Union of app top five, local-baseline top five, and a valid existing agent shortlist, filled with evenly spaced roles across app ranks; shuffled for labeling."


class CreateEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    label_origin: Literal["human", "ai"] = "human"


class Label(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    job_id: int
    rank: int | None = Field(default=None, ge=1, le=SAMPLE_SIZE)
    relevance: Literal["suitable", "unsuitable", "uncertain"] | None = None
    notes: str = Field(default="", max_length=500)


class LabelsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    labels: list[Label] = Field(max_length=SAMPLE_SIZE)


def current_profile(session: Session) -> Profile:
    profile = session.exec(select(Profile).order_by(Profile.id.desc())).first()
    if not profile:
        raise HTTPException(400, "Upload a resume before creating an evaluation")
    return profile


def get_evaluation(session: Session, evaluation_id: int) -> Evaluation:
    evaluation = session.get(Evaluation, evaluation_id)
    if not evaluation:
        raise HTTPException(404, "Evaluation not found")
    return evaluation


def export_data(evaluation: Evaluation) -> dict:
    return {"format_version": 1, "id": evaluation.id, "status": evaluation.status, "resume_hash": evaluation.resume_hash, "created_at": evaluation.created_at.isoformat(), "completed_at": evaluation.completed_at.isoformat() if evaluation.completed_at else None, "snapshot": json.loads(evaluation.snapshot_json), "labels": json.loads(evaluation.labels_json)}


def public_evaluation(evaluation: Evaluation, session: Session) -> dict:
    data = export_data(evaluation)
    snapshot, labels = data["snapshot"], data["labels"]
    revealed = evaluation.status == "completed"
    profile = session.exec(select(Profile).order_by(Profile.id.desc())).first()
    # Do not return rankings, model scores, or computed eligibility before completion.
    visible_fields = {"id", "title", "company", "location", "description", "url", "source"}
    result = {key: data[key] for key in ("id", "status", "created_at", "completed_at")}
    result["label_origin"] = snapshot.get("label_origin", "human")
    result.update(sample_size=len(snapshot["roles"]), labeled=sum(label.get("rank") is not None for label in labels.values()), labels=labels, sampling_method=SAMPLING_METHOD, resume_version=evaluation.resume_hash[:12], resume_changed=not profile or profile.resume_hash != evaluation.resume_hash, roles=[{key: value for key, value in role.items() if revealed or key in visible_fields} for role in snapshot["roles"]], metrics=metrics_for_export(data) if revealed else None)
    return result


@router.post("", status_code=201)
def create_evaluation(body: CreateEvaluation | None = None, session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    jobs = active_jobs(session)
    if len(jobs) < SAMPLE_SIZE:
        raise HTTPException(400, f"At least {SAMPLE_SIZE} active internships are needed; {len(jobs)} are available")
    evidence = profile_evidence(session, profile)
    ordered = rank_jobs(jobs, evidence)
    local = sorted(jobs, key=lambda job: (-(job.local_score or 0), job.id))
    run = session.exec(select(ResearchRun).where(ResearchRun.resume_hash == profile.resume_hash, ResearchRun.status == "completed", ResearchRun.mode == "agent", ResearchRun.cache_key == research_key(profile, jobs)).order_by(ResearchRun.updated_at.desc())).first()
    agent = None
    if run:
        ids = [item["id"] for item in json.loads(run.result_json).get("shortlist", [])][:5]
        if ids and set(ids).issubset({job.id for job in jobs}):
            agent = {"run_id": run.id, "job_ids": list(dict.fromkeys(ids))}
    selected = list(dict.fromkeys([job.id for job in ordered[:5]] + [job.id for job in local[:5]] + (agent["job_ids"] if agent else [])))
    remaining = [job.id for job in ordered if job.id not in selected]
    slots = SAMPLE_SIZE - len(selected)
    for index in range(slots):
        position = round(index * (len(remaining) - 1) / (slots - 1)) if slots > 1 else len(remaining) // 2
        selected.append(remaining[position])
    chosen = set(selected)
    app_order = [job.id for job in ordered if job.id in chosen]
    local_order = [job.id for job in local if job.id in chosen]
    app_ranks = {job_id: index + 1 for index, job_id in enumerate(app_order)}
    local_ranks = {job_id: index + 1 for index, job_id in enumerate(local_order)}
    global_ranks = {job.id: index + 1 for index, job in enumerate(ordered)}
    roles = []
    for job in jobs:
        if job.id in chosen:
            roles.append({"id": job.id, "source_key": job.source_key, "content_hash": job.content_hash, "title": job.title, "company": job.company, "location": job.location, "description": job.description, "url": job.url, "source": job.source, "app_rank": app_ranks[job.id], "local_rank": local_ranks[job.id], "global_app_rank": global_ranks[job.id], "app_score": job.ai_score if job.ai_score is not None else job.local_score, "score_source": "AI" if job.ai_score is not None else "Local", "local_score": job.local_score, "eligibility": check_eligibility(evidence, job.title, job.description)})
    seed = uuid4().hex
    random.Random(seed).shuffle(roles)
    snapshot = {"roles": roles, "app_order": app_order, "local_order": local_order, "agent": agent, "dataset_kind": "demo" if any(job.source.casefold() in {"demo", "synthetic"} for job in jobs if job.id in chosen) else "personal", "sampling_method": SAMPLING_METHOD, "shuffle_seed": seed, "inventory_size": len(jobs), "ranking_version": "app-order-2/local-2", "skills_version": SKILLS_VERSION, "eligibility_version": RULE_VERSION, "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")}
    snapshot["label_origin"] = body.label_origin if body else "human"
    evaluation = Evaluation(resume_hash=profile.resume_hash, snapshot_json=json.dumps(snapshot))
    session.add(evaluation)
    session.commit()
    session.refresh(evaluation)
    return public_evaluation(evaluation, session)


@router.get("/latest")
def latest_evaluation(session: Session = Depends(get_session)) -> dict:
    profile = current_profile(session)
    evaluation = session.exec(select(Evaluation).where(Evaluation.resume_hash == profile.resume_hash).order_by(Evaluation.created_at.desc(), Evaluation.id.desc())).first()
    return public_evaluation(evaluation, session) if evaluation else {"status": "not_started"}


@router.get("/{evaluation_id}")
def read_evaluation(evaluation_id: int, session: Session = Depends(get_session)) -> dict:
    return public_evaluation(get_evaluation(session, evaluation_id), session)


@router.put("/{evaluation_id}/labels")
def save_labels(evaluation_id: int, body: LabelsRequest, session: Session = Depends(get_session)) -> dict:
    evaluation = get_evaluation(session, evaluation_id)
    if evaluation.status != "draft":
        raise HTTPException(409, "Labels are locked after results are revealed; create a new evaluation to label again")
    ids = {role["id"] for role in json.loads(evaluation.snapshot_json)["roles"]}
    incoming = [label.job_id for label in body.labels]
    if len(incoming) != len(set(incoming)) or not set(incoming).issubset(ids):
        raise HTTPException(422, "Labels must reference unique roles in this evaluation")
    labels = json.loads(evaluation.labels_json)
    for label in body.labels:
        labels[str(label.job_id)] = label.model_dump(exclude={"job_id"})
    assigned = [label["rank"] for label in labels.values() if label.get("rank") is not None]
    if len(assigned) != len(set(assigned)):
        raise HTTPException(422, "Each reference rank must be unique; clear a rank before reassigning it")
    evaluation.labels_json = json.dumps(labels)
    session.add(evaluation)
    session.commit()
    return public_evaluation(evaluation, session)


@router.post("/{evaluation_id}/complete")
def complete_evaluation(evaluation_id: int, session: Session = Depends(get_session)) -> dict:
    evaluation = get_evaluation(session, evaluation_id)
    if evaluation.status == "completed":
        return public_evaluation(evaluation, session)
    data = export_data(evaluation)
    data["status"] = "completed"
    try:
        metrics_for_export(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    evaluation.status = "completed"
    evaluation.completed_at = utc_now()
    session.add(evaluation)
    session.commit()
    return public_evaluation(evaluation, session)


@router.get("/{evaluation_id}/export")
def download_evaluation(evaluation_id: int, session: Session = Depends(get_session)) -> Response:
    evaluation = get_evaluation(session, evaluation_id)
    if evaluation.status != "completed":
        raise HTTPException(409, "Complete the reference ranking before exporting the model rankings")
    return Response(json.dumps(export_data(evaluation), indent=2), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="evaluation-{evaluation_id}.json"'})


@router.get("/{evaluation_id}/report")
def download_report(evaluation_id: int, session: Session = Depends(get_session)) -> Response:
    evaluation = get_evaluation(session, evaluation_id)
    if evaluation.status != "completed":
        raise HTTPException(409, "Complete all 20 reference ranks before generating a report")
    return Response(markdown_report(export_data(evaluation)), media_type="text/markdown", headers={"Content-Disposition": f'attachment; filename="evaluation-{evaluation_id}.md"'})
