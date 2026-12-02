"""Recompute stored local skill matches and scores without making network calls."""
from __future__ import annotations

import argparse
import json
from sqlmodel import Session, select

from app.db import engine
from app.models import Job, Profile
from app.resume import detect_skills
from app.scoring import score_job


def _average(scores: list[int]) -> float | None:
    return sum(scores) / len(scores) if scores else None


def _top_ids(jobs: list[Job], scores: dict[int, int]) -> list[int]:
    return [
        job.id
        for job in sorted(
            jobs,
            key=lambda job: (-(scores.get(job.id, job.local_score or 0)), job.id or 0),
        )[:20]
        if job.id is not None
    ]


def rescore_session(session: Session, dry_run: bool = False) -> dict:
    profile = session.exec(select(Profile).order_by(Profile.id.desc())).first()
    if not profile:
        raise RuntimeError("No profile found; upload a resume before rescoring.")

    jobs = session.exec(select(Job)).all()
    updates = {
        job.id: score_job(profile.resume_text, job.title, job.description)
        for job in jobs
        if job.id is not None
    }
    before_scores = [job.local_score for job in jobs if job.local_score is not None]
    after_scores = [updates[job.id][0] for job in jobs if job.id is not None]
    old_top = _top_ids(jobs, {job.id: job.local_score or 0 for job in jobs if job.id is not None})
    new_top = _top_ids(jobs, {job_id: values[0] for job_id, values in updates.items()})

    summary = {
        "jobs_rescored": len(updates),
        "average_before": _average(before_scores),
        "average_after": _average(after_scores),
        "top_20_replaced": len(set(old_top) - set(new_top)),
    }

    if not dry_run:
        profile.skills_json = json.dumps(detect_skills(profile.resume_text))
        session.add(profile)
        for job in jobs:
            if job.id is None:
                continue
            score, matched, missing = updates[job.id]
            job.local_score = score
            job.matched_skills_json = json.dumps(matched)
            job.missing_skills_json = json.dumps(missing)
            session.add(job)
        session.commit()

    return summary


def _format_average(value: float | None) -> str:
    return f"{value:.2f}" if value is not None else "n/a"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Print the summary without writing changes")
    args = parser.parse_args(argv)
    try:
        with Session(engine) as session:
            summary = rescore_session(session, dry_run=args.dry_run)
    except RuntimeError as exc:
        parser.error(str(exc))

    if args.dry_run:
        print("Dry run: no changes written.")
    print(f"Jobs rescored: {summary['jobs_rescored']}")
    print(f"Average local score before: {_format_average(summary['average_before'])}")
    print(f"Average local score after: {_format_average(summary['average_after'])}")
    print(f"Top-20 jobs replaced: {summary['top_20_replaced']}")


if __name__ == "__main__":
    main()
