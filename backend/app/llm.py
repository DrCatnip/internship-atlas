from __future__ import annotations

import asyncio
import json
import os
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.resume import digest

REVIEW_VERSION = "review-1"
REVIEW_SCHEMA_NAME = "internship_review"
ResponseModel = TypeVar("ResponseModel", bound=BaseModel)


class ReviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    score: int = Field(ge=0, le=100)
    reason: str = Field(min_length=1, max_length=500)
    eligibility_flags: list[str] = Field(max_length=5)


def review_cache_key(resume_hash: str, job_content_hash: str) -> str:
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    return digest(json.dumps([REVIEW_VERSION, model, resume_hash, job_content_hash]))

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


async def structured_completion(
    messages: list[dict],
    response_model: type[ResponseModel],
    schema_name: str,
    retry_instruction: str,
) -> ResponseModel:
    """Request strict JSON and retry once only when its decoded shape is invalid."""
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")
    request_messages = list(messages)
    body = {
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        "temperature": 0,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": schema_name,
                "strict": True,
                "schema": response_model.model_json_schema(),
            },
        },
        "messages": request_messages,
    }
    for attempt in range(2):
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=body,
            )
            response.raise_for_status()
        try:
            payload = response.json()
            raw = json.loads(payload["choices"][0]["message"]["content"])
            return response_model.model_validate(raw)
        except (json.JSONDecodeError, ValidationError, KeyError, IndexError, TypeError) as exc:
            if attempt == 1:
                raise ValueError("Model response did not match the expected format") from exc
            request_messages.append({"role": "user", "content": retry_instruction})
    raise ValueError("Model response did not match the expected format")


async def analyze_match(resume_text: str, job_title: str, job_description: str) -> dict:
    validated = await structured_completion(
        [
            {"role": "system", "content": "Compare an internship with a resume. Reply with JSON only: {\"score\": integer 0-100, \"reason\": one concise sentence, \"eligibility_flags\": array of strings}. Use only evidence in the inputs. If eligibility is unknown, say so; do not assume citizenship, location, or graduation date."},
            {"role": "user", "content": f"RESUME:\n{resume_text[:12000]}\n\nJOB TITLE: {job_title}\nJOB DESCRIPTION:\n{job_description[:12000]}"},
        ],
        ReviewResponse,
        REVIEW_SCHEMA_NAME,
        "The previous reply was invalid. Return only valid JSON matching the requested review schema.",
    )
    return {
        "score": validated.score,
        "reason": validated.reason,
        "eligibility_flags": [flag[:200] for flag in validated.eligibility_flags[:5]],
    }

