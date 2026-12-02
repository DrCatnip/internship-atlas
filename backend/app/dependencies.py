from __future__ import annotations

from fastapi import HTTPException

from app.config import DEMO_MODE, NO_AI


def require_ai_enabled() -> None:
    if DEMO_MODE:
        raise HTTPException(403, "Disabled in demo mode")
    if NO_AI:
        raise HTTPException(403, "AI is disabled by NO_AI")
