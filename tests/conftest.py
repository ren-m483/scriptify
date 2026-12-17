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


# --- container tests (STEP 03-04)


def pytest_collection_modifyitems(config, items):
    """Skip the ``docker`` tests, saying why, when no container can be run."""
    from tests import docker_helpers

    if any("docker" in item.keywords for item in items) and not docker_helpers.docker_available():
        skip = pytest.mark.skip(reason=docker_helpers.SKIP_REASON)
        for item in items:
            if "docker" in item.keywords:
                item.add_marker(skip)


@pytest.fixture(autouse=True)
def docker_socket(request, monkeypatch: pytest.MonkeyPatch):
    """Point the docker client of a ``docker`` test at the daemon (the temporary HOME hides it)."""
    if "docker" in request.keywords:
        from tests import docker_helpers

        host = docker_helpers.docker_host()
        if host:
            monkeypatch.setenv("DOCKER_HOST", host)
