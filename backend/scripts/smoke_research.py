"""Exercise real tool calling using synthetic data in an isolated in-memory DB."""
import argparse
import asyncio
import json

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.main import load_env
from app.models import Job, Profile, ResearchRun
from app.research import execute_run, research_key
from app.resume import digest


async def main() -> None:
    load_env()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    text = "Education\nBachelor of Technology, currently pursuing, expected graduation 2027\nProjects\nBuilt a Python API with FastAPI and SQL.\nExperience\nSoftware volunteer developing Python applications."
    profile = Profile(filename="synthetic.txt", resume_text=text, resume_hash=digest(text))
    jobs = [
        Job(id=1, source_key="synthetic:1", company="Example Labs", title="PhD Research Intern", description="Required: enrolled in a PhD program. Python research.", url="https://example.com/phd", content_hash="one", local_score=95, matched_skills_json='["python"]'),
        Job(id=2, source_key="synthetic:2", company="Example Software", title="Python Backend Intern", description="Required: Python, FastAPI and SQL. Must be currently enrolled in a bachelor's degree. Expected graduation 2027. Work location must be confirmed with the employer.", url="https://example.com/python", content_hash="two", local_score=80, matched_skills_json='["python", "fastapi", "sql"]'),
    ]
    with Session(engine) as session:
        session.add(profile)
        session.add_all(jobs)
        session.commit()
        run = ResearchRun(cache_key=research_key(profile, jobs), resume_hash=profile.resume_hash)
        session.add(run)
        session.commit()
        run_id = run.id
    task = asyncio.create_task(execute_run(run_id, engine))
    seen = 0
    while not task.done():
        await asyncio.sleep(2)
        with Session(engine) as session:
            run = session.get(ResearchRun, run_id)
            trace = json.loads(run.trace_json)
            for event in trace[seen:]:
                print(event["message"], flush=True)
            seen = len(trace)
    await task
    with Session(engine) as session:
        run = session.get(ResearchRun, run_id)
        result = json.loads(run.result_json)
        ids = [job["id"] for job in result["shortlist"]]
        print(json.dumps({"status": run.status, "mode": run.mode, "model_calls": run.model_calls, "tool_calls": run.tool_calls, "selected_synthetic_ids": ids}))
        if run.mode != "agent" or ids != [2]:
            raise SystemExit("Live agent smoke test did not produce the expected inspected shortlist.")
    engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True, help="Use Groq quota with synthetic input only")
    parser.parse_args()
    asyncio.run(main())
