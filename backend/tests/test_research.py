import json

import httpx
import pytest
from pydantic import ValidationError

from app.eligibility import check_eligibility
from app.ingest.common import FetchResult
from app.models import Job, Profile
from app.profile_analysis import local_profile, validate_excerpts
from app.research import MAX_MODEL_CALLS, ResearchAgent, research_key

RESUME = "Education\nBachelor of Technology, expected graduation 2027\nProjects\nBuilt a Python API with FastAPI and SQL.\nExperience\nSoftware volunteer building Python applications.\n"


def make_job(job_id: int, title: str, description: str = "Python FastAPI SQL") -> Job:
    return Job(id=job_id, source_key=f"example:{job_id}", company="Example", title=title, description=description, url=f"https://example.com/jobs/{job_id}", content_hash=str(job_id), local_score=80, matched_skills_json='["python"]')


def tool(name: str, arguments: dict) -> dict:
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"call_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]}


def populate(client, monkeypatch):
    async def fetch(_client, _board):
        return FetchResult([make_job(1, "PhD Python Intern").model_dump(exclude={"id"}), make_job(2, "Python Intern").model_dump(exclude={"id"})], complete=True)

    monkeypatch.setattr("app.main.fetch_board", fetch)
    assert client.post("/resume", files={"file": ("resume.txt", RESUME.encode(), "text/plain")}).status_code == 200
    assert client.post("/jobs/refresh").status_code == 200


def test_grounded_profile_rejects_invented_facts():
    result = validate_excerpts({"education": ["Bachelor of Technology, expected graduation 2027", "PhD at MIT"], "projects": ["Built a Python API with FastAPI and SQL.", "Saved a company a million dollars"]}, RESUME)
    assert result["degrees"] == ["bachelors"]
    assert result["graduation_year"] == 2027
    assert len(result["education"]) == len(result["projects"]) == 1
    assert "Work authorization" in result["unknowns"]


@pytest.mark.parametrize("title,description,expected", [
    ("PhD Research Intern", "Python", "potential_mismatch"),
    ("Research Intern", "PhD preferred, not required.", "needs_confirmation"),
    ("Research Intern", "A PhD is not required.", "needs_confirmation"),
    ("PhD or MS Research Intern", "Python", "needs_confirmation"),
    ("Software Intern", "Required graduation date between 2025 and 2026.", "potential_mismatch"),
    ("Software Intern", "Must be authorized to work in the US.", "needs_confirmation"),
])
def test_eligibility_is_conservative(title, description, expected):
    result = check_eligibility(local_profile(RESUME), title, description)
    assert result["status"] == expected
    assert any(issue["kind"] == "location" and issue["status"] == "unknown" for issue in result["issues"])


def test_unknown_degree_is_not_rejected():
    assert check_eligibility(local_profile("Python developer"), "PhD Intern", "Python")["status"] == "needs_confirmation"


def test_tool_permissions_and_inspection_are_enforced():
    agent = ResearchAgent([make_job(1, "Python Intern"), make_job(2, "PhD Intern")], local_profile(RESUME))
    assert "error" in agent.execute("fetch_url", {"url": "https://example.com"})
    assert "error" in agent.execute("finish_shortlist", {"job_ids": [1]})
    assert "error" in agent.execute("inspect_jobs", {"job_ids": [999]})
    with pytest.raises(ValidationError):
        agent.execute("inspect_jobs", {"job_ids": [True]})
    agent.execute("inspect_jobs", {"job_ids": [1, 2]})
    assert "error" in agent.execute("finish_shortlist", {"job_ids": [2]})
    assert agent.execute("finish_shortlist", {"job_ids": [1, 1]})["job_ids"] == [1]


def test_agent_refines_search_and_reuses_cache(client, monkeypatch):
    populate(client, monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "test-only")
    requests = []

    async def completion(messages, tools=None, progress=None):
        requests.append(messages.copy())
        if tools is None:
            return {"role": "assistant", "content": json.dumps({"education": ["Bachelor of Technology, expected graduation 2027"]})}
        history = [message for message in messages if message["role"] == "tool"]
        if not history:
            return tool("search_jobs", {"query": "robotics"})
        if len(history) == 1:
            return tool("search_jobs", {"query": ""})
        if len(history) == 2:
            return tool("inspect_jobs", {"job_ids": [2]})
        return tool("finish_shortlist", {"job_ids": [2]})

    monkeypatch.setattr("app.llm.agent_completion", completion)
    assert client.post("/research").status_code == 202
    run = client.get("/research/latest").json()
    assert run["mode"] == "agent"
    assert run["result"]["shortlist"][0]["id"] == 2
    assert run["result"]["reviewed"] == 1
    assert run["model_calls"] == 5
    assert len([event for event in run["trace"] if event["action"] == "search_jobs"]) == 2
    count = len(requests)
    assert client.post("/research").json()["cached"] is True
    assert len(requests) == count
    # Replacing the resume hides the old run and invalidates its cached result.
    client.post("/resume", files={"file": ("new.txt", (RESUME + "Extra Python project.").encode(), "text/plain")})
    assert client.get(f"/research/{run['id']}").status_code == 404
    assert client.get("/research/latest").json()["status"] == "not_started"


def test_no_key_uses_honest_local_fallback(client, monkeypatch):
    populate(client, monkeypatch)
    client.post("/research")
    run = client.get("/research/latest").json()
    assert run["mode"] == "local_fallback"
    assert run["model_calls"] == 0
    assert [job["id"] for job in run["result"]["shortlist"]] == [2]


def test_quota_failure_keeps_usable_local_results(client, monkeypatch):
    populate(client, monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "test-only")

    async def limited(*args, **kwargs):
        response = httpx.Response(429, request=httpx.Request("POST", "https://api.groq.com/test"))
        raise httpx.HTTPStatusError("quota", request=response.request, response=response)

    monkeypatch.setattr("app.llm.agent_completion", limited)
    client.post("/research")
    run = client.get("/research/latest").json()
    assert run["status"] == "completed"
    assert run["mode"] == "local_fallback"
    assert any("quota" in event["message"] for event in run["trace"])


def test_agent_request_limit_stops_loops(client, monkeypatch):
    populate(client, monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "test-only")

    async def looping(messages, tools=None, progress=None):
        if tools is None:
            return {"role": "assistant", "content": "{}"}
        return tool("search_jobs", {"query": ""})

    monkeypatch.setattr("app.llm.agent_completion", looping)
    client.post("/research")
    run = client.get("/research/latest").json()
    assert run["model_calls"] == MAX_MODEL_CALLS
    assert run["mode"] == "local_fallback"


def test_late_failure_preserves_inspection_count(client, monkeypatch):
    populate(client, monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "test-only")

    async def interrupted(messages, tools=None, progress=None):
        if tools is None:
            return {"role": "assistant", "content": "{}"}
        if any(message["role"] == "tool" for message in messages):
            raise httpx.ConnectError("unavailable")
        return tool("inspect_jobs", {"job_ids": [2]})

    monkeypatch.setattr("app.llm.agent_completion", interrupted)
    client.post("/research")
    run = client.get("/research/latest").json()
    assert run["mode"] == "local_fallback"
    assert run["result"]["reviewed"] == 1


def test_research_cache_includes_job_content(monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", "example")
    profile = Profile(filename="test.txt", resume_text=RESUME, resume_hash="resume")
    job = make_job(1, "Intern")
    before = research_key(profile, [job])
    job.content_hash = "updated requirements"
    assert before != research_key(profile, [job])
