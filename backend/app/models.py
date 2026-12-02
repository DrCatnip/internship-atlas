from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum

from sqlalchemy import Column, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.clock import today


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ApplicationStatus(str, Enum):
    saved = "saved"
    shortlisted = "shortlisted"
    drafted = "drafted"
    applied = "applied"
    followed_up = "followed_up"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"
    withdrawn = "withdrawn"


class FollowUpStatus(str, Enum):
    pending = "pending"
    done = "done"
    skipped = "skipped"
    cancelled = "cancelled"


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


class Application(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_application_job_id"),
    )

    id: int | None = Field(default=None, primary_key=True)
    job_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("job.id", ondelete="SET NULL"), index=True),
    )
    company: str = Field(max_length=200)
    title: str = Field(max_length=300)
    location: str = Field(default="", max_length=200)
    url: str = Field(max_length=2048)
    status: str = Field(default="saved", max_length=24, index=True)
    applied_on: date | None = None
    notes: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    created_on: date = Field(default_factory=today)
    updated_on: date = Field(default_factory=today)


class ApplicationEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    application_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("application.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    from_status: str | None = Field(default=None, max_length=24)
    to_status: str = Field(max_length=24)
    timestamp: datetime = Field(default_factory=utc_now)
    note: str | None = Field(default=None, sa_column=Column(String(1000), nullable=True))


class Contact(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    application_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("application.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    name: str = Field(max_length=150)
    role: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=254)
    linkedin_url: str | None = Field(default=None, max_length=500)
    notes: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    created_on: date = Field(default_factory=today)


class FollowUp(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint(
            "application_id",
            "rule_offset_days",
            name="uq_follow_up_application_rule_offset",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    application_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("application.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    due_on: date
    kind: str = Field(max_length=80)
    status: str = Field(default="pending", max_length=20, index=True)
    draft_text: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    auto_generated: bool = False
    rule_offset_days: int | None = None
    created_on: date = Field(default_factory=today)


class OutreachDraft(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    application_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("application.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    tone: str = Field(max_length=40)
    payload_json: str = Field(default="{}", sa_column=Column(Text, nullable=False, default="{}"))
    edited_text: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    grounded: bool = False
    created_on: date = Field(default_factory=today)

