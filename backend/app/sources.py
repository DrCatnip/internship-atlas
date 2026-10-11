import os
from dataclasses import dataclass

DEFAULT_BOARDS = "databricks,asana,mongodb,figma,cloudflare,roblox,duolingo,stripe,pinterest,rubrik,verkada,airbnb,lyft,reddit,discord,twilio,elastic,dropbox,affirm,gusto,okta,robinhood,samsara,datadog"
DEFAULT_LEVER_BOARDS = "palantir,paytm,meesho,spotify,zoox"
DEFAULT_ASHBY_BOARDS = "openai,notion,ramp,perplexity,replit,linear,snowflake,sentry"
COMPANY_NAMES = {"mongodb": "MongoDB", "openai": "OpenAI", "paytm": "Paytm", "datadog": "Datadog", "airbnb": "Airbnb"}


def company_name(board: str) -> str:
    return COMPANY_NAMES.get(board, board.replace("-", " ").title())


@dataclass(frozen=True)
class SourceBoard:
    provider: str
    board: str

    @property
    def key(self) -> str:
        return f"{self.provider.lower()}:{self.board}"

    def summary(self, count: int, status: str | None = None) -> dict:
        result = {"key": self.key, "source": self.provider, "board": self.board, "company": company_name(self.board), "count": count}
        if status:
            result["status"] = status
        return result


def _boards(variable: str, defaults: str) -> list[str]:
    return list(dict.fromkeys(board.strip().lower() for board in os.getenv(variable, defaults).split(",") if board.strip()))


def configured_boards() -> list[str]:
    return _boards("GREENHOUSE_BOARDS", DEFAULT_BOARDS)


def configured_sources() -> list[SourceBoard]:
    return [SourceBoard(provider, board) for provider, variable, defaults in [("Greenhouse", "GREENHOUSE_BOARDS", DEFAULT_BOARDS), ("Lever", "LEVER_BOARDS", DEFAULT_LEVER_BOARDS), ("Ashby", "ASHBY_BOARDS", DEFAULT_ASHBY_BOARDS)] for board in _boards(variable, defaults)]
