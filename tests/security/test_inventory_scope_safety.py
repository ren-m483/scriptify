"""STEP 01-03 safety tests (AT-0103-11): only the named roots are touched.

Every file-system call the scan makes is recorded. Each path under the test folder
must be inside a named root (or the --output folder), or be a parent folder of one
that was only looked up (``lstat``/``stat``) while resolving it. Folders that were not
named, such as ``~/.claude/plugins``, must never be touched at all.
"""

import os
from pathlib import Path

import pytest

from scriptfy import cli
from tests import fixturelib
from tests.inventory_helpers import make_skill, snapshot

LOOKUPS = {"lstat", "stat"}


@pytest.fixture
def layout(tmp_path: Path) -> dict[str, Path]:
    home = fixturelib.build_home(tmp_path)
    claude = home / ".claude"
    make_skill(claude / "plugins" / "cache" / "market" / "other" / "skills", "unnamed-plugin-skill")
    (claude / "settings.json").write_text('{"secret": "do-not-read"}\n')
    project = fixturelib.build_project(tmp_path)
    (project / ".claude" / "commands").mkdir()
    (project / ".claude" / "commands" / "cmd.md").write_text("do-not-read\n")
    make_skill(project / "sub" / ".claude" / "skills", "nested-skill")
    plugin = fixturelib.build_plugins(tmp_path) / "example-plugin"
    added = tmp_path / "added"
    make_skill(added / ".claude" / "skills", "added-skill")
    out = tmp_path / "out"
    out.mkdir()
    return {
        "base": tmp_path,
        "personal": claude / "skills",
        "project": project,
        "added": added,
        "plugin": plugin,
        "out": out,
        "claude": claude,
    }


def _record(monkeypatch, calls: list[tuple[str, str]]) -> None:
    for name in ("lstat", "stat", "open", "scandir", "listdir"):
        original = getattr(os, name)

        def wrapper(*args, _name=name, _original=original, **kwargs):
            if args and isinstance(args[0], (str, bytes, os.PathLike)):
                calls.append((_name, os.path.normpath(os.fsdecode(os.fspath(args[0])))))
            return _original(*args, **kwargs)

        monkeypatch.setattr(os, name, wrapper)


def _variants(path: Path) -> list[str]:
    return sorted({os.path.normpath(str(path)), os.path.normpath(str(path.resolve()))})


def _inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder + os.sep)


# STEP 01-04 (AT-0104-04): the same check for the table and for `status`.
COMMANDS = {
    "inventory_json_output": ["inventory", "--format", "json", "--output", "{out}/report.json"],
    "inventory_table": ["inventory", "--format", "table"],
    "inventory_table_output": ["inventory", "--output", "{out}/report.json"],
    "status_table": ["status"],
    "status_json": ["status", "--format", "json"],
}


@pytest.mark.parametrize("command", list(COMMANDS))
def test_scan_touches_only_the_named_roots(capsys, monkeypatch, layout, command, isolated_home):
    before = {key: snapshot(layout[key]) for key in ("personal", "project", "added", "plugin")}
    base_before = snapshot(layout["base"])
    # Use the fixture value, never os.environ["HOME"]: monkeypatch.undo() below also undoes
    # the temporary HOME, and the real home must never be read (found in STEP 01-04).
    assert Path(os.environ["HOME"]) == isolated_home
    home_before = snapshot(isolated_home)
    words = [w.replace("{out}", str(layout["out"])) for w in COMMANDS[command]]
    calls: list[tuple[str, str]] = []
    _record(monkeypatch, calls)
    code = cli.main(
        [
            words[0],
            "--personal-root", str(layout["personal"]),
            "--project-root", str(layout["project"]),
            "--add-dir", str(layout["added"]),
            "--plugin-root", str(layout["plugin"]),
            *words[1:],
        ]
    )  # fmt: skip
    monkeypatch.undo()
    capsys.readouterr()
    assert code == 0
    created = set(snapshot(layout["base"])) - set(base_before)
    if "--output" in words:
        assert created == {"out/report.json"}
    else:
        assert created == set()  # nothing is saved anywhere
    assert snapshot(isolated_home) == home_before

    base = _variants(layout["base"])
    allowed_inside = [
        *_variants(layout["personal"]),
        *_variants(layout["project"] / ".claude" / "skills"),
        *_variants(layout["added"] / ".claude" / "skills"),
        *_variants(layout["plugin"]),
        *_variants(layout["out"]),
    ]
    # Looked up but never listed or opened: the named folders themselves on the way down,
    # and .claude/commands, which is only checked for existence.
    lookup_only = [
        *_variants(layout["project"] / ".claude" / "commands"),
        *_variants(layout["added"] / ".claude" / "commands"),
    ]
    named = [
        layout["personal"],
        layout["project"] / ".claude" / "skills",
        layout["added"] / ".claude" / "skills",
        layout["plugin"],
        layout["out"],
    ]
    ancestors = {v for folder in named for parent in folder.parents for v in _variants(parent)}

    touched = [(op, p) for op, p in calls if any(_inside(p, b) for b in base)]
    assert touched, "the recorder saw nothing; the test would prove nothing"
    problems = []
    for op, path in touched:
        if any(_inside(path, folder) for folder in allowed_inside):
            continue
        if op in LOOKUPS and (path in ancestors or path in lookup_only):
            continue
        problems.append((op, path))
    assert problems == []
    forbidden = [
        *_variants(layout["claude"] / "plugins"),
        *_variants(layout["claude"] / "settings.json"),
        *_variants(layout["project"] / "sub"),
    ]
    assert not [p for _, p in touched if any(_inside(p, f) for f in forbidden)]
    commands = _variants(layout["project"] / ".claude" / "commands" / "cmd.md")
    assert not [p for _, p in touched if p in commands]
    assert {key: snapshot(layout[key]) for key in before} == before


def test_snapshot_refuses_the_real_home_folder():
    # The guard raises before anything is listed or read.
    from tests.inventory_helpers import REAL_HOME

    for folder in (REAL_HOME, REAL_HOME.parent):
        with pytest.raises(AssertionError, match="real home"):
            snapshot(folder)
