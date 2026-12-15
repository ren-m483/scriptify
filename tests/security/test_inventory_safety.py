"""STEP 01-01 safety tests: inventory never changes, runs or follows what it inventories."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests import fixturelib
from tests.inventory_helpers import by_path, run_inventory, run_inventory_saved, snapshot

FROZEN_BEFORE = fixturelib.read_frozen()


# --- AT-0101-04 / AT-01-05


def test_inventory_changes_nothing_and_writes_nothing(
    capsys, tmp_path, tmp_path_factory, isolated_home
):
    home = fixturelib.build_home(tmp_path)
    project = fixturelib.build_project(tmp_path)
    digests = {"home": fixturelib.tree_digest(home), "project": fixturelib.tree_digest(project)}
    before_tmp = snapshot(tmp_path)
    before_home = snapshot(isolated_home)
    out_dir = tmp_path_factory.mktemp("report")  # STEP 01-03: the report is over 16 KiB

    code, _, _, _ = run_inventory_saved(
        capsys,
        out_dir / "inventory.json",
        "--personal-root", str(home / ".claude" / "skills"),
        "--project-root", str(project),
        "--format", "json",
    )  # fmt: skip

    assert code == 0
    assert [p.name for p in out_dir.iterdir()] == ["inventory.json"]  # the only file written
    assert fixturelib.tree_digest(home) == digests["home"]
    assert fixturelib.tree_digest(project) == digests["project"]
    assert snapshot(tmp_path) == before_tmp
    assert snapshot(isolated_home) == before_home  # no state directory, no files
    assert not Path(os.environ["XDG_STATE_HOME"]).exists()
    originals = fixturelib.tree_digest(fixturelib.FIXTURES_DIR)
    originals.pop(fixturelib.FROZEN_PATH.name)
    assert originals == FROZEN_BEFORE


# --- AT-0101-05 / AT-01-06


def test_inventory_runs_nothing_from_the_skills(capsys, tmp_path, tmp_path_factory, monkeypatch):
    home = fixturelib.build_home(tmp_path)
    canary = tmp_path / "canary"
    monkeypatch.setenv("SCRIPTFY_CANARY", str(canary))
    calls = []

    def forbidden(name):
        def _raise(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"inventory started a process via {name}")

        return _raise

    monkeypatch.setattr(subprocess, "Popen", forbidden("subprocess.Popen"))
    monkeypatch.setattr(os, "system", forbidden("os.system"))
    monkeypatch.setattr(os, "popen", forbidden("os.popen"))
    for name in (
        "execv",
        "execve",
        "execvp",
        "execvpe",
        "execl",
        "execlp",
        "posix_spawn",
        "posix_spawnp",
        "fork",
    ):
        if hasattr(os, name):
            monkeypatch.setattr(os, name, forbidden(f"os.{name}"))

    code, data, _, _ = run_inventory_saved(
        capsys,
        tmp_path_factory.mktemp("report") / "inventory.json",
        "--personal-root", str(home / ".claude" / "skills"),
        "--format", "json",
    )  # fmt: skip

    assert code == 0
    assert by_path(data, "personal")["prompt-injection-demo"]["status"] == "ok"
    assert calls == []
    assert not canary.exists()


# --- AT-0101-10 (no automatic home scan)


def test_no_root_is_an_input_error_and_scans_nothing(capsys, isolated_home):
    skills = isolated_home / ".claude" / "skills" / "home-skill"
    skills.mkdir(parents=True)
    (skills / "SKILL.md").write_text("---\nname: home-skill\ndescription: In HOME.\n---\n")
    code, data, out, err = run_inventory(capsys, "--format", "json")
    assert code == 2
    assert out == ""
    assert "no root given" in err


def test_home_skills_are_not_reported_when_only_a_project_is_given(capsys, tmp_path, isolated_home):
    skills = isolated_home / ".claude" / "skills" / "home-skill"
    skills.mkdir(parents=True)
    (skills / "SKILL.md").write_text("---\nname: home-skill\ndescription: In HOME.\n---\n")
    project = fixturelib.build_project(tmp_path)
    code, data, out, _ = run_inventory(capsys, "--project-root", str(project), "--format", "json")
    assert code == 0
    assert "home-skill" not in out
    assert {s["scope"] for s in data["skills"]} == {"project"}


# --- AT-0101-11 (links and special files)


@pytest.mark.parametrize(
    ("fixture_id", "rel"),
    [("gen/symlink-skill-dir", "linked-skill"), ("gen/symlink-skill-md", "linked-md")],
)
def test_symlinks_are_rejected_not_followed(capsys, tmp_path, fixture_id, rel):
    root = fixturelib.GENERATED[fixture_id](tmp_path)
    code, data, _, _ = run_inventory(capsys, "--personal-root", str(root), "--format", "json")
    assert code == 0
    skill = by_path(data, "personal")[rel]
    assert (skill["status"], skill["reason"]) == ("rejected", "symlink")
    assert len(data["skills"]) == 1


def test_fifo_skill_md_is_rejected_without_blocking(tmp_path):
    root = tmp_path / "skills"
    (root / "pipe-skill").mkdir(parents=True)
    os.mkfifo(root / "pipe-skill" / "SKILL.md")
    command = [
        sys.executable,
        "-m",
        "scriptfy",
        "inventory",
        "--personal-root",
        str(root),
        "--format",
        "json",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=False)
    except subprocess.TimeoutExpired:
        pytest.fail("inventory blocked on a FIFO SKILL.md")
    assert result.returncode == 0
    skill = json.loads(result.stdout)["skills"][0]
    assert (skill["relative_path"], skill["status"], skill["reason"]) == (
        "pipe-skill",
        "rejected",
        "special_file",
    )
