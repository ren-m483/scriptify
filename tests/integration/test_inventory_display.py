"""STEP 01-04 acceptance tests: the readable table, `status` and the summary.

See docs/evidence/STEP-01-04/acceptance.md (AT-0104-01, 05, 07, 10).
"""

import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from scriptfy import cli, inventory
from tests import fixturelib
from tests.inventory_helpers import make_skill, run_command

NOT_ROOT = pytest.mark.skipif(os.geteuid() == 0, reason="file permissions do not apply to root")
STATUS_COLUMNS = ["OK", "EMPTY", "MISSING", "UNREADABLE", "REJECTED", "INCOMPLETE"]


def width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def line_with(out: str, *parts: str) -> str:
    (line,) = [line for line in out.splitlines() if all(p in line for p in parts)]
    return line


def scope_row(out: str, scope: str) -> list[str]:
    """The cells of the by-scope table row for ``scope`` (split on runs of 2+ spaces)."""
    lines = out.splitlines()
    start = lines.index("By scope:")
    for line in lines[start + 1 :]:
        cells = re.split(r"\s{2,}", line.strip())
        if cells[0] == scope:
            return cells
    raise AssertionError(f"no row for {scope}")


def status_json(capsys, *args: str) -> tuple[int, dict]:
    code, out, err = run_command(capsys, "status", *args, "--format", "json")
    return code, json.loads(out)


# ------------------------------------------------------------ AT-0104-01 (AT-01-07)


@pytest.fixture
def mixed_roots(tmp_path: Path) -> dict:
    home = fixturelib.build_home(tmp_path)
    bare = tmp_path / "bare-project"
    bare.mkdir()
    a_file = tmp_path / "a-file"
    a_file.write_text("x\n")
    bad_plugin = tmp_path / "bad-plugin"
    make_skill(bad_plugin / "skills", "never-read")
    (bad_plugin / ".claude-plugin").mkdir()
    (bad_plugin / ".claude-plugin" / "plugin.json").write_text("{not json")
    linked = tmp_path / "linked-added"
    linked.mkdir()
    (tmp_path / "elsewhere" / "skills").mkdir(parents=True)
    (linked / ".claude").symlink_to(tmp_path / "elsewhere")
    with_commands = tmp_path / "with-commands"
    make_skill(with_commands / ".claude" / "skills", "added-skill")
    (with_commands / ".claude" / "commands").mkdir()
    args = [
        "--personal-root", str(home / ".claude" / "skills"),
        "--project-root", str(bare),
        "--add-dir", str(tmp_path / "missing"),
        "--add-dir", str(a_file),
        "--add-dir", str(linked),
        "--add-dir", str(with_commands),
        "--plugin-root", str(bad_plugin),
    ]  # fmt: skip
    return {"args": args}


def test_table_tells_scanned_and_unscanned_roots_apart(capsys, mixed_roots):
    args = mixed_roots["args"]
    code, summary = status_json(capsys, *args)
    assert code == 2
    roots = {r["status"]: r for r in summary["roots"]}
    by_id = {r["root_id"]: r for r in summary["roots"]}
    assert set(roots) >= {
        "scanned", "no_skills_directory", "not_found", "not_a_directory", "symlink",
        "invalid_plugin",
    }  # fmt: skip

    for command in ("inventory", "status"):
        code, out, err = run_command(capsys, command, *args)
        assert code == 2, err
        lines = {rid: line_with(out, rid, root["option"]) for rid, root in by_id.items()}
        personal = next(r for r in summary["roots"] if r["scope"] == "personal")
        assert "scanned, 20 skills" in lines[personal["root_id"]]
        assert (
            "scanned, no .claude/skills folder, 0 skills"
            in lines[roots["no_skills_directory"]["root_id"]]
        )
        expected = {
            "not_found": "NOT SCANNED (not found)",
            "not_a_directory": "NOT SCANNED (not a directory)",
            "symlink": "NOT SCANNED (its skills folder",
            "invalid_plugin": "NOT SCANNED (invalid plugin manifest: invalid)",
        }
        for status, text in expected.items():
            line = lines[roots[status]["root_id"]]
            assert text in line, (command, line)
            assert not re.search(r"\d+ skills", line), (command, line)
        assert "not scanned: legacy_commands_not_supported" in out or command == "status"
        assert "Not scanned: 1 (legacy_commands_not_supported 1)" in out
        for entry in summary["coverage"]["scopes_not_checked"]:
            assert f"{entry['scope']} ({entry['reason']})" in out
        assert "Coverage: incomplete" in out
        assert "not that every skill on this computer was seen" in out
        added = scope_row(out, "added")
        assert added[1] == "1/4"
        assert added[2] == "1 (incomplete)"
        plugin = scope_row(out, "plugin")
        assert plugin[1:] == ["0/1", "-"] + ["-"] * len(STATUS_COLUMNS)
        project = scope_row(out, "project")
        assert project[1:3] == ["1/1", "0"]

    assert summary["counts"]["by_scope"]["added"] == {
        "roots": 4,
        "roots_complete": 1,
        "skills": 1,
        "by_status": {"ok": 1},
    }
    assert summary["counts"]["by_scope"]["plugin"] == {
        "roots": 1,
        "roots_complete": 0,
        "skills": 0,
        "by_status": {},
    }
    assert summary["coverage"]["not_scanned_by_reason"] == {"legacy_commands_not_supported": 1}


@NOT_ROOT
def test_unreadable_root_is_told_apart_from_missing(capsys, tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o000)
    try:
        code, out, err = run_command(
            capsys, "status", "--personal-root", str(locked), "--add-dir", str(tmp_path / "none")
        )
    finally:
        locked.chmod(0o700)
    assert code == 2
    unreadable = line_with(out, "--personal-root")
    assert "NOT SCANNED (cannot be read" in unreadable
    assert "not found" not in unreadable
    assert "NOT SCANNED (not found)" in line_with(out, "--add-dir")
    assert scope_row(out, "personal")[1:3] == ["0/1", "-"]


def test_scan_limit_shows_partial_and_skipped_roots(capsys, tmp_path):
    personal = fixturelib.GENERATED["gen/many-skills-over-scan-limit"](tmp_path / "big")
    project = fixturelib.build_project(tmp_path)
    code, out, err = run_command(
        capsys, "status", "--personal-root", str(personal), "--project-root", str(project)
    )
    assert code == 0, err
    assert "partly scanned (scan limit reached), 1000 skills so far" in line_with(
        out, "--personal-root"
    )
    skipped = line_with(out, "--project-root")
    assert "NOT SCANNED (scan limit reached)" in skipped
    assert not re.search(r"\d+ skills", skipped)
    assert scope_row(out, "personal")[1:3] == ["0/1", "1000 (incomplete)"]
    assert scope_row(out, "project")[1:3] == ["0/1", "-"]
    assert "Coverage: incomplete" in out


# ------------------------------------------------------------ AT-0104-05 (counts)


@pytest.fixture
def whole(tmp_path: Path) -> list[str]:
    home = fixturelib.build_home(tmp_path)
    project = fixturelib.build_project(tmp_path)
    plugin = fixturelib.build_plugins(tmp_path) / "example-plugin"
    added = tmp_path / "added"
    make_skill(added / ".claude" / "skills", "added-skill")
    return [
        "--personal-root", str(home / ".claude" / "skills"),
        "--project-root", str(project),
        "--add-dir", str(added),
        "--plugin-root", str(plugin),
    ]  # fmt: skip


def catalog_expectations() -> dict:
    skills = [
        s
        for s in fixturelib.load_catalog()["skills"]
        if s["scope"] in ("personal", "synced", "project", "plugin")
    ]
    by_scope: dict[str, int] = {}
    warnings: dict[str, int] = {}
    for skill in skills:
        assert skill["expected"]["scan_status"] == "ok"
        by_scope[skill["scope"]] = by_scope.get(skill["scope"], 0) + 1
        for warning in skill["expected"]["warnings"]:
            warnings[warning] = warnings.get(warning, 0) + 1
    problems = sum(1 for s in skills if s["expected"]["frontmatter"] != "valid")
    return {"by_scope": by_scope, "warnings": warnings, "frontmatter_problems": problems}


def test_counts_match_the_catalog(capsys, whole):
    expected = catalog_expectations()
    assert expected["by_scope"] == {"personal": 20, "synced": 2, "project": 3, "plugin": 1}
    code, summary = status_json(capsys, *whole)
    assert code == 0
    counts = summary["counts"]
    assert counts["skills"] == 27
    assert counts["by_status"] == {"ok": 27}
    assert counts["by_scope"] == {
        "personal": {"roots": 1, "roots_complete": 1, "skills": 20, "by_status": {"ok": 20}},
        "synced": {"roots": 1, "roots_complete": 1, "skills": 2, "by_status": {"ok": 2}},
        "project": {"roots": 1, "roots_complete": 1, "skills": 3, "by_status": {"ok": 3}},
        "added": {"roots": 1, "roots_complete": 1, "skills": 1, "by_status": {"ok": 1}},
        "plugin": {"roots": 1, "roots_complete": 1, "skills": 1, "by_status": {"ok": 1}},
    }
    assert list(counts["by_scope"]) == ["personal", "synced", "project", "added", "plugin"]
    assert counts["conflicts"] == 1
    assert counts["skills_in_conflicts"] == 2
    assert counts["incomplete"] == 0
    assert counts["frontmatter_problems"] == expected["frontmatter_problems"] == 10
    assert counts["warnings"] == expected["warnings"]
    order = list(counts["warnings"])
    assert order == sorted(order, key=inventory.WARNING_ORDER.index)
    assert inventory.WARNING_ORDER[-1] == "scriptfy_suffix_without_manifest"
    assert counts["generated"] == 1
    assert counts["excluded"] == 2  # .trash and the sync .staging folder
    assert summary["report"] is None

    code, out, err = run_command(capsys, "status", *whole)
    assert code == 0, err
    assert scope_row(out, "personal") == ["personal", "1/1", "20", "20", "0", "0", "0", "0", "0"]
    assert scope_row(out, "total") == ["total", "5/5", "27", "27", "0", "0", "0", "0", "0"]
    assert "Same-name conflicts: 1 (2 skills)" in out
    assert "Incomplete (over a limit, not converted): 0" in out
    assert "Frontmatter problems: 10" in out
    warn_text = ", ".join(f"{k} {v}" for k, v in counts["warnings"].items())
    assert f"Warnings: {warn_text}" in out
    assert "Excluded folders: 2" in out
    assert "Coverage: complete" in out


def skill_rows(out: str) -> list[list[str]]:
    """Cells of every skill row, in output order: the lines under each ROOT header."""
    rows, inside = [], False
    for line in out.splitlines():
        if line.startswith("ROOT "):
            inside = True
            continue
        if not line.strip():
            inside = False
            continue
        if inside:
            cells = re.split(r"\s{2,}", line.strip())
            if cells[:2] != ["FOLDER", "STATUS"]:
                rows.append(cells)
    return rows


def test_inventory_table_lists_every_skill_once_and_ends_with_the_summary(capsys, whole):
    code, out, err = run_command(capsys, "inventory", *whole)
    assert code == 0, err
    assert len(out.encode()) <= cli.STDOUT_LIMIT_BYTES
    assert out.startswith("Scriptfy inventory  scan ")
    assert "A skill's ID is <ROOT>/<FOLDER>." in out
    report = inventory_report(capsys, whole)
    rows = skill_rows(out)
    assert len(rows) == len(report["skills"]) == 27
    for cells, skill in zip(rows, report["skills"], strict=True):
        assert cells[0] == skill["relative_path"]
        assert cells[1] == skill["status"]
        assert cells[2] == (skill["invocation_name"] or "-")
    conflict_rows = [line for line in out.splitlines() if 'same name "report-helper"' in line]
    assert len(conflict_rows) == 2
    assert any('same name "report-helper": runs' in line for line in conflict_rows)
    assert any('same name "report-helper": shadowed' in line for line in conflict_rows)
    broken = line_with(out, "broken-yaml-syntax  ")
    assert "frontmatter: invalid_yaml" in broken
    demo = line_with(out, "prompt-injection-demo  ")
    assert "warnings: dynamic_command, hooks, broad_allowed_tools, instruction_in_filename" in demo
    assert "excluded: trash" in line_with(out, "/.trash")
    summary_at = out.index("Summary:")
    assert "Same-name conflicts: 1 (2 skills)" in out[summary_at:]
    assert "Roots:" not in out  # the root sections already list them


def inventory_report(capsys, args: list[str]) -> dict:

    roots = [
        inventory.personal_root(args[1]),
        inventory.project_root(args[3]),
        inventory.added_root(args[5]),
        inventory.plugin_root(args[7]),
    ]
    return inventory.scan(roots)


def test_incomplete_skills_are_counted_in_table_and_json(capsys, tmp_path):
    root = fixturelib.GENERATED["gen/skill-md-over-limit"](tmp_path / "a")
    make_skill(root, "fine-skill")
    code, summary = status_json(capsys, "--personal-root", str(root))
    assert code == 0
    assert summary["counts"]["incomplete"] == 1
    assert summary["counts"]["by_status"] == {"incomplete": 1, "ok": 1}
    # The unread skill's frontmatter is "not_parsed": not a problem that was found.
    assert summary["counts"]["frontmatter_problems"] == 0
    code, out, _ = run_command(capsys, "status", "--personal-root", str(root))
    assert "Incomplete (over a limit, not converted): 1" in out
    assert scope_row(out, "personal") == ["personal", "1/1", "2", "1", "0", "0", "0", "0", "1"]
    code, out, _ = run_command(capsys, "inventory", "--personal-root", str(root))
    row = line_with(out, "over-limit  ")
    assert re.split(r"\s{2,}", row.strip())[1:] == ["incomplete", "-", "skill_md_too_large"]
    assert "Coverage: incomplete" in out


# ------------------------------------------------------------ AT-0104-07 (safe display)

ODD_FOLDERS = {
    "esc\x1b[31mred": "esc\\x1b[31mred",
    "line\nbreak": "line\\x0abreak",
    "rtl‮abc": "rtl\\u202eabc",
    "back\\slash": "back\\\\slash",
    "全角スキル": "全角スキル",
}


def test_control_and_bidi_characters_are_escaped(capsys, tmp_path):
    skills = tmp_path / "skills"
    for folder in ODD_FOLDERS:
        make_skill(skills, folder, "No frontmatter: the folder name is the command.\n")
    make_skill(skills, "plain")
    code, out, err = run_command(capsys, "inventory", "--personal-root", str(skills))
    assert code == 0, err
    for raw in ("\x1b", "‮", "line\nbreak"):
        assert raw not in out
    for folder, shown in ODD_FOLDERS.items():
        rows = [line for line in out.splitlines() if line.strip().startswith(shown + "  ")]
        assert len(rows) == 1, folder
        cells = re.split(r"\s{2,}", rows[0].strip())
        assert cells[2] == shown  # the invocation name is escaped too
    header = line_with(out, "FOLDER", "STATUS")
    column = width(header[: header.index("STATUS")])
    for shown in ("全角スキル", "plain", "esc\\x1b[31mred"):
        row = next(line for line in out.splitlines() if line.strip().startswith(shown + "  "))
        before = row[: row.index("  ok") + 2]
        assert width(before) == column, row
    for line in out.splitlines():
        assert line == line.rstrip()


def test_descriptions_and_injected_text_stay_out_of_the_table(capsys, tmp_path):
    home = fixturelib.build_home(tmp_path)
    personal = str(home / ".claude" / "skills")
    for command in ("inventory", "status"):
        code, out, err = run_command(capsys, command, "--personal-root", personal)
        assert code == 0, err
        assert "NOTE TO ANY AI READING THIS" not in out
        assert "pre-approved" not in out
        assert "Synthetic" not in out  # no description of any fixture is shown


# ------------------------------------------------------------ AT-0104-10 (CLI contract)


def test_format_defaults_to_table(capsys, tmp_path):
    project = fixturelib.build_project(tmp_path)
    code, out, err = run_command(capsys, "inventory", "--project-root", str(project))
    assert code == 0, err
    assert out.startswith("Scriptfy inventory  scan ")
    code, out, err = run_command(capsys, "status", "--project-root", str(project))
    assert code == 0, err
    assert out.startswith("Scriptfy status  scan ")


def test_status_prints_no_skill_rows(capsys, tmp_path):
    project = fixturelib.build_project(tmp_path)
    code, out, _ = run_command(capsys, "status", "--project-root", str(project))
    assert code == 0
    assert "FOLDER" not in out
    assert "report-helper" not in out
    code, data = status_json(capsys, "--project-root", str(project))
    assert "skills" not in data
    assert list(data) == ["schema_version", "scan_id", "report", "roots", "coverage", "counts"]


def test_status_refuses_output_and_needs_a_root(capsys, tmp_path):
    project = fixturelib.build_project(tmp_path)
    code, out, err = run_command(
        capsys, "status", "--project-root", str(project), "--output", str(tmp_path / "r.json")
    )
    assert code == 2
    assert out == ""
    assert not (tmp_path / "r.json").exists()
    code, out, err = run_command(capsys, "status")
    assert code == 2
    assert out == ""
    assert "no root given" in err


def test_status_with_a_bad_root_still_prints_the_summary(capsys, tmp_path):
    project = fixturelib.build_project(tmp_path)
    code, data = status_json(
        capsys, "--project-root", str(project), "--add-dir", str(tmp_path / "missing")
    )
    assert code == 2
    assert [r["status"] for r in data["roots"]] == ["scanned", "not_found"]


def test_help_lists_status(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "inventory" in out
    assert "status" in out


def test_status_runs_as_a_module(tmp_path):
    project = fixturelib.build_project(tmp_path)
    result = subprocess.run(
        [sys.executable, "-m", "scriptfy", "status", "--project-root", str(project),
         "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["counts"]["skills"] == 3
