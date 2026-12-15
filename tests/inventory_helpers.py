"""Shared helpers for the STEP 01-01 inventory tests."""

import hashlib
import json
import os
import stat
from pathlib import Path

import pytest

from scriptfy import cli
from tests import fixturelib


def run_inventory(
    capsys: pytest.CaptureFixture[str], *args: str
) -> tuple[int, dict | None, str, str]:
    """Run ``scriptfy inventory ARGS`` in-process. Return (code, parsed JSON or None, out, err)."""
    try:
        code = cli.main(["inventory", *args])
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    out, err = capsys.readouterr()
    data = json.loads(out) if out.strip() else None
    return code, data, out, err


def personal_direct_skills() -> list[str]:
    """Directory names of catalog skills that sit directly in the personal skills root."""
    prefix = "home/dot-claude/skills/"
    names = []
    for skill in fixturelib.load_catalog()["skills"]:
        path = skill["path"]
        if path.startswith(prefix) and "/" not in path[len(prefix) :]:
            names.append(path[len(prefix) :])
    return sorted(names)


def project_skills() -> list[str]:
    prefix = "project/dot-claude/skills/"
    return sorted(
        skill["path"][len(prefix) :]
        for skill in fixturelib.load_catalog()["skills"]
        if skill["path"].startswith(prefix)
    )


def by_path(data: dict, scope: str) -> dict[str, dict]:
    return {s["relative_path"]: s for s in data["skills"] if s["scope"] == scope}


def snapshot(root: Path) -> dict[str, tuple]:
    """Every path under root with its type, mode and (for files) content hash."""
    result = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            st = path.lstat()
            rel = path.relative_to(root).as_posix()
            if stat.S_ISREG(st.st_mode):
                result[rel] = ("file", st.st_mode, hashlib.sha256(path.read_bytes()).hexdigest())
            else:
                result[rel] = (stat.S_IFMT(st.st_mode), st.st_mode, None)
    return result
