from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from typing import TYPE_CHECKING

from app.resume import SKILLS, detect_skills
from app.eligibility import check_eligibility

if TYPE_CHECKING:
    from app.models import Job

STOPWORDS = {"and", "the", "for", "with", "you", "our", "are", "will", "have", "this", "that", "from", "your", "their", "work", "team", "role", "job", "intern", "internship", "experience", "skills", "about", "into", "using", "able", "can", "not", "all"}


@lru_cache(maxsize=256)
def _resume_skills(resume_text: str) -> frozenset[str]:
    return frozenset(detect_skills(resume_text))


def rank_jobs(jobs: list[Job], evidence: dict | None) -> list[Job]:
    return sorted(jobs, key=lambda item: (check_eligibility(evidence, item.title, item.description)["status"] == "potential_mismatch" if evidence else False, -(item.ai_score if item.ai_score is not None else item.local_score or 0), item.id or 0))


def tokens(text: str) -> Counter[str]:
    return Counter(word for word in re.findall(r"[a-z][a-z0-9+#.-]{1,}", text.lower()) if word not in STOPWORDS)


def score_job(resume_text: str, job_title: str, job_description: str) -> tuple[int, list[str], list[str]]:
    resume_skills = _resume_skills(resume_text)
    job_skills = set(detect_skills(job_title + " " + job_description))
    matched = sorted(resume_skills & job_skills)
    missing = sorted(job_skills - resume_skills)
    skill_score = len(matched) / len(job_skills) if job_skills else 0.0

    resume_terms = tokens(resume_text)
    job_terms = tokens(job_title + " " + job_description)
    overlap = sum(min(count, job_terms[term]) for term, count in resume_terms.items())
    denominator = math.sqrt(sum(v * v for v in resume_terms.values()) * sum(v * v for v in job_terms.values()))
    text_score = overlap / denominator if denominator else 0.0
    normalized_text = min(1.0, text_score * 4)
    score = round(100 * (0.7 * skill_score + 0.3 * normalized_text))
    return max(0, min(100, score)), matched, missing
