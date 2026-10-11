import os

DEFAULT_BOARDS = "databricks,asana,mongodb,figma,cloudflare,roblox,duolingo,stripe,pinterest,rubrik,verkada"


def configured_boards() -> list[str]:
    return list(dict.fromkeys(board.strip().lower() for board in os.getenv("GREENHOUSE_BOARDS", DEFAULT_BOARDS).split(",") if board.strip()))
