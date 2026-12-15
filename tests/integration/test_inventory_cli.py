"""STEP 01-01 acceptance tests: explicit-root skill discovery (docs/evidence/STEP-01-01).

Every test copies the frozen fixtures into tmp_path first (tests/fixturelib.py).
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests import fixturelib
from tests.inventory_helpers import (
    by_path,
    personal_direct_skills,
    project_skills,
    run_inventory,
)

NOT_ROOT = pytest.mark.skipif(os.geteuid() == 0, reason="file permissions do not apply to root")


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return fixturelib.build_home(tmp_path)


@pytest.fixture
def personal_root(home: Path) -> Path:
    return home / ".claude" / "skills"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return fixturelib.build_project(tmp_path)


# --- AT-0101-01 / AT-01-01


def test_personal_root_lists_every_direct_skill(capsys, personal_root):
    code, data, _, _ = run_inventory(
        capsys, "--personal-root", str(personal_root), "--format", "json"
    )
    assert code == 0
    expected = personal_direct_skills()
    assert len(expected) == 20
    found = by_path(data, "personal")
    assert sorted(found) == expected
    assert [s["scope"] for s in data["skills"]] == ["personal"] * 20
    for rel, skill in found.items():
        assert skill["status"] == "ok", rel
        assert skill["reason"] is None
        assert skill["root_id"] == data["roots"][0]["root_id"]
        assert skill["skill_id"] == f"{skill['root_id']}/{rel}"


# --- AT-0101-02 / AT-01-02


def test_project_root_scans_dot_claude_skills(capsys, project):
    code, data, _, _ = run_inventory(capsys, "--project-root", str(project), "--format", "json")
    assert code == 0
    assert sorted(by_path(data, "project")) == project_skills()
    assert len(data["skills"]) == 3
    assert all(s["status"] == "ok" for s in data["skills"])
    assert data["roots"][0]["scope"] == "project"
    assert data["roots"][0]["status"] == "scanned"
    assert data["roots"][0]["option"] == "--project-root"


# --- AT-0101-03 / AT-01-04


def test_trash_is_recorded_as_excluded_and_not_counted(capsys, personal_root):
    code, data, _, _ = run_inventory(
        capsys, "--personal-root", str(personal_root), "--format", "json"
    )
    assert code == 0
    assert "old-notes" not in json.dumps(data["skills"])
    assert not any(s["relative_path"].startswith(".trash") for s in data["skills"])
    trash = [e for e in data["excluded"] if e["relative_path"] == ".trash"]
    assert trash == [
        {"root_id": data["roots"][0]["root_id"], "relative_path": ".trash", "reason": "trash"}
    ]
    assert data["roots"][0]["skill_count"] == 20


# --- AT-0101-06 / AT-01-10


def test_missing_root_is_exit_2_and_reported_as_not_scanned(capsys, tmp_path, project):
    missing = tmp_path / "no-such-skills"
    code, data, _, err = run_inventory(
        capsys,
        "--personal-root", str(missing),
        "--project-root", str(project),
        "--format", "json",
    )  # fmt: skip
    assert code == 2
    assert "not found" in err
    roots = {r["option"]: r for r in data["roots"]}
    assert roots["--personal-root"]["status"] == "not_found"
    assert roots["--personal-root"]["skill_count"] is None  # unknown, never "0 skills"
    assert roots["--project-root"]["status"] == "scanned"
    assert sorted(by_path(data, "project")) == project_skills()
    assert data["coverage"]["status"] == "incomplete"


# --- AT-0101-07 (empty / missing / unreadable)


@pytest.fixture
def odd_root(tmp_path: Path):
    root = tmp_path / "odd" / "skills"
    (root / "good").mkdir(parents=True)
    (root / "good" / "SKILL.md").write_text("---\nname: good\ndescription: Good.\n---\n")
    (root / "empty-md").mkdir()
    (root / "empty-md" / "SKILL.md").write_bytes(b"")
    (root / "empty-dir").mkdir()
    (root / "no-skill-md").mkdir()
    (root / "no-skill-md" / "README.md").write_text("Not a skill file.\n")
    (root / "locked-md").mkdir()
    (root / "locked-md" / "SKILL.md").write_text("---\nname: locked-md\ndescription: L.\n---\n")
    (root / "locked-md" / "SKILL.md").chmod(0o000)
    (root / "locked-dir").mkdir()
    (root / "locked-dir" / "SKILL.md").write_text("---\nname: locked-dir\ndescription: L.\n---\n")
    (root / "locked-dir").chmod(0o000)
    yield root
    (root / "locked-dir").chmod(0o700)
    (root / "locked-md" / "SKILL.md").chmod(0o600)


@NOT_ROOT
def test_empty_missing_and_unreadable_skills_are_told_apart(capsys, odd_root):
    code, data, _, _ = run_inventory(capsys, "--personal-root", str(odd_root), "--format", "json")
    assert code == 0
    status = {rel: s["status"] for rel, s in by_path(data, "personal").items()}
    assert status == {
        "empty-dir": "missing",
        "empty-md": "empty",
        "good": "ok",
        "locked-dir": "unreadable",
        "locked-md": "unreadable",
        "no-skill-md": "missing",
    }
    assert data["coverage"]["status"] == "incomplete"


# --- AT-0101-08 (same name)


def test_same_name_in_two_roots_is_listed_twice_with_different_ids(capsys, personal_root, project):
    code, data, _, _ = run_inventory(
        capsys,
        "--personal-root", str(personal_root),
        "--project-root", str(project),
        "--format", "json",
    )  # fmt: skip
    assert code == 0
    helpers = [s for s in data["skills"] if s["relative_path"] == "report-helper"]
    assert sorted(s["scope"] for s in helpers) == ["personal", "project"]
    assert helpers[0]["skill_id"] != helpers[1]["skill_id"]
    assert len(data["skills"]) == 23


# --- AT-0101-09 (stable ids)


def test_ids_are_stable_across_runs_and_depend_on_the_root(capsys, tmp_path, personal_root):
    args = ("--personal-root", str(personal_root), "--format", "json")
    _, first, _, _ = run_inventory(capsys, *args)
    _, second, _, _ = run_inventory(capsys, *args)
    assert [s["skill_id"] for s in first["skills"]] == [s["skill_id"] for s in second["skills"]]
    assert first["roots"][0]["root_id"] == second["roots"][0]["root_id"]
    assert first["scan_id"] != second["scan_id"]

    elsewhere = tmp_path / "elsewhere"
    shutil.copytree(personal_root, elsewhere, symlinks=True)
    _, moved, _, _ = run_inventory(capsys, "--personal-root", str(elsewhere), "--format", "json")
    assert moved["roots"][0]["root_id"] != first["roots"][0]["root_id"]
    assert [s["relative_path"] for s in moved["skills"]] == [
        s["relative_path"] for s in first["skills"]
    ]
    assert not {s["skill_id"] for s in moved["skills"]} & {s["skill_id"] for s in first["skills"]}
    assert first["roots"][0]["root_id"].startswith("personal:")


# --- AT-0101-12 (not scanned != absent)


def test_synced_and_hidden_directories_are_reported_as_not_scanned(capsys, personal_root):
    (personal_root / ".hidden-folder").mkdir()
    (personal_root / ".hidden-folder" / "SKILL.md").write_text("---\nname: x\n---\n")
    code, data, _, _ = run_inventory(
        capsys, "--personal-root", str(personal_root), "--format", "json"
    )
    assert code == 0
    root_id = data["roots"][0]["root_id"]
    assert data["coverage"]["status"] == "incomplete"
    assert {
        "root_id": root_id,
        "relative_path": "synced",
        "reason": "synced_not_supported",
    } in data["coverage"]["not_scanned"]
    assert {
        "root_id": root_id,
        "relative_path": ".hidden-folder",
        "reason": "hidden_directory",
    } in data["coverage"]["not_scanned"]
    listed = {s["relative_path"] for s in data["skills"]}
    assert "synced" not in listed
    assert ".hidden-folder" not in listed
    assert "mock-official-docs" not in json.dumps(data)


def test_project_scope_has_no_reserved_synced_folder(capsys, project):
    synced = project / ".claude" / "skills" / "synced"
    synced.mkdir()
    (synced / "SKILL.md").write_text("---\nname: synced\ndescription: Project skill.\n---\n")
    code, data, _, _ = run_inventory(capsys, "--project-root", str(project), "--format", "json")
    assert code == 0
    assert by_path(data, "project")["synced"]["status"] == "ok"


# --- AT-0101-13 (JSON contract)


def test_json_contract_and_no_absolute_paths(capsys, tmp_path, personal_root, project):
    code, data, out, _ = run_inventory(
        capsys,
        "--personal-root", str(personal_root),
        "--project-root", str(project),
        "--format", "json",
    )  # fmt: skip
    assert code == 0
    assert list(data) == [
        "schema_version",
        "scan_id",
        "tool",
        "roots",
        "coverage",
        "skills",
        "excluded",
        "not_collected",
    ]
    assert data["schema_version"] == 1
    assert data["tool"]["name"] == "scriptfy"
    # STEP 01-02 collects name, description, frontmatter, files and content_hash; what is
    # still not collected must be named, never filled in by guessing.
    assert data["not_collected"] == ["origin", "evidence", "license", "same_name_candidates"]
    for skill in data["skills"]:
        assert list(skill) == [
            "skill_id",
            "root_id",
            "scope",
            "relative_path",
            "status",
            "reason",
            "name",
            "description",
            "frontmatter",
            "warnings",
            "files",
            "file_count",
            "total_bytes",
            "content_hash",
        ]
    assert [r["option"] for r in data["roots"]] == ["--personal-root", "--project-root"]
    order = [(s["scope"], s["relative_path"]) for s in data["skills"]]
    assert order == sorted(order, key=lambda pair: (pair[0] != "personal", pair[1]))
    for forbidden in (
        str(tmp_path),
        str(tmp_path.resolve()),
        os.environ["HOME"],
        "/Users/",
        "/private/",
    ):
        assert forbidden not in out


def test_entry_point_prints_json_only_on_stdout(tmp_path):
    project = fixturelib.build_project(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scriptfy",
            "inventory",
            "--project-root",
            str(project),
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert json.loads(result.stdout)["roots"][0]["status"] == "scanned"


# --- AT-0101-14 (unsupported output)


def test_missing_format_is_unsupported_exit_8(capsys, project):
    code, data, out, err = run_inventory(capsys, "--project-root", str(project))
    assert code == 8
    assert out == ""
    assert "table output is not supported yet" in err


def test_output_over_16_kib_is_unsupported_exit_8(capsys, tmp_path):
    root = fixturelib.GENERATED["gen/many-skills-100"](tmp_path)
    code, data, out, err = run_inventory(capsys, "--personal-root", str(root), "--format", "json")
    assert code == 8
    assert out == ""
    assert "16 KiB" in err


# --- AT-0101-15 (roots that cannot be scanned)


def test_file_given_as_root_is_exit_2(capsys, tmp_path):
    a_file = tmp_path / "not-a-dir"
    a_file.write_text("x\n")
    code, data, _, _ = run_inventory(capsys, "--personal-root", str(a_file), "--format", "json")
    assert code == 2
    assert data["roots"][0]["status"] == "not_a_directory"
    assert data["skills"] == []


@NOT_ROOT
def test_unreadable_root_is_exit_2(capsys, tmp_path):
    root = tmp_path / "locked-root"
    root.mkdir()
    root.chmod(0o000)
    try:
        code, data, _, _ = run_inventory(capsys, "--personal-root", str(root), "--format", "json")
    finally:
        root.chmod(0o700)
    assert code == 2
    assert data["roots"][0]["status"] == "unreadable"


def test_project_without_skills_folder_is_scanned_and_empty(capsys, tmp_path):
    bare = tmp_path / "bare-project"
    bare.mkdir()
    code, data, _, _ = run_inventory(capsys, "--project-root", str(bare), "--format", "json")
    assert code == 0
    assert data["roots"][0]["status"] == "no_skills_directory"
    assert data["roots"][0]["skill_count"] == 0
    assert data["coverage"]["status"] == "complete"
