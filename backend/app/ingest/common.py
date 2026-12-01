from __future__ import annotations

import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlsplit

from app.resume import digest


@dataclass(frozen=True)
class FetchResult:
    records: list[dict]
    complete: bool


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


def is_internship(title: str, employment_type: str = "") -> bool:
    return bool(re.search(r"\b(intern|internship|trainee|co[ -]?op)\b", title, re.I)) or employment_type.casefold() in {"intern", "internship", "trainee", "co-op"}


def build_record(provider: str, board: str, job_id: str, title: str, description: str, location: str, url: str) -> dict | None:
    parsed = urlsplit(url)
    if not job_id or parsed.scheme != "https" or not parsed.hostname:
        return None
    from app.sources import company_name

    description = description.strip()[:30_000]
    return {
        "source_key": f"{provider.lower()}:{board}:{job_id}",
        "company": company_name(board),
        "title": title.strip(),
        "description": description,
        "location": location or "Unknown",
        "url": url,
        "source": provider,
        "content_hash": digest(f"{title}\n{description}\n{location}\n{url}"),
    }
