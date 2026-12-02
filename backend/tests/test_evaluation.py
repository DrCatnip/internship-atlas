import json
from pathlib import Path

import pytest
from sqlmodel import select

from app.db import get_session
from app.ingest.common import FetchResult
from app.evaluation_metrics import compare_rankings, markdown_report, metrics_for_export
from app.main import app
from app.models import Evaluation, Job, Profile, ResearchRun
from app.research import research_key
from app.skills_vocab import SKILLS_VERSION
from scripts.evaluation_report import END, START, update_readme

RESUME = "Education\nBachelor of Technology, currently pursuing, expected graduation 2027\nProjects\nBuilt a Python API with FastAPI and SQL.\nExperience\nStudent developer building web applications."


def seed(client, monkeypatch, count: int = 40):
    async def fetch(_client, _board):
        return FetchResult([{"source_key": f"greenhouse:example:{i}", "source": "Synthetic", "company": f"Fixture {i}", "title": f"Python Internship {i}", "description": f"Frozen description {i}. Python FastAPI SQL. " + "Docker AWS Java React. " * (i % 5), "location": "Remote", "url": f"https://example.com/{i}", "content_hash": f"hash-{i}"} for i in range(1, count + 1)], complete=True)

    async def forbidden(*args, **kwargs):
        raise AssertionError("Evaluation must not call a model")

    monkeypatch.setattr("app.main.fetch_board", fetch)
    monkeypatch.setattr("app.llm.agent_completion", forbidden)
    monkeypatch.setattr("app.main.analyze_match", forbidden)
    client.post("/resume", files={"file": ("fixture.txt", RESUME.encode(), "text/plain")})
    client.post("/jobs/refresh")


def complete(client, evaluation):
    labels = [{"job_id": role["id"], "rank": i + 1, "relevance": "suitable" if i < 5 else "uncertain"} for i, role in enumerate(evaluation["roles"])]
    assert client.put(f"/evaluations/{evaluation['id']}/labels", json={"labels": labels}).status_code == 200
    result = client.post(f"/evaluations/{evaluation['id']}/complete")
    assert result.status_code == 200
    return result.json()


def test_known_rankings_and_invalid_inputs():
    ids = list(range(20))
    identity = compare_rankings(ids, ids)
    assert identity["pairwise_agreement"] == identity["spearman_rho"] == 1
    assert identity["comparable_pairs"] == identity["agreeing_pairs"] == 190
    assert identity["top_five_overlap"] == {"shared": 5, "denominator": 5}
    inverse = compare_rankings(ids, ids[::-1])
    assert inverse["pairwise_agreement"] == 0
    assert inverse["spearman_rho"] == -1
    swapped = compare_rankings(ids, [1, 0] + ids[2:])
    assert swapped["agreeing_pairs"] == 189
    assert swapped["spearman_rho"] == pytest.approx(1 - 12 / (20 * 399), abs=1e-6)
    with pytest.raises(ValueError):
        compare_rankings(ids, [0] * 20)


def test_evaluation_is_blind_and_snapshot_is_immutable(client, monkeypatch):
    seed(client, monkeypatch)
    order = [job["id"] for job in client.get("/jobs").json()["jobs"]]
    created = client.post("/evaluations")
    assert created.status_code == 201
    evaluation = created.json()
    assert evaluation["sample_size"] == 20
    assert evaluation["labeled"] == 0
    assert evaluation["metrics"] is None
    assert set(order[:5]).issubset({role["id"] for role in evaluation["roles"]})
    assert order[-1] in {role["id"] for role in evaluation["roles"]}
    assert all("app_score" not in role and "app_rank" not in role and "local_rank" not in role and "eligibility" not in role for role in evaluation["roles"])
    generator = app.dependency_overrides[get_session]()
    session = next(generator)
    try:
        snapshot = json.loads(session.get(Evaluation, evaluation["id"]).snapshot_json)
        assert snapshot["skills_version"] == SKILLS_VERSION
        assert snapshot["ranking_version"] == "app-order-2/local-2"
    finally:
        generator.close()
    first = evaluation["roles"][0]
    generator = app.dependency_overrides[get_session]()
    session = next(generator)
    try:
        job = session.get(Job, first["id"])
        job.description = "Changed after freezing"
        job.title = "Changed title"
        job.archived = True
        session.add(job)
        session.commit()
    finally:
        generator.close()
    saved = client.get(f"/evaluations/{evaluation['id']}").json()
    assert saved["roles"][0] == first
    assert client.get(f"/evaluations/{evaluation['id']}/export").status_code == 409
    assert client.get(f"/evaluations/{evaluation['id']}/report").status_code == 409


def test_partial_labels_validate_and_survive_reload(client, monkeypatch):
    seed(client, monkeypatch)
    evaluation = client.post("/evaluations").json()
    endpoint = f"/evaluations/{evaluation['id']}/labels"
    a, b = [role["id"] for role in evaluation["roles"][:2]]
    response = client.put(endpoint, json={"labels": [{"job_id": a, "rank": 1, "notes": "My own preference"}]})
    assert response.json()["labeled"] == 1
    for labels in [
        [{"job_id": b, "rank": 1}],
        [{"job_id": b, "rank": 21}],
        [{"job_id": b, "rank": True}],
        [{"job_id": b, "rank": "2"}],
        [{"job_id": 99999, "rank": 2}],
        [{"job_id": b, "rank": 2}, {"job_id": b, "rank": 3}],
        [{"job_id": b, "rank": 2, "relevance": "invented"}],
    ]:
        assert client.put(endpoint, json={"labels": labels}).status_code == 422
    latest = client.get("/evaluations/latest").json()
    assert latest["labels"][str(a)]["notes"] == "My own preference"
    assert latest["labeled"] == 1
    assert client.post(f"/evaluations/{evaluation['id']}/complete").status_code == 422
    assert client.get("/evaluations/latest").json()["status"] == "draft"


def test_completion_reveals_metrics_locks_labels_and_exports(client, monkeypatch):
    seed(client, monkeypatch)
    evaluation = client.post("/evaluations").json()
    result = complete(client, evaluation)
    assert result["status"] == "completed"
    assert result["metrics"]["app"]["comparable_pairs"] == 190
    assert "app_rank" in result["roles"][0]
    assert client.put(f"/evaluations/{evaluation['id']}/labels", json={"labels": []}).status_code == 409
    assert client.post(f"/evaluations/{evaluation['id']}/complete").json()["metrics"] == result["metrics"]
    exported = client.get(f"/evaluations/{evaluation['id']}/export")
    assert "attachment" in exported.headers["content-disposition"]
    data = exported.json()
    assert metrics_for_export(data) == result["metrics"]
    assert RESUME not in exported.text
    assert "GROQ_API_KEY" not in exported.text
    assert "Synthetic/demo evaluation only" in client.get(f"/evaluations/{evaluation['id']}/report").text


def test_existing_agent_shortlist_is_pooled_without_new_calls(client, monkeypatch):
    seed(client, monkeypatch)
    generator = app.dependency_overrides[get_session]()
    session = next(generator)
    try:
        profile = session.exec(select(Profile)).first()
        jobs = session.exec(select(Job)).all()
        agent_ids = [job.id for job in jobs[-5:]]
        session.add(ResearchRun(resume_hash=profile.resume_hash, cache_key=research_key(profile, jobs), status="completed", mode="agent", result_json=json.dumps({"shortlist": [{"id": job_id} for job_id in agent_ids]})))
        session.commit()
    finally:
        generator.close()
    evaluation = client.post("/evaluations").json()
    assert set(agent_ids).issubset({role["id"] for role in evaluation["roles"]})
    result = complete(client, evaluation)
    assert result["metrics"]["agent"]["returned"] == 5
    assert "wider inventory" in result["metrics"]["agent"]["note"]


def test_resume_change_preserves_snapshot_and_starts_new_version(client, monkeypatch):
    seed(client, monkeypatch)
    evaluation = client.post("/evaluations").json()
    client.post("/resume", files={"file": ("new.txt", (RESUME + "Additional project.").encode(), "text/plain")})
    assert client.get("/evaluations/latest").json()["status"] == "not_started"
    old = client.get(f"/evaluations/{evaluation['id']}").json()
    assert old["resume_changed"] is True
    assert old["roles"] == evaluation["roles"]


def test_insufficient_jobs_and_put_preflight(client, monkeypatch):
    assert client.post("/evaluations").status_code == 400
    seed(client, monkeypatch, count=19)
    assert client.post("/evaluations").status_code == 400
    response = client.options("/evaluations/1/labels", headers={"Origin": "http://127.0.0.1:5173", "Access-Control-Request-Method": "PUT"})
    assert response.status_code == 200
    assert "PUT" in response.headers["access-control-allow-methods"]


def test_readme_report_is_reproducible_and_rejects_demo(client, monkeypatch, tmp_path: Path):
    seed(client, monkeypatch)
    evaluation = client.post("/evaluations").json()
    complete(client, evaluation)
    data = client.get(f"/evaluations/{evaluation['id']}/export").json()
    target = tmp_path / "README.md"
    target.write_text(f"Before\n{START}\nPending\n{END}\nAfter", encoding="utf-8")
    with pytest.raises(ValueError):
        update_readme(data, target)
    assert "Pending" in target.read_text()
    data["snapshot"]["dataset_kind"] = "personal"  # Only an isolated test file is updated.
    update_readme(data, target)
    text = target.read_text()
    assert "Before" in text and "After" in text and "190 comparisons" in text
    assert markdown_report(data) in text
    data["labels"][str(evaluation["roles"][0]["id"])]["rank"] = None
    with pytest.raises(ValueError):
        metrics_for_export(data)


def test_legacy_evaluation_without_skills_version_still_loads_and_reports(client, monkeypatch):
    seed(client, monkeypatch)
    evaluation = client.post("/evaluations").json()
    complete(client, evaluation)

    generator = app.dependency_overrides[get_session]()
    session = next(generator)
    try:
        saved = session.get(Evaluation, evaluation["id"])
        snapshot = json.loads(saved.snapshot_json)
        snapshot["ranking_version"] = "app-order-1/local-1"
        snapshot.pop("skills_version")
        saved.snapshot_json = json.dumps(snapshot)
        session.add(saved)
        session.commit()
    finally:
        generator.close()

    loaded = client.get(f"/evaluations/{evaluation['id']}")
    assert loaded.status_code == 200
    report = client.get(f"/evaluations/{evaluation['id']}/report")
    assert report.status_code == 200
    assert "Ranking version: `app-order-1/local-1`" in report.text
    assert "skill vocabulary: `not recorded (legacy)`" in report.text


def test_ai_reference_origin_survives_completion_and_cannot_be_claimed_as_human(client, monkeypatch, tmp_path: Path):
    seed(client, monkeypatch)
    original = client.post("/evaluations").json()
    assert original["label_origin"] == "human"
    assert client.post("/evaluations", json={"label_origin": "invented"}).status_code == 422
    evaluation = client.post("/evaluations", json={"label_origin": "ai"}).json()
    assert evaluation["label_origin"] == "ai"
    assert client.put(f"/evaluations/{evaluation['id']}/labels", json={"labels": [], "label_origin": "human"}).status_code == 422
    result = complete(client, evaluation)
    assert result["label_origin"] == "ai"
    data = client.get(f"/evaluations/{evaluation['id']}/export").json()
    data["snapshot"]["dataset_kind"] = "personal"
    report = markdown_report(data)
    assert "AI-generated reference ranking" in report and "not human validation" in report
    assert "manually ranked" not in report
    target = tmp_path / "README.md"
    target.write_text(f"{START}\nPending\n{END}", encoding="utf-8")
    with pytest.raises(ValueError):
        update_readme(data, target)
    assert "Pending" in target.read_text()
    preserved = client.get(f"/evaluations/{original['id']}").json()
    assert preserved["label_origin"] == "human" and preserved["labeled"] == 0
