from __future__ import annotations

import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def load_env() -> None:
    path = str(ROOT / ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig") as env_file:
        for line in env_file:
            key, separator, value = line.strip().partition("=")
            key, value = key.strip(), value.strip()
            if separator and key and not key.startswith("#") and key not in os.environ:
                if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                    value = value[1:-1]
                os.environ[key] = value


load_env()


def _enabled(name: str) -> bool:
    return os.getenv(name, "").strip().casefold() in {"1", "true", "yes", "on"}


DEMO_MODE = _enabled("DEMO_MODE")
NO_AI = _enabled("NO_AI")
