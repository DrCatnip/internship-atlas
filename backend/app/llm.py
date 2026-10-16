from __future__ import annotations

import asyncio
import json
import os
import time
from collections import deque
from collections.abc import Awaitable, Callable

import httpx

_agent_gate = asyncio.Lock()
_recent_usage: deque[tuple[float, int]] = deque()


async def agent_completion(messages: list[dict], tools: list[dict] | None = None, progress: Callable[[str], Awaitable[None]] | None = None) -> dict:
    """Pace research requests conservatively for the published free-tier TPM limit."""
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise RuntimeError("No API key configured")
    estimate = int(len(json.dumps([messages, tools])) / 3.5) + 1700
    if estimate > 7400:
        raise ValueError("Research context exceeds the request budget")
    body = {"model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), "messages": messages, "temperature": 0, "reasoning_effort": "low", "max_completion_tokens": 1700}
    if tools:
        body.update(tools=tools, tool_choice="required")
    else:
        body["response_format"] = {"type": "json_object"}
    async with _agent_gate:
        announced = False
        while True:
            now = time.monotonic()
            while _recent_usage and now - _recent_usage[0][0] >= 61:
                _recent_usage.popleft()
            if sum(tokens for _, tokens in _recent_usage) + estimate <= 7400:
                break
            if progress and not announced:
                await progress("Waiting for the free-tier token allowance before the next model request.")
                announced = True
            await asyncio.sleep(min(15, max(0.1, 61 - (now - _recent_usage[0][0]))))
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                response = await client.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=body)
                response.raise_for_status()
            payload = response.json()
        except Exception:
            _recent_usage.append((time.monotonic(), estimate))
            raise
        _recent_usage.append((time.monotonic(), int(payload.get("usage", {}).get("total_tokens", estimate))))
    message = payload["choices"][0]["message"]
    return {key: message[key] for key in ("role", "content", "tool_calls") if key in message}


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

