from __future__ import annotations

import httpx
from app.ingest.common import build_record, is_internship, plain_text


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


async def fetch_board(client: httpx.AsyncClient, board: str) -> list[dict]:
    response = await client.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Invalid Greenhouse response")
    return [record for item in payload["jobs"] if isinstance(item, dict) and (record := normalize(board, item))]

