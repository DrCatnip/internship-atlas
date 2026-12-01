from __future__ import annotations

import httpx
from app.ingest.common import FetchResult, build_record, is_internship, plain_text


def normalize(board: str, item: dict) -> dict | None:
    title = str(item.get("title") or "").strip()
    if not is_internship(title):
        return None
    job_id = item.get("id")
    url = str(item.get("absolute_url") or "")
    if not job_id or not url.startswith("https://"):
        return None
    description = plain_text(str(item.get("content") or ""))[:30_000]
    location = item.get("location") or {}
    return build_record("Greenhouse", board, str(job_id), title, description, str(location.get("name") or "Unknown") if isinstance(location, dict) else "Unknown", url)


async def fetch_board(client: httpx.AsyncClient, board: str) -> FetchResult:
    response = await client.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Invalid Greenhouse response")
    records = []
    complete = True
    for item in payload["jobs"]:
        if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
            complete = False
            continue
        if not is_internship(item["title"]):
            continue
        record = normalize(board, item)
        if record:
            records.append(record)
        else:
            complete = False
    return FetchResult(records, complete=complete)

