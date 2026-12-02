from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app import clock
from app.models import (
    Application,
    ApplicationEvent,
    Contact,
    FollowUp,
    Job,
    OutreachDraft,
    Profile,
    utc_now,
)
from app.resume import detect_skills, digest, extract_text
from app.scoring import score_job


DEMO_RESUME_FILENAME = "fictional-demo-resume.txt"
DEMO_RESUME_TEXT = """Education
Bachelor of Science in Software Engineering, currently pursuing, expected graduation 2027.

Projects
Built a Python and FastAPI service with PostgreSQL, wrote React and TypeScript interfaces,
and used Docker for repeatable development. Analyzed sample datasets with pandas and SQL.

Experience
Contributed to a student software club, reviewed Git changes, documented APIs, and helped
teammates test accessible web applications. Interested in cloud platforms and machine learning.
"""

COMPANIES = (
    ("Example Labs", "a sample analytics workspace"),
    ("Northwind Demo", "a fictional inventory planning platform"),
    ("Contoso Demo Works", "a practice collaboration suite"),
    ("Fabrikam Sandbox", "a simulated logistics product"),
)

ROLE_PROFILES = (
    ("Backend API Engineering Intern", "Seattle, WA", "Python, FastAPI, PostgreSQL", "design versioned APIs for a small reporting service", "add request validation, write integration tests, and document endpoints"),
    ("Data Insights Intern", "Remote (US)", "Python, pandas, SQL", "turn sample product events into clear operational metrics", "build repeatable analysis notebooks and verify query results"),
    ("Frontend Product Intern", "Portland, OR", "React, TypeScript, CSS", "improve a dashboard used to explore fictional customer workflows", "implement accessible components and test common interaction states"),
    ("Cloud Platform Intern", "Denver, CO", "Docker, AWS, Kubernetes", "make a non-production service easier to deploy and observe", "update container configuration and document a safe rollout"),
    ("Machine Learning Evaluation Intern", "Boston, MA", "Python, PyTorch, NumPy", "evaluate a toy recommendation model using synthetic examples", "prepare reproducible metrics and describe model limitations"),
    ("Security Automation Intern", "Austin, TX", "Python, Linux, Git", "prototype checks that catch common configuration mistakes", "write small automation scripts and explain findings to engineers"),
    ("Web Experience Intern", "Remote (US)", "JavaScript, React, HTML, CSS", "polish a responsive interface for an internal demo tool", "ship tested UI improvements with keyboard and screen-reader support"),
    ("Developer Tools Intern", "Chicago, IL", "Go, Docker, Git", "simplify local development for a fictional services team", "improve a command-line utility and add clear setup guidance"),
    ("Database Reliability Intern", "Minneapolis, MN", "PostgreSQL, SQL, Python", "study query behavior in a generated sample workload", "compare indexes, record trade-offs, and share a concise test report"),
    ("Language Technology Intern", "New York, NY", "Python, NLP, pandas", "organize synthetic text examples for a language-search prototype", "build data-quality checks and summarize evaluation results"),
)

ARCHIVED_ROLE_KEYS = {
    "example-labs:frontend-product-intern",
    "northwind-demo:cloud-platform-intern",
    "contoso-demo-works:security-automation-intern",
    "fabrikam-sandbox:database-reliability-intern",
}

SAMPLE_APPLICATIONS = (
    ("Example Labs", "Backend API Engineering Intern", "applied", 7),
    ("Northwind Demo", "Data Insights Intern", "applied", 10),
    ("Contoso Demo Works", "Frontend Product Intern", "followed_up", 2),
    ("Fabrikam Sandbox", "Machine Learning Evaluation Intern", "interview", 20),
    ("Example Labs", "Cloud Platform Intern", "shortlisted", None),
    ("Northwind Demo", "Developer Tools Intern", "saved", None),
)

SAMPLE_CONTACTS = (
    (
        "Example Labs",
        "Backend API Engineering Intern",
        "Demo Recruiter",
        "Fictional recruiting contact",
        "demo.recruiter@example.com",
    ),
    (
        "Northwind Demo",
        "Data Insights Intern",
        "Sample Coordinator",
        "Fictional program coordinator",
        "sample.coordinator@example.com",
    ),
)


def _slug(value: str) -> str:
    return "-".join(value.lower().replace("&", "and").split())


def _description(company: str, product: str, team: str, task: str, skills: str, hint: str = "") -> str:
    description = (
        f"This fictional internship is with {company}, a demo-only team building {product}. "
        f"The {team} group is looking for a student to {task}. "
        f"You will make a small, reviewable contribution, add tests or data checks, and present "
        f"what you learned to a mentor. The sample stack includes {skills}. "
        "No production customer data or real hiring process is involved."
    )
    return f"{description} {hint}".strip()


def _seed_tracker_data(session: Session) -> None:
    current_day = clock.today()
    applications: dict[tuple[str, str], Application] = {}
    jobs_by_key = {
        job.source_key: job
        for job in session.exec(select(Job)).all()
    }

    for company, title, status, days_since_applied in SAMPLE_APPLICATIONS:
        job_key = f"demo:sample:{_slug(company)}:{_slug(title)}"
        job = jobs_by_key.get(job_key)
        if not job:
            raise RuntimeError(f"Demo application seed job is missing: {job_key}")
        application_key = (company, title)
        application = session.exec(
            select(Application).where(Application.job_id == job.id)
        ).first()
        if application is None:
            applied_on = (
                current_day - timedelta(days=days_since_applied)
                if days_since_applied is not None
                else None
            )
            application = Application(
                job_id=job.id,
                company=job.company,
                title=job.title,
                location=job.location,
                url=job.url,
                status=status,
                applied_on=applied_on,
            )
            session.add(application)
            session.flush()

            session.add(
                ApplicationEvent(
                    application_id=application.id,
                    from_status=None,
                    to_status="saved",
                )
            )
            if status != "saved":
                session.add(
                    ApplicationEvent(
                        application_id=application.id,
                        from_status="saved",
                        to_status="shortlisted" if status == "shortlisted" else (
                            "drafted" if status == "drafted" else "applied"
                        ),
                    )
                )
                previous_status = (
                    "applied"
                    if status in {"followed_up", "interview", "offer", "rejected", "withdrawn"}
                    else None
                )
                if previous_status:
                    session.add(
                        ApplicationEvent(
                            application_id=application.id,
                            from_status=previous_status,
                            to_status=status,
                        )
                    )

            if applied_on is not None:
                cancelled = status in {"interview", "offer", "rejected", "withdrawn"}
                for kind, offset in (("first", 7), ("second", 14)):
                    session.add(
                        FollowUp(
                            application_id=application.id,
                            due_on=applied_on + timedelta(days=offset),
                            kind=kind,
                            status="cancelled" if cancelled else "pending",
                            auto_generated=True,
                            rule_offset_days=offset,
                        )
                    )
        applications[application_key] = application

    for company, title, name, role, email in SAMPLE_CONTACTS:
        application = applications[(company, title)]
        if not session.exec(
            select(Contact).where(
                Contact.application_id == application.id,
                Contact.email == email,
            )
        ).first():
            session.add(
                Contact(
                    application_id=application.id,
                    name=name,
                    role=role,
                    email=email,
                )
            )

    draft_application = applications[("Example Labs", "Backend API Engineering Intern")]
    if not session.exec(
        select(OutreachDraft).where(
            OutreachDraft.application_id == draft_application.id
        )
    ).first():
        quote = "Built a Python and FastAPI service"
        payload = {
            "email_subject": "A note about the sample backend internship",
            "email_body": (
                "Hello Demo Recruiter, I am interested in the fictional backend "
                "internship. My resume describes building a Python and FastAPI service."
            ),
            "linkedin_note": "Hello, I am interested in the fictional backend internship.",
            "cover_paragraph": (
                "I have experience building a Python and FastAPI service and would "
                "welcome the chance to discuss the sample role."
            ),
            "evidence": [
                {
                    "claim": "Built a Python and FastAPI service",
                    "resume_quote": quote,
                }
            ],
            "failing_claims": [],
        }
        session.add(
            OutreachDraft(
                application_id=draft_application.id,
                tone="friendly",
                payload_json=json.dumps(payload),
                grounded=True,
            )
        )


def seed_demo_data(engine: Engine) -> None:
    with Session(engine) as session:
        profile = session.exec(
            select(Profile).where(Profile.filename == DEMO_RESUME_FILENAME)
        ).first()
        if not profile:
            text = extract_text(DEMO_RESUME_FILENAME, DEMO_RESUME_TEXT.encode("utf-8"))
            profile = Profile(
                filename=DEMO_RESUME_FILENAME,
                resume_text=text,
                resume_hash=digest(text),
                skills_json=json.dumps(detect_skills(text)),
            )
            session.add(profile)
            session.flush()

        for company, product in COMPANIES:
            company_slug = _slug(company)
            for index, (title, location, skills, team, task) in enumerate(ROLE_PROFILES):
                role_slug = _slug(title)
                source_key = f"demo:sample:{company_slug}:{role_slug}"
                if session.exec(select(Job).where(Job.source_key == source_key)).first():
                    continue
                hint = ""
                if company == "Example Labs" and index == 0:
                    hint = "Applicants must be final-year students, with expected graduation in 2027."
                elif company == "Northwind Demo" and index == 4:
                    hint = "Candidates must be currently enrolled in a bachelor's program."
                elif company == "Fabrikam Sandbox" and index == 9:
                    hint = "Applicants must be graduating between 2026 and 2028."
                description = _description(company, product, team, task, skills, hint)
                score, matched, missing = score_job(profile.resume_text, title, description)
                archived_key = f"{company_slug}:{role_slug}"
                is_archived = archived_key in ARCHIVED_ROLE_KEYS
                session.add(Job(
                    source_key=source_key,
                    company=company,
                    title=title,
                    location=location,
                    description=description,
                    url="#",
                    source="Demo",
                    content_hash=digest(f"{title}\n{description}"),
                    last_seen=utc_now() - timedelta(days=35) if is_archived else utc_now(),
                    archived=is_archived,
                    local_score=score,
                    matched_skills_json=json.dumps(matched),
                    missing_skills_json=json.dumps(missing),
                ))
        session.commit()
        _seed_tracker_data(session)
        session.commit()
