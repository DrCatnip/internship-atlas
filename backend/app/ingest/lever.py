from __future__ import annotations

import httpx

from app.ingest.common import FetchResult, build_record, is_internship, plain_text


def normalize(board: str, item: dict) -> dict | None:
    title = str(item.get("text") or "").strip()
    categories = item.get("categories") or {}
    if not isinstance(categories, dict):
        return None
    if not is_internship(title, str(categories.get("commitment") or "")):
        return None
    description = item.get("descriptionPlain") or plain_text(str(item.get("description") or ""))
    parts = [str(description)]
    for section in item.get("lists") or []:
        if isinstance(section, dict):
            parts.extend([str(section.get("text") or ""), plain_text(str(section.get("content") or ""))])
    parts.append(str(item.get("additionalPlain") or plain_text(str(item.get("additional") or ""))))
    location = str(categories.get("location") or "Unknown")
    if item.get("workplaceType") == "remote" and "remote" not in location.lower():
        location += " (Remote)"
    return build_record("Lever", board, str(item.get("id") or ""), title, "\n".join(parts), location, str(item.get("hostedUrl") or ""))


async def fetch_board(client: httpx.AsyncClient, board: str) -> FetchResult:
    records: dict[str, dict] = {}
    seen_ids: set[str] = set()
    page_size = 100
    complete = True
    for offset in range(0, 10_000, page_size):
        response = await client.get(f"https://api.lever.co/v0/postings/{board}", params={"mode": "json", "skip": offset, "limit": page_size})
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("Invalid Lever response")
        page_ids = {str(item.get("id")) for item in payload if isinstance(item, dict) and item.get("id")}
        if payload and page_ids and page_ids.issubset(seen_ids):
            raise ValueError("Lever pagination repeated a page")
        seen_ids.update(page_ids)
        for item in payload:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
                complete = False
                continue
            categories = item.get("categories") or {}
            if not isinstance(categories, dict):
                complete = False
                continue
            if not is_internship(item["text"], str(categories.get("commitment") or "")):
                continue
            record = normalize(board, item)
            if record:
                records[record["source_key"]] = record
            else:
                complete = False
        if len(payload) < page_size:
            return FetchResult(list(records.values()), complete=complete)
    raise ValueError("Lever board exceeded pagination limit")
