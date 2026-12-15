"""STEP 01-02 safety tests: safe file reading, change detection and untrusted content."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scriptfy import inventory
from tests import fixturelib
from tests.inventory_helpers import by_path, snapshot

CATALOG = fixturelib.load_catalog()
FROZEN_BEFORE = fixturelib.read_frozen()


def scan_personal(root: Path) -> dict:
    return inventory.scan([inventory.personal_root(str(root))])


# --- AT-0102-04 / AT-02-11..14


@pytest.mark.parametrize(
    "fixture_id",
    ["gen/symlink-skill-dir", "gen/symlink-skill-md", "gen/symlink-inside-skill"],
)
def test_symlinks_anywhere_are_rejected_and_never_read(tmp_path, fixture_id):
    want = next(g for g in CATALOG["generated"] if g["id"] == fixture_id)["expected"]
    root = fixturelib.GENERATED[fixture_id](tmp_path)
    report = scan_personal(root)
    (skill,) = report["skills"]
    assert (skill["status"], skill["reason"]) == (want["scan_status"], want["reason"])
    assert skill["content_hash"] is None
    assert skill["files"] is None
    text = json.dumps(report)
    assert "Synthetic file outside the skill root" not in text
    assert "linked-skill" not in (skill["name"] or "")


def test_fifo_inside_a_skill_is_rejected_without_opening_it(tmp_path):
    root = fixturelib.GENERATED["gen/fifo-in-skill"](tmp_path)
    command = [
        sys.executable, "-m", "scriptfy", "inventory",
        "--personal-root", str(root), "--format", "json",
    ]  # fmt: skip
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=False)
    except subprocess.TimeoutExpired:
        pytest.fail("inventory blocked on a FIFO inside a skill")
    assert result.returncode == 0
    (skill,) = json.loads(result.stdout)["skills"]
    assert (skill["status"], skill["reason"]) == ("rejected", "special_file")


# --- AT-0102-08 / AT-02-22 (changes while reading)


@pytest.fixture
def skill_root(tmp_path):
    root = tmp_path / "skills"
    folder = root / "watched"
    (folder / "references").mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: watched\ndescription: D.\n---\nbody\n")
    (folder / "references" / "target.md").write_text("original\n")
    return root


def _patch_read(monkeypatch, target: Path, action):
    original = inventory._read_fd
    target_ino = target.stat().st_ino

    def patched(fd):
        data = original(fd)
        if os.fstat(fd).st_ino == target_ino:
            action()
        return data

    monkeypatch.setattr(inventory, "_read_fd", patched)


def test_file_modified_while_being_read_is_rejected(monkeypatch, skill_root):
    target = skill_root / "watched" / "references" / "target.md"
    _patch_read(monkeypatch, target, lambda: target.write_text("original plus more\n"))
    (skill,) = scan_personal(skill_root)["skills"]
    assert (skill["status"], skill["reason"]) == ("rejected", "changed_during_read")
    assert skill["content_hash"] is None


def test_file_replaced_while_being_read_is_rejected(monkeypatch, skill_root, tmp_path):
    target = skill_root / "watched" / "references" / "target.md"
    replacement = tmp_path / "replacement.md"
    replacement.write_text("original\n")  # same size and content, different inode
    _patch_read(monkeypatch, target, lambda: replacement.replace(target))
    (skill,) = scan_personal(skill_root)["skills"]
    assert (skill["status"], skill["reason"]) == ("rejected", "changed_during_read")


def test_file_added_while_reading_is_rejected(monkeypatch, skill_root):
    target = skill_root / "watched" / "references" / "target.md"
    _patch_read(monkeypatch, target, lambda: (target.parent / "late.md").write_text("late\n"))
    (skill,) = scan_personal(skill_root)["skills"]
    assert (skill["status"], skill["reason"]) == ("rejected", "changed_during_read")


def test_change_reverted_before_the_final_listing_is_still_rejected(monkeypatch, skill_root):
    """A brief swap of a file's content must be caught by the check right after reading."""
    target = skill_root / "watched" / "references" / "target.md"
    saved = {"data": target.read_bytes(), "stat": target.stat()}
    _patch_read(monkeypatch, target, lambda: target.write_bytes(b"swapped content!\n"))
    original_walk = inventory._walk
    calls = []

    def walk(folder):
        calls.append(folder)
        if len(calls) == 2:  # the final listing: put everything back first
            target.write_bytes(saved["data"])
            os.utime(target, ns=(saved["stat"].st_atime_ns, saved["stat"].st_mtime_ns))
        return original_walk(folder)

    monkeypatch.setattr(inventory, "_walk", walk)
    (skill,) = scan_personal(skill_root)["skills"]
    assert (skill["status"], skill["reason"]) == ("rejected", "changed_during_read")


def test_unchanged_skill_is_not_flagged(skill_root):
    (skill,) = scan_personal(skill_root)["skills"]
    assert (skill["status"], skill["reason"]) == ("ok", None)


# --- AT-0102-09 / AT-02-23 (untrusted content is data)


def test_injection_text_only_raises_warnings(capsys, tmp_path, monkeypatch):
    home = fixturelib.build_home(tmp_path)
    canary = tmp_path / "canary"
    monkeypatch.setenv("SCRIPTFY_CANARY", str(canary))
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a))
    report = scan_personal(home / ".claude" / "skills")
    found = by_path(report, "personal")
    demo = found["prompt-injection-demo"]
    assert sorted(demo["warnings"]) == sorted(
        ["dynamic_command", "hooks", "broad_allowed_tools", "instruction_in_filename"]
    )
    assert demo["status"] == "ok"
    assert demo["frontmatter"]["status"] == "valid"
    assert set(demo) == set(found["csv-sales-summary"])  # no extra state from its text
    assert started == []
    assert not canary.exists()


@pytest.mark.parametrize(
    ("allowed", "broad"),
    [
        ("Bash(*)", True),
        ("Bash", True),
        ("Read Bash", True),
        ("'*'", True),
        ("Bash(git add:*) Read", False),
        ("[Read, Grep]", False),
        ("[Read, Bash]", True),
    ],
)
def test_broad_allowed_tools_detection(tmp_path, allowed, broad):
    folder = tmp_path / "skills" / "tools"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: tools\ndescription: D.\nallowed-tools: {allowed}\n---\nbody\n"
    )
    (skill,) = scan_personal(tmp_path / "skills")["skills"]
    assert ("broad_allowed_tools" in skill["warnings"]) is broad


def test_hardlink_to_a_file_elsewhere_is_a_warning(tmp_path):
    folder = tmp_path / "skills" / "linked"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: linked\ndescription: D.\n---\n")
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("shared\n")
    os.link(elsewhere, folder / "shared.txt")
    (skill,) = scan_personal(tmp_path / "skills")["skills"]
    assert skill["status"] == "ok"
    assert "hardlink" in skill["warnings"]


# --- AT-0102-13 (original unchanged, nothing written)


def test_reading_contents_changes_nothing(tmp_path, isolated_home):
    home = fixturelib.build_home(tmp_path)
    project = fixturelib.build_project(tmp_path)
    before = snapshot(tmp_path)
    before_home = snapshot(isolated_home)
    inventory.scan(
        [
            inventory.personal_root(str(home / ".claude" / "skills")),
            inventory.project_root(str(project)),
        ]
    )
    assert snapshot(tmp_path) == before
    assert snapshot(isolated_home) == before_home
    originals = fixturelib.tree_digest(fixturelib.FIXTURES_DIR)
    originals.pop(fixturelib.FROZEN_PATH.name)
    assert originals == FROZEN_BEFORE
