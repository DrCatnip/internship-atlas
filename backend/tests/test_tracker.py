from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect
from sqlmodel import SQLModel, create_engine, select

from app import clock
from app import db
from app.db import get_session
from app.models import (
    Application,
    ApplicationEvent,
    Contact,
    Evaluation,
    FollowUp,
    Job,
    OutreachDraft,
    Profile,
    ResearchRun,
    ResumeAnalysis,
    ReviewCache,
)


def test_today_uses_configured_timezone(monkeypatch):
    requested_zones = []

    class FrozenDateTime:
        @classmethod
        def now(cls, tz=None):
            value = datetime(2026, 12, 31, 12, 30, tzinfo=timezone.utc)
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)

    def fixed_zone(name):
        requested_zones.append(name)
        return timezone(timedelta(hours=14))

    monkeypatch.setattr(clock, "datetime", FrozenDateTime)
    monkeypatch.setattr(clock, "ZoneInfo", fixed_zone)
    monkeypatch.setenv("APP_TIMEZONE", "Pacific/Kiritimati")
    assert clock.today() == date(2027, 1, 1)
    assert requested_zones == ["Pacific/Kiritimati"]


def _session(client):
    dependency = client.app.dependency_overrides[get_session]()
    session = next(dependency)
    return session, dependency


def test_manual_application_status_history_and_follow_up_dates(client, monkeypatch):
    frozen_today = date(2026, 12, 2)
    monkeypatch.setattr(clock, "today", lambda: frozen_today)
    created = client.post(
        "/applications",
        json={
            "company": "Example Labs",
            "title": "Backend Intern",
            "location": "Remote",
            "url": "https://example.test/jobs/1",
            "notes": "Met the team at a campus event.",
        },
    )
    assert created.status_code == 201
    application_id = created.json()["id"]
    assert created.json()["status"] == "saved"
    assert len(created.json()["events"]) == 1
    assert created.json()["events"][0]["from_status"] is None

    moved = client.patch(
        f"/applications/{application_id}",
        json={"status": "applied", "event_note": "Submitted online"},
    )
    assert moved.status_code == 200
    assert moved.json()["applied_on"] == frozen_today.isoformat()
    assert [item["due_on"] for item in moved.json()["follow_ups"]] == [
        "2026-12-09",
        "2026-12-16",
    ]
    assert moved.json()["events"][-1]["from_status"] == "saved"
    assert moved.json()["events"][-1]["to_status"] == "applied"
    assert moved.json()["events"][-1]["note"] == "Submitted online"

    # Repeating the same status is idempotent and creates no duplicate event/reminder.
    repeated = client.patch(f"/applications/{application_id}", json={"status": "applied"})
    assert len(repeated.json()["events"]) == 2
    assert len(repeated.json()["follow_ups"]) == 2
    shortlisted = client.patch(
        f"/applications/{application_id}",
        json={"status": "shortlisted"},
    ).json()
    returned_to_applied = client.patch(
        f"/applications/{application_id}",
        json={"status": "applied"},
    ).json()
    assert len(returned_to_applied["follow_ups"]) == 2
    assert len(returned_to_applied["events"]) == len(shortlisted["events"]) + 1

    rescheduled = client.patch(
        f"/applications/{application_id}",
        json={"applied_on": "2026-12-10"},
    )
    assert [item["due_on"] for item in rescheduled.json()["follow_ups"]] == [
        "2026-12-17",
        "2026-12-24",
    ]

    interview = client.patch(
        f"/applications/{application_id}",
        json={"status": "interview"},
    )
    assert {item["status"] for item in interview.json()["follow_ups"]} == {"cancelled"}
    assert interview.json()["events"][-1]["from_status"] == "applied"
    session, dependency = _session(client)
    try:
        events = session.exec(
            select(ApplicationEvent)
            .where(ApplicationEvent.application_id == application_id)
            .order_by(ApplicationEvent.timestamp, ApplicationEvent.id)
        ).all()
        assert [event.to_status for event in events] == [
            "saved",
            "applied",
            "shortlisted",
            "applied",
            "interview",
        ]
        assert [event.from_status for event in events] == [
            None,
            "saved",
            "applied",
            "shortlisted",
            "applied",
        ]
    finally:
        session.close()
        dependency.close()

    listed = client.get("/applications?status=interview")
    assert listed.status_code == 200
    assert listed.json()["applications"][0]["next_follow_up_on"] is None
    assert client.get("/applications?status=not-a-status").status_code == 422


def test_follow_up_lists_actions_and_custom_follow_up(client, monkeypatch):
    frozen_today = date(2026, 12, 2)
    monkeypatch.setattr(clock, "today", lambda: frozen_today)
    due_today = client.post(
        "/applications",
        json={
            "company": "Due Today Co",
            "title": "Engineer Intern",
            "url": "https://example.test/today",
            "status": "applied",
            "applied_on": "2026-11-25",
        },
    ).json()
    overdue = client.post(
        "/applications",
        json={
            "company": "Overdue Co",
            "title": "Analyst Intern",
            "url": "https://example.test/overdue",
            "status": "applied",
            "applied_on": "2026-11-10",
        },
    ).json()

    due = client.get("/followups/due").json()["followups"]
    assert len(due) == 1
    assert due[0]["application_id"] == due_today["id"]
    assert due[0]["company"] == "Due Today Co"
    assert due[0]["title"] == "Engineer Intern"
    assert due[0]["application_status"] == "applied"
    assert due[0]["days_overdue"] == 0

    late = client.get("/followups/overdue").json()["followups"]
    assert {item["application_id"] for item in late} == {overdue["id"]}
    assert all(item["days_overdue"] > 0 for item in late)

    upcoming = client.get("/followups/upcoming?days=7").json()["followups"]
    assert {(item["application_id"], item["kind"]) for item in upcoming} == {
        (due_today["id"], "second")
    }
    assert client.get("/followups/upcoming?days=0").status_code == 422

    first = due[0]
    completed = client.post(f"/followups/{first['id']}/done")
    assert completed.status_code == 200
    assert completed.json()["status"] == "done"
    assert completed.json()["application_status"] == "followed_up"
    assert client.get(f"/applications/{due_today['id']}").json()["events"][-1]["to_status"] == "followed_up"

    overdue_id = late[0]["id"]
    skipped = client.post(f"/followups/{overdue_id}/skip")
    assert skipped.json()["status"] == "skipped"
    assert skipped.json()["days_overdue"] > 0

    second = upcoming[0]
    snoozed = client.post(
        f"/followups/{second['id']}/snooze",
        json={"days": 3},
    )
    assert snoozed.json()["due_on"] == "2026-12-05"
    assert snoozed.json()["days_overdue"] == 0
    assert client.post(
        f"/followups/{second['id']}/snooze",
        json={"days": 31},
    ).status_code == 422
    assert client.post(
        f"/followups/{second['id']}/snooze",
        json={"days": 0},
    ).status_code == 422
    min_snooze = client.post(
        f"/followups/{second['id']}/snooze",
        json={"days": 1},
    )
    assert min_snooze.status_code == 200
    assert min_snooze.json()["due_on"] == "2026-12-03"
    max_snooze = client.post(
        f"/followups/{second['id']}/snooze",
        json={"days": 30},
    )
    assert max_snooze.status_code == 200
    assert max_snooze.json()["due_on"] == "2027-01-01"

    custom = client.post(
        f"/applications/{due_today['id']}/followups",
        json={"due_on": "2026-12-20", "draft_text": "Check in after the event."},
    )
    assert custom.status_code == 201
    assert custom.json()["kind"] == "custom"
    assert custom.json()["company"] == "Due Today Co"
    assert custom.json()["title"] == "Engineer Intern"
    assert custom.json()["application_status"] == "followed_up"
    assert custom.json()["days_overdue"] == 0


def test_follow_up_date_query_boundaries(client, monkeypatch):
    frozen_today = date(2026, 12, 2)
    monkeypatch.setattr(clock, "today", lambda: frozen_today)
    application = client.post(
        "/applications",
        json={
            "company": "Boundary Co",
            "title": "Engineering Intern",
            "url": "https://example.test/boundary",
            "status": "applied",
            "applied_on": "2026-11-25",
        },
    ).json()
    application_id = application["id"]
    yesterday = client.post(
        f"/applications/{application_id}/followups",
        json={"due_on": "2026-12-01", "kind": "yesterday"},
    ).json()
    eight_days = client.post(
        f"/applications/{application_id}/followups",
        json={"due_on": "2026-12-10", "kind": "eight_days"},
    ).json()

    due = client.get("/followups/due").json()["followups"]
    assert [(item["kind"], item["due_on"]) for item in due] == [
        ("first", "2026-12-02")
    ]
    overdue = client.get("/followups/overdue").json()["followups"]
    assert [(item["id"], item["days_overdue"]) for item in overdue] == [
        (yesterday["id"], 1)
    ]
    upcoming = client.get("/followups/upcoming?days=7").json()["followups"]
    assert [(item["kind"], item["due_on"]) for item in upcoming] == [
        ("second", "2026-12-09")
    ]
    assert eight_days["id"] not in {item["id"] for item in upcoming}


@pytest.mark.parametrize("finalized_status", ["done", "skipped"])
def test_editing_applied_date_only_moves_pending_auto_follow_ups(
    client, monkeypatch, finalized_status
):
    frozen_today = date(2026, 12, 2)
    monkeypatch.setattr(clock, "today", lambda: frozen_today)
    application = client.post(
        "/applications",
        json={
            "company": "Dates Co",
            "title": "Intern",
            "url": "https://example.test/dates",
            "status": "applied",
            "applied_on": "2026-11-25",
        },
    ).json()
    application_id = application["id"]
    session, dependency = _session(client)
    try:
        follow_ups = session.exec(
            select(FollowUp)
            .where(FollowUp.application_id == application_id)
            .order_by(FollowUp.rule_offset_days)
        ).all()
        follow_ups[0].status = finalized_status
        session.add(follow_ups[0])
        session.commit()
        first_id = follow_ups[0].id
        second_id = follow_ups[1].id
        first_due = follow_ups[0].due_on
    finally:
        session.close()
        dependency.close()

    updated = client.patch(
        f"/applications/{application_id}",
        json={"applied_on": "2026-12-01"},
    )
    assert updated.status_code == 200
    follow_ups_by_id = {item["id"]: item for item in updated.json()["follow_ups"]}
    assert follow_ups_by_id[first_id]["status"] == finalized_status
    assert follow_ups_by_id[first_id]["due_on"] == first_due.isoformat()
    assert follow_ups_by_id[second_id]["status"] == "pending"
    assert follow_ups_by_id[second_id]["due_on"] == "2026-12-15"


@pytest.mark.parametrize("terminal_status", ["interview", "offer", "rejected", "withdrawn"])
def test_each_terminal_status_cancels_pending_follow_ups(
    client, monkeypatch, terminal_status
):
    monkeypatch.setattr(clock, "today", lambda: date(2026, 12, 2))
    application = client.post(
        "/applications",
        json={
            "company": "Terminal Co",
            "title": "Intern",
            "url": "https://example.test/terminal",
            "status": "applied",
            "applied_on": "2026-12-02",
        },
    ).json()
    response = client.patch(
        f"/applications/{application['id']}",
        json={"status": terminal_status},
    )
    assert response.status_code == 200
    assert {item["status"] for item in response.json()["follow_ups"]} == {"cancelled"}


def test_terminal_status_keeps_cancelled_follow_ups_and_only_recreates_missing_future(
    client, monkeypatch
):
    from app.models import FollowUpStatus

    frozen_today = date(2026, 12, 2)
    monkeypatch.setattr(clock, "today", lambda: frozen_today)
    application = client.post(
        "/applications",
        json={
            "company": "Example",
            "title": "Intern",
            "url": "https://example.test/role",
            "status": "applied",
            "applied_on": "2026-11-22",
        },
    ).json()
    application_id = application["id"]
    initial = application["follow_ups"]
    assert [(item["kind"], item["due_on"]) for item in initial] == [
        ("first", "2026-11-29"),
        ("second", "2026-12-06"),
    ]

    interview = client.patch(
        f"/applications/{application_id}",
        json={"status": "interview"},
    ).json()
    assert {item["status"] for item in interview["follow_ups"]} == {"cancelled"}

    back_to_applied = client.patch(
        f"/applications/{application_id}",
        json={"status": "applied"},
    ).json()
    assert {item["status"] for item in back_to_applied["follow_ups"]} == {"cancelled"}

    session, dependency = _session(client)
    try:
        second = session.exec(
            select(FollowUp).where(
                FollowUp.application_id == application_id,
                FollowUp.kind == "second",
            )
        ).one()
        session.delete(second)
        session.commit()
    finally:
        session.close()
        dependency.close()

    followed_up = client.patch(
        f"/applications/{application_id}",
        json={"status": "followed_up"},
    ).json()
    by_kind = {item["kind"]: item for item in followed_up["follow_ups"]}
    assert by_kind["first"]["status"] == FollowUpStatus.cancelled.value
    assert by_kind["second"]["status"] == FollowUpStatus.pending.value
    assert by_kind["second"]["due_on"] == "2026-12-06"


def test_job_application_creation_is_idempotent_and_copies_job_fields(client):
    session, dependency = _session(client)
    try:
        job = Job(
            source_key="greenhouse:example:tracker-role",
            company="Example Labs",
            title="Data Intern",
            location="Remote",
            description="Build useful tools.",
            url="https://example.test/jobs/data",
            content_hash="tracker-role-hash",
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        job_id = job.id
    finally:
        session.close()
        dependency.close()

    first = client.post("/applications", json={"job_id": job_id})
    assert first.status_code == 201
    assert first.json()["company"] == "Example Labs"
    assert first.json()["title"] == "Data Intern"
    assert first.json()["location"] == "Remote"
    assert first.json()["url"] == "https://example.test/jobs/data"

    duplicate = client.post("/applications", json={"job_id": job_id})
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == first.json()["id"]
    assert client.get("/applications").json()["applications"] == [
        {
            key: value
            for key, value in duplicate.json().items()
            if key not in {"events", "contacts", "follow_ups", "outreach_drafts"}
        }
    ]


def test_contact_crud_and_validation(client):
    application = client.post(
        "/applications",
        json={
            "company": "Northwind Demo",
            "title": "Platform Intern",
            "url": "https://example.test/platform",
        },
    ).json()
    application_id = application["id"]
    assert client.get(f"/applications/{application_id}").status_code == 200

    invalid = client.post(
        f"/applications/{application_id}/contacts",
        json={"name": "Contact", "email": "not-an-email"},
    )
    assert invalid.status_code == 422
    invalid_linkedin = client.post(
        f"/applications/{application_id}/contacts",
        json={"name": "Contact", "linkedin_url": "https://example.com/in/person"},
    )
    assert invalid_linkedin.status_code == 422

    created = client.post(
        f"/applications/{application_id}/contacts",
        json={
            "name": "Taylor Recruiter",
            "role": "Campus Recruiter",
            "email": "taylor@example.test",
            "linkedin_url": "https://www.linkedin.com/in/taylor-example",
        },
    )
    assert created.status_code == 201
    contact_id = created.json()["id"]
    details = client.get(f"/applications/{application_id}").json()
    assert details["contact_count"] == 1
    assert details["contacts"][0]["email"] == "taylor@example.test"

    updated = client.patch(
        f"/contacts/{contact_id}",
        json={"role": "University Recruiter", "email": None},
    )
    assert updated.status_code == 200
    assert updated.json()["role"] == "University Recruiter"
    assert updated.json()["email"] is None

    assert client.delete(f"/contacts/{contact_id}").status_code == 204
    assert client.get(f"/applications/{application_id}").json()["contact_count"] == 0


def test_application_validation_and_delete_removes_related_rows(client):
    assert client.post("/applications", json={}).status_code == 422
    assert client.post(
        "/applications",
        json={
            "company": "Example",
            "title": "Intern",
            "url": "https://example.test/job",
            "status": "hired",
        },
    ).status_code == 422
    assert client.post(
        "/applications",
        json={
            "company": "Example",
            "title": "Intern",
            "url": "https://example.test/job",
            "applied_on": "not-a-date",
        },
    ).status_code == 422
    assert client.post(
        "/applications",
        json={
            "company": "Example",
            "title": "Intern",
            "url": "https://example.test/job",
            "notes": "x" * 10_001,
        },
    ).status_code == 422

    application = client.post(
        "/applications",
        json={
            "company": "Example",
            "title": "Intern",
            "url": "https://example.test/job",
            "status": "applied",
        },
    ).json()
    application_id = application["id"]
    assert client.post(
        f"/applications/{application_id}/contacts",
        json={"name": "Recruiter"},
    ).status_code == 201
    session, dependency = _session(client)
    try:
        session.add(
            OutreachDraft(
                application_id=application_id,
                tone="warm",
                payload_json='{"draft":"Hello"}',
                grounded=False,
            )
        )
        session.commit()
    finally:
        session.close()
        dependency.close()
    assert client.delete(f"/applications/{application_id}").status_code == 204
    assert client.get(f"/applications/{application_id}").status_code == 404

    session, dependency = _session(client)
    try:
        assert session.exec(
            select(Application).where(Application.id == application_id)
        ).first() is None
        assert session.exec(
            select(ApplicationEvent).where(
                ApplicationEvent.application_id == application_id
            )
        ).all() == []
        assert session.exec(
            select(Contact).where(Contact.application_id == application_id)
        ).all() == []
        assert session.exec(
            select(FollowUp).where(FollowUp.application_id == application_id)
        ).all() == []
        assert session.exec(
            select(OutreachDraft).where(
                OutreachDraft.application_id == application_id
            )
        ).all() == []
    finally:
        session.close()
        dependency.close()


def test_init_db_adds_new_tracker_tables_to_existing_database(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'existing.db').as_posix()}")
    existing_models = (
        Profile,
        Job,
        ResumeAnalysis,
        ResearchRun,
        ReviewCache,
        Evaluation,
    )
    existing_tables = [model.__table__ for model in existing_models]
    SQLModel.metadata.create_all(engine, tables=existing_tables)
    before = {
        model.__tablename__: [
            column["name"] for column in inspect(engine).get_columns(model.__tablename__)
        ]
        for model in existing_models
    }

    monkeypatch.setattr(db, "engine", engine)
    db.init_db()

    after_tables = set(inspect(engine).get_table_names())
    assert {
        Application.__tablename__,
        ApplicationEvent.__tablename__,
        Contact.__tablename__,
        FollowUp.__tablename__,
        OutreachDraft.__tablename__,
    }.issubset(after_tables)
    after = {
        model.__tablename__: [
            column["name"] for column in inspect(engine).get_columns(model.__tablename__)
        ]
        for model in existing_models
    }
    assert after == before
    engine.dispose()
