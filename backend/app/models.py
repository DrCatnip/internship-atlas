from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, String
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Profile(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    filename: str
    resume_text: str
    resume_hash: str
    skills_json: str = "[]"
    updated_at: datetime = Field(default_factory=utc_now)


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    source_key: str = Field(sa_column=Column(String, unique=True, index=True, nullable=False))
    company: str
    title: str
    location: str = "Unknown"
    description: str
    url: str
    source: str = "Greenhouse"
    content_hash: str
    last_seen: datetime = Field(default_factory=utc_now)
    archived: bool = False
    local_score: int | None = None
    matched_skills_json: str = "[]"
    missing_skills_json: str = "[]"
    ai_score: int | None = None
    ai_reason: str | None = None
    ai_profile_hash: str | None = None
    ai_job_hash: str | None = None


class ResumeAnalysis(SQLModel, table=True):
    cache_key: str = Field(primary_key=True)
    payload_json: str
    method: str
    created_at: datetime = Field(default_factory=utc_now)


class ResearchRun(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    cache_key: str = Field(sa_column=Column(String, unique=True, index=True, nullable=False))
    resume_hash: str = Field(index=True)
    status: str = "queued"
    mode: str = "pending"
    trace_json: str = "[]"
    result_json: str = "{}"
    model_calls: int = 0
    tool_calls: int = 0
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ReviewCache(SQLModel, table=True):
    cache_key: str = Field(primary_key=True)
    payload_json: str
    method: str
    created_at: datetime = Field(default_factory=utc_now)


class Evaluation(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    resume_hash: str = Field(index=True)
    snapshot_json: str
    labels_json: str = "{}"
    status: str = "draft"
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None

