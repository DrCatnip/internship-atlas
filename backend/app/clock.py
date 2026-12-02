from __future__ import annotations

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def today() -> date:
    timezone = os.getenv("APP_TIMEZONE", "").strip()
    if not timezone:
        return date.today()
    try:
        return datetime.now(ZoneInfo(timezone)).date()
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"APP_TIMEZONE is not available in the system timezone database: {timezone}") from exc
