from __future__ import annotations

import httpx

from app.ingest.common import FetchResult, build_record, is_internship, plain_text
from app.resume import digest


def normalize(board: str, item: dict) -> dict | None:
    title = str(item.get("title") or "").strip()
    if item.get("isListed") is False or not is_internship(title, str(item.get("employmentType") or "")):
        return None
    url = str(item.get("jobUrl") or "")
    description = str(item.get("descriptionPlain") or plain_text(str(item.get("descriptionHtml") or "")))
    locations = [str(item.get("location") or "Unknown")]
    for location in item.get("secondaryLocations") or []:
        if isinstance(location, dict) and location.get("location"):
            locations.append(str(location["location"]))
    location = " / ".join(dict.fromkeys(locations))
    if item.get("isRemote") and "remote" not in location.lower():
        location += " (Remote)"
    return build_record("Ashby", board, str(item.get("id") or digest(url)), title, description, location, url)


async def fetch_board(client: httpx.AsyncClient, board: str) -> FetchResult:
    response = await client.get(f"https://api.ashbyhq.com/posting-api/job-board/{board}")
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Invalid Ashby response")
    records = []
    complete = True
    for item in payload["jobs"]:
        if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
            complete = False
            continue
        if item.get("isListed") is False or not is_internship(item["title"], str(item.get("employmentType") or "")):
            continue
        record = normalize(board, item)
        if record:
            records.append(record)
        else:
            complete = False
    return FetchResult(records, complete=complete)
