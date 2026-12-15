"""Shared helpers for the STEP 01-01 inventory tests."""

import hashlib
import json
import os
import pwd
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


REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()


def snapshot(root: Path) -> dict[str, tuple]:
    """Every path under root with its type, mode and (for files) content hash.

    Refuses the user's real home folder and anything above it, whatever HOME says:
    tests may only read their temporary folders (CLAUDE.md; incident in STEP 01-04).
    """
    real = Path(root).resolve()
    if real == REAL_HOME or real in REAL_HOME.parents:
        raise AssertionError(f"refusing to snapshot the real home folder or above: {real}")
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


# --- STEP 01-03 helpers


def run_inventory_saved(
    capsys: pytest.CaptureFixture[str], output: Path, *args: str
) -> tuple[int, dict | None, dict | None, str]:
    """Run ``scriptfy inventory ARGS --output OUTPUT``.

    Return (code, the saved report or None, the stdout summary or None, stderr).
    """
    code, summary, _, err = run_inventory(capsys, *args, "--output", str(output))
    report = json.loads(output.read_text(encoding="utf-8")) if output.exists() else None
    return code, report, summary, err


def make_skill(skills_dir: Path, folder: str, text: str | None = None) -> Path:
    """Create ``skills_dir/folder/SKILL.md``. By default its name is the folder name."""
    skill = skills_dir / folder
    skill.mkdir(parents=True)
    if text is None:
        text = f"---\nname: {folder}\ndescription: Test skill {folder}.\n---\nBody.\n"
    (skill / "SKILL.md").write_text(text, encoding="utf-8")
    return skill


def root_of(report: dict, scope: str, index: int = 0) -> dict:
    return [r for r in report["roots"] if r["scope"] == scope][index]


def skill_at(report: dict, scope: str, rel: str) -> dict:
    (skill,) = [s for s in report["skills"] if s["scope"] == scope and s["relative_path"] == rel]
    return skill


def conflict_named(report: dict, name: str) -> dict:
    (conflict,) = [c for c in report["conflicts"] if c["name"] == name]
    return conflict


def resolutions(conflict: dict) -> dict[str, str]:
    return {m["skill_id"]: m["resolution"] for m in conflict["members"]}


# --- STEP 01-04 helpers


def run_command(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    """Run ``scriptfy ARGS`` in-process. Return (exit code, stdout, stderr)."""
    try:
        code = cli.main(list(args))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    out, err = capsys.readouterr()
    return code, out, err
