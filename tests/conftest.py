"""Shared pytest fixtures for Scriptfy.

Every test runs with HOME and XDG_STATE_HOME pointing at a per-test temporary
directory, so no test can read or write the user's real home, skills or
Claude Code settings by accident (AT-0002-08).
"""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local" / "state"))
    return home
