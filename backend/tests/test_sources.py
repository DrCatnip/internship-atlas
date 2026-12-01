import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.ingest import ashby, greenhouse, lever
from app.search_links import external_searches

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("module,filename,expected", [(lever, "lever.json", 2), (ashby, "ashby.json", 1)])
def test_public_feed_normalization(module, filename: str, expected: int):
    payload = json.loads((FIXTURES / filename).read_text())

    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload))) as client:
            return await module.fetch_board(client, "example")

    records = asyncio.run(fetch()).records
    assert len(records) == expected
    assert records[0]["source"] in {"Lever", "Ashby"}
    assert "Python" in records[0]["description"]
    assert records[0]["source_key"] == asyncio.run(fetch()).records[0]["source_key"]
    if module is lever:
        assert "SQL" in records[0]["description"]
    else:
        assert "New York" in records[0]["location"]
        assert "Remote" in records[0]["location"]


def test_lever_reads_later_pages():
    offsets = []

    def handler(request):
        offset = int(request.url.params["skip"])
        offsets.append(offset)
        payload = [{"id": str(i), "text": "Senior Engineer"} for i in range(100)] if offset == 0 else [{"id": "last", "text": "Python Intern", "descriptionPlain": "Python", "hostedUrl": "https://jobs.lever.co/example/last"}]
        return httpx.Response(200, json=payload)

    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await lever.fetch_board(client, "example")

    records = asyncio.run(fetch()).records
    assert offsets == [0, 100]
    assert len(records) == 1
    assert records[0]["title"] == "Python Intern"


@pytest.mark.parametrize(("module", "payload"), [
    (greenhouse, {"jobs": [
        {"id": "valid", "title": "Python Intern", "absolute_url": "https://example.com/valid"},
        {"id": "invalid", "title": "Data Intern", "absolute_url": "not-a-url"},
    ]}),
    (lever, [
        {"id": "valid", "text": "Python Intern", "categories": {"commitment": "Internship"}, "hostedUrl": "https://example.com/valid"},
        {"id": "invalid", "text": "Data Intern", "categories": {"commitment": "Internship"}, "hostedUrl": "not-a-url"},
    ]),
    (ashby, {"jobs": [
        {"id": "valid", "title": "Python Intern", "employmentType": "Internship", "jobUrl": "https://example.com/valid"},
        {"id": "invalid", "title": "Data Intern", "employmentType": "Internship", "jobUrl": "not-a-url"},
    ]}),
])
def test_malformed_internship_makes_source_result_incomplete(module, payload):
    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload))) as client:
            return await module.fetch_board(client, "example")

    result = asyncio.run(fetch())
    assert len(result.records) == 1
    assert result.complete is False


@pytest.mark.parametrize("module", [lever, ashby, greenhouse])
def test_invalid_source_payload_fails_visibly(module):
    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"error": "bad response"}))) as client:
            return await module.fetch_board(client, "example")

    with pytest.raises(ValueError):
        asyncio.run(fetch())


def test_location_change_invalidates_cached_job_hash():
    item = {"id": "1", "title": "Python Intern", "location": {"name": "London"}, "content": "Python", "absolute_url": "https://example.com/job/1"}
    before = greenhouse.normalize("example", item)
    item["location"] = {"name": "Bengaluru"}
    after = greenhouse.normalize("example", item)
    assert before["source_key"] == after["source_key"]
    assert before["content_hash"] != after["content_hash"]


def test_search_links_only_include_skill_query():
    links = external_searches(["c++"])
    assert "c%2B%2B" in links[0]["url"]
    assert len(links) == 6
    assert all(link["url"].startswith("https://") for link in links)
