from __future__ import annotations

import hashlib
import html
import re
from html.parser import HTMLParser

import httpx


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def plain_text(markup: str) -> str:
    parser = _Text()
    parser.feed(html.unescape(markup))
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def normalize(board: str, item: dict) -> dict | None:
    title = str(item.get("title") or "").strip()
    if not re.search(r"\b(intern|internship|trainee|co.?op)\b", title, re.I):
        return None
    job_id = item.get("id")
    url = str(item.get("absolute_url") or "")
    if not job_id or not url.startswith("https://"):
        return None
    description = plain_text(str(item.get("content") or ""))[:30_000]
    location = item.get("location") or {}
    return {
        "source_key": f"greenhouse:{board}:{job_id}",
        "company": board.replace("-", " ").title(),
        "title": title,
        "location": str(location.get("name") or "Unknown") if isinstance(location, dict) else "Unknown",
        "description": description,
        "url": url,
        "content_hash": hashlib.sha256(f"{title}\n{description}\n{url}".encode()).hexdigest(),
    }


async def fetch_board(client: httpx.AsyncClient, board: str) -> list[dict]:
    response = await client.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Invalid Greenhouse response")
    return [record for item in payload["jobs"] if (record := normalize(board, item))]

