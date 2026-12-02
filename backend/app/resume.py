from __future__ import annotations

import hashlib
import io
import re

from fastapi import HTTPException
from pypdf import PdfReader

from app.skills_vocab import SKILLS, SKILLS_VERSION, detect_skills


def extract_text(filename: str, content: bytes) -> str:
    if len(content) > 5_000_000:
        raise HTTPException(413, "Resume must be under 5 MB")
    suffix = filename.lower().rsplit(".", 1)[-1]
    try:
        if suffix == "pdf":
            text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(content)).pages)
        elif suffix == "txt":
            text = content.decode("utf-8")
        else:
            raise HTTPException(400, "Upload a PDF or UTF-8 text resume")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, "Could not read this resume") from exc
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) < 80:
        raise HTTPException(400, "Resume has too little extractable text; scanned PDFs need OCR")
    return text[:40_000]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

