from __future__ import annotations

import re

from app.resume import detect_skills

PROFILE_VERSION = "profile-1"
SECTIONS = {"education", "projects", "experience"}


def _normalized(text: str) -> str:
    return " ".join(text.casefold().split())


def validate_excerpts(raw: dict, resume_text: str) -> dict:
    """Keep only contiguous quotes from the supplied resume, never model claims."""
    source = _normalized(resume_text)
    result = {"skills": detect_skills(resume_text)}
    for section in SECTIONS:
        values = raw.get(section, [])
        result[section] = list(dict.fromkeys(value.strip() for value in values if isinstance(value, str) and 8 <= len(value.strip()) <= 350 and _normalized(value) in source))[:5] if isinstance(values, list) else []
    education = "\n".join(result["education"])
    degrees = []
    for name, pattern in [("bachelors", r"\bbachelor|\bb\.?\s?(?:tech|sc|eng)\b"), ("masters", r"\bmaster|\bm\.?\s?(?:tech|sc|eng)\b"), ("phd", r"\bph\.?d\b|\bdoctoral\b|\bdoctorate\b")]:
        if re.search(pattern, education, re.I):
            degrees.append(name)
    result["degrees"] = degrees
    match = re.search(r"(?:expected\s+(?:graduation|completion)|graduat(?:ion|ing|e)(?:\s+(?:date|in))?)\s*[:\-]?\s*(?:(?:[a-z]+)\s+)?(20\d{2})", education, re.I)
    result["graduation_year"] = int(match.group(1)) if match else None
    result["current_student"] = True if re.search(r"\b(?:currently|pursuing|present)\b", education, re.I) else None
    result["unknowns"] = ["Preferred location", "Work authorization"]
    if not result["graduation_year"]:
        result["unknowns"].append("Graduation year")
    if not degrees:
        result["unknowns"].append("Degree level")
    return result


def local_profile(resume_text: str) -> dict:
    raw = {section: [] for section in SECTIONS}
    current = None
    for line in resume_text.splitlines():
        heading = re.sub(r"[^a-z ]", "", line.casefold()).strip()
        if heading in {"education", "academic background", "academic qualifications"}:
            current = "education"
        elif heading in {"projects", "personal projects", "academic projects"}:
            current = "projects"
        elif heading in {"experience", "work experience", "professional experience", "internships"}:
            current = "experience"
        elif heading in {"skills", "technical skills", "certifications", "achievements", "interests"}:
            current = None
        elif current and line.strip():
            raw[current].append(line.strip()[:350])
    return validate_excerpts(raw, resume_text)
