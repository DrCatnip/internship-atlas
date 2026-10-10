from __future__ import annotations

import json
import os

import httpx


async def analyze_match(resume_text: str, job_title: str, job_description: str) -> dict:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")
    body = {
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "Compare an internship with a resume. Reply with JSON only: {\"score\": integer 0-100, \"reason\": one concise sentence, \"eligibility_flags\": array of strings}. Use only evidence in the inputs. If eligibility is unknown, say so; do not assume citizenship, location, or graduation date."},
            {"role": "user", "content": f"RESUME:\n{resume_text[:12000]}\n\nJOB TITLE: {job_title}\nJOB DESCRIPTION:\n{job_description[:12000]}"},
        ],
    }
    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {api_key}"}, json=body)
        response.raise_for_status()
    raw = json.loads(response.json()["choices"][0]["message"]["content"])
    score = raw.get("score")
    reason = raw.get("reason")
    flags = raw.get("eligibility_flags", [])
    if not isinstance(score, int) or not 0 <= score <= 100 or not isinstance(reason, str) or not isinstance(flags, list):
        raise ValueError("Model response did not match the expected format")
    return {"score": score, "reason": reason[:500], "eligibility_flags": [str(flag)[:200] for flag in flags[:5]]}

