"""Acceptance tests AT-0002-06, AT-0002-07 and AT-0002-10."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

GIT = shutil.which("git", path="/usr/bin") or shutil.which("git")

MUST_BE_IGNORED = [
    ".venv/bin/python",
    ".env",
    ".env.local",
    "key.pem",
    "id.key",
    "credentials.json",
    ".scriptfy-work/candidate/run.py",
    "src/scriptfy/__pycache__/cli.cpython-312.pyc",
    ".pytest_cache/v/cache",
    ".ruff_cache/x",
    "src/scriptfy.egg-info/PKG-INFO",
    ".DS_Store",
]


@pytest.mark.skipif(GIT is None, reason="git is not available")
@pytest.mark.parametrize("path", MUST_BE_IGNORED)
def test_credentials_and_work_area_are_git_ignored(path):
    result = subprocess.run(
        [GIT, "-C", str(REPO_ROOT), "check-ignore", "--no-index", "-q", path],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, f"{path} is not ignored by .gitignore"


def test_console_script_runs_from_the_venv():
    script = Path(sys.executable).parent / "scriptfy"
    assert script.exists(), "console script 'scriptfy' is not installed in this environment"
    for flag in ("--help", "--version"):
        result = subprocess.run([str(script), flag], capture_output=True, text=True, check=False)
        assert result.returncode == 0, result.stderr


def test_dev_requirements_are_pinned_and_hashed():
    top_level = [
        line.strip()
        for line in (REPO_ROOT / "requirements-dev.in").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert top_level, "requirements-dev.in lists no packages"
    assert all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[A-Za-z0-9_.\-]+", req) for req in top_level)

    lock = (REPO_ROOT / "requirements-dev.lock").read_text()
    pinned = re.findall(r"^([A-Za-z0-9_.\-]+)==\S+ \\$", lock, flags=re.MULTILINE)
    assert pinned, "lock file pins no packages"
    for name in pinned:
        block = lock.split(f"{name}==", 1)[1].split("\n\n", 1)[0]
        assert "--hash=sha256:" in block, f"{name} has no hash in the lock file"
