import os
from unittest.mock import mock_open, patch

import pytest

from app.main import load_env


def test_env_loader_supports_disabled_feeds_and_existing_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("LEVER_BOARDS", raising=False)
    monkeypatch.delenv("ASHBY_BOARDS", raising=False)
    monkeypatch.setenv("GREENHOUSE_BOARDS", "existing")
    content = 'LEVER_BOARDS=\nASHBY_BOARDS="notion,ramp"\nGREENHOUSE_BOARDS=override\n'
    with patch("app.main.os.path.exists", return_value=True), patch("builtins.open", mock_open(read_data=content)):
        load_env()
    assert os.environ["LEVER_BOARDS"] == ""
    assert os.environ["ASHBY_BOARDS"] == "notion,ramp"
    assert os.environ["GREENHOUSE_BOARDS"] == "existing"
