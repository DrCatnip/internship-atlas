from __future__ import annotations

import os
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

from app.config import DEMO_MODE, ROOT

DEFAULT_DB = ROOT / "data" / "tracker.db"
DEMO_DB = ROOT / "data" / "demo.db"
database_url = (
    f"sqlite:///{DEMO_DB.as_posix()}"
    if DEMO_MODE
    else os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB.as_posix()}")
)
if database_url.startswith("sqlite:///") and database_url != "sqlite:///:memory:":
    Path(database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(database_url, connect_args={"check_same_thread": False} if database_url.startswith("sqlite") else {})


def init_db() -> None:
    from app import models  # noqa: F401

    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session

