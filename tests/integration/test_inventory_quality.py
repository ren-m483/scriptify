"""STEP 01-04 acceptance tests: bounded output, schemas, no skill bodies, time, determinism.

See docs/evidence/STEP-01-04/acceptance.md (AT-0104-03, 06, 08, 09).
"""

import json
import re
from pathlib import Path

import pytest

from scriptfy import cli, inventory
from tests import fixturelib, perf_inventory
from tests.inventory_helpers import make_skill, run_command
from tests.schema_check import errors as check

REPO = Path(__file__).resolve().parents[2]
REPORT_SCHEMA = json.loads((REPO / "schemas" / "inventory.schema.json").read_text())
SUMMARY_SCHEMA = json.loads((REPO / "schemas" / "inventory-summary.schema.json").read_text())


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


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "reports"
    folder.mkdir()
    return folder


# ------------------------------------------------------------ AT-0104-03 (AT-01-12)


def test_every_json_output_matches_its_schema(capsys, whole, out_dir):
    target = out_dir / "full.json"
    code, out, err = run_command(
        capsys, "inventory", *whole, "--format", "json", "--output", str(target)
    )
    assert code == 0, err
    report = json.loads(target.read_text())
    summary = json.loads(out)
    assert check(report, REPORT_SCHEMA) == []
    assert check(summary, SUMMARY_SCHEMA) == []
    assert summary["report"]["saved"] is True
    code, out, err = run_command(capsys, "status", *whole, "--format", "json")
    assert code == 0, err
    status = json.loads(out)
    assert check(status, SUMMARY_SCHEMA) == []
    assert status["report"] is None
    # The saved summary and the status summary agree apart from the scan and the file.
    for key in ("roots", "coverage", "counts"):
        assert summary[key] == status[key], key


def test_schemas_require_the_new_fields(capsys, whole):
    report = inventory.scan([inventory.personal_root(whole[1])])
    assert check(report, REPORT_SCHEMA) == []
    for field in ("generated", "conversion_exclusion"):
        broken = json.loads(json.dumps(report))
        del broken["skills"][0][field]
        assert check(broken, REPORT_SCHEMA) != [], field
    broken = json.loads(json.dumps(report))
    broken["skills"][0]["warnings"] = ["made_up_warning"]
    assert check(broken, REPORT_SCHEMA) != []
    code, out, _ = run_command(capsys, "status", *whole, "--format", "json")
    summary = json.loads(out)
    for path in (
        ("counts", "by_scope"),
        ("counts", "skills_in_conflicts"),
        ("counts", "incomplete"),
        ("counts", "frontmatter_problems"),
        ("counts", "warnings"),
        ("counts", "generated"),
        ("coverage", "not_scanned_by_reason"),
    ):
        broken = json.loads(json.dumps(summary))
        del broken[path[0]][path[1]]
        assert check(broken, SUMMARY_SCHEMA) != [], path
    broken = json.loads(json.dumps(summary))
    broken["counts"]["by_scope"]["personal"]["skills"] = -1
    assert check(broken, SUMMARY_SCHEMA) != []


def _fixtures(tmp_path: Path, whole: list[str]) -> dict[str, list[str]]:
    hundred = fixturelib.GENERATED["gen/many-skills-100"](tmp_path / "hundred")
    over = fixturelib.GENERATED["gen/many-skills-over-scan-limit"](tmp_path / "over")
    return {
        "whole": whole,
        "hundred": ["--personal-root", str(hundred)],
        "over": ["--personal-root", str(over)],
    }


# (fixture, command, format) -> expected exit code. 8 means "too large, nothing printed".
EXPECTED_CODES = {
    ("whole", "inventory", "json"): 8,
    ("whole", "inventory", "table"): 0,
    ("whole", "status", "json"): 0,
    ("whole", "status", "table"): 0,
    ("hundred", "inventory", "json"): 8,
    ("hundred", "inventory", "table"): 0,
    ("hundred", "status", "json"): 0,
    ("hundred", "status", "table"): 0,
    ("over", "inventory", "json"): 8,
    ("over", "inventory", "table"): 8,
    ("over", "status", "json"): 0,
    ("over", "status", "table"): 0,
}


def test_stdout_never_exceeds_16_kib(capsys, tmp_path, whole):
    fixtures = _fixtures(tmp_path, whole)
    for (name, command, fmt), expected in EXPECTED_CODES.items():
        code, out, err = run_command(capsys, command, *fixtures[name], "--format", fmt)
        assert code == expected, (name, command, fmt, err)
        assert len(out.encode("utf-8")) <= cli.STDOUT_LIMIT_BYTES, (name, command, fmt)
        if code == 8:
            assert out == ""
            assert "16 KiB" in err
            assert "--output" in err
    code, out, _ = run_command(capsys, "inventory", *fixtures["hundred"])
    assert sum(1 for line in out.splitlines() if line.startswith("  synthetic-")) == 100


def test_large_table_is_saved_with_output_and_a_summary_table_is_printed(capsys, tmp_path, out_dir):
    over = fixturelib.GENERATED["gen/many-skills-over-scan-limit"](tmp_path / "over")
    target = out_dir / "over.json"
    code, out, err = run_command(
        capsys, "inventory", "--personal-root", str(over), "--output", str(target)
    )
    assert code == 0, err
    raw = target.read_bytes()
    report = json.loads(raw)
    assert len(report["skills"]) == 1000
    assert out.startswith("Scriptfy inventory  scan ")
    assert len(out.encode()) <= cli.STDOUT_LIMIT_BYTES
    assert "tiny-0001" not in out  # a summary, not the skill rows
    import hashlib

    assert f"Report saved: {len(raw)} bytes, sha256 {hashlib.sha256(raw).hexdigest()}" in out
    assert str(target) not in out
    assert "partly scanned (scan limit reached), 1000 skills so far" in out


def test_summary_too_large_is_exit_8(capsys, monkeypatch, tmp_path):
    project = fixturelib.build_project(tmp_path)
    monkeypatch.setattr(cli, "STDOUT_LIMIT_BYTES", 100)
    for fmt in ("json", "table"):
        code, out, err = run_command(
            capsys, "status", "--project-root", str(project), "--format", fmt
        )
        assert code == 8, fmt
        assert out == ""
        assert "16 KiB" in err or "larger than" in err


# ------------------------------------------------------------ AT-0104-06 (no bodies)


def _body_lines() -> list[str]:
    """Distinctive body lines (after the frontmatter) of every SKILL.md in the fixtures."""
    lines = []
    for skill_md in sorted(fixturelib.FIXTURES_DIR.rglob("SKILL.md")):
        text = skill_md.read_text(encoding="utf-8", errors="replace")
        parts = re.split(r"^---\s*$", text, maxsplit=2, flags=re.MULTILINE)
        body = parts[2] if text.startswith("---") and len(parts) == 3 else text
        head = parts[1] if text.startswith("---") and len(parts) == 3 else ""
        for line in body.splitlines():
            line = line.strip()
            if len(line) >= 12 and line not in head:
                lines.append(line)
    assert len(lines) > 30, "the test would prove nothing"
    return lines


def _all_outputs(capsys, args: list[str], target: Path) -> dict[str, str]:
    outputs = {}
    for name, words in {
        "inventory_table": ("inventory", *args),
        "inventory_summary_json": ("inventory", *args, "--format", "json", "--output", str(target)),
        "status_table": ("status", *args),
        "status_json": ("status", *args, "--format", "json"),
    }.items():
        code, out, err = run_command(capsys, *words)
        assert code == 0, (name, err)
        outputs[name] = out + err
    outputs["saved_report"] = target.read_text(encoding="utf-8")
    return outputs


def _whole_args(base: Path, strip_bodies: bool) -> list[str]:
    home = fixturelib.build_home(base)
    project = fixturelib.build_project(base)
    plugin = fixturelib.build_plugins(base) / "example-plugin"
    added = base / "added"
    make_skill(added / ".claude" / "skills", "added-skill")
    if strip_bodies:  # the control: every SKILL.md keeps only its frontmatter
        for skill_md in base.rglob("SKILL.md"):
            text = skill_md.read_text(encoding="utf-8", errors="replace")
            parts = re.split(r"^---\s*$", text, maxsplit=2, flags=re.MULTILINE)
            head = f"---{parts[1]}---\n" if text.startswith("---") and len(parts) == 3 else ""
            skill_md.write_text(head, encoding="utf-8")
    return [
        "--personal-root", str(home / ".claude" / "skills"),
        "--project-root", str(project),
        "--add-dir", str(added),
        "--plugin-root", str(plugin),
    ]  # fmt: skip


def test_no_output_contains_a_skill_body(capsys, tmp_path):
    outputs = _all_outputs(capsys, _whole_args(tmp_path / "real", False), tmp_path / "real.json")
    # The same scan with every body removed (the frontmatter is kept). Text that is printed
    # even without the bodies (names, descriptions, '"status": "ok",' in the report's own
    # JSON) cannot come from a body. Nothing is taken from the output under test itself.
    control = _all_outputs(capsys, _whole_args(tmp_path / "ctrl", True), tmp_path / "ctrl.json")
    found, checked = [], 0
    for line in _body_lines():
        escaped = json.dumps(line, ensure_ascii=False)[1:-1]
        for name, text in outputs.items():
            if escaped in control[name] or line in control[name]:
                continue
            checked += 1
            if line in text or escaped in text:
                found.append((name, line))
    assert checked > 100, "the test would prove nothing"
    assert found == []


# ------------------------------------------------------------ AT-0104-08 (AT-15-01, N04)


def test_hundred_skills_meet_the_time_target(tmp_path):
    skills = fixturelib.GENERATED["gen/many-skills-100"](tmp_path / "fixture")
    out = tmp_path / "out"
    out.mkdir()
    result = perf_inventory.measure(skills, out)
    assert result["skills"] == 100
    assert result["by_status"] == {"ok": 100}
    assert len(result["runs_seconds"]) == 5
    assert result["median_seconds"] <= perf_inventory.TARGET_SECONDS, result


# ------------------------------------------------------------ AT-0104-09 (AT-15-02, N03)


def _roots(base: Path) -> list[inventory.Root]:
    home = fixturelib.build_home(base)
    project = fixturelib.build_project(base)
    plugin = fixturelib.build_plugins(base) / "example-plugin"
    return [
        inventory.personal_root(str(home / ".claude" / "skills")),
        inventory.project_root(str(project)),
        inventory.plugin_root(str(plugin)),
    ]


def test_same_fixture_same_place_gives_the_same_result(capsys, tmp_path):
    roots = _roots(tmp_path)
    first, second = inventory.scan(roots), inventory.scan(roots)
    assert first["scan_id"] != second["scan_id"]
    first.pop("scan_id")
    second.pop("scan_id")
    assert first == second
    args = ["--personal-root", str(roots[0].given), "--project-root", str(roots[1].given)]
    tables = [run_command(capsys, "inventory", *args)[1] for _ in range(2)]
    assert tables[0].splitlines()[1:] == tables[1].splitlines()[1:]
    assert tables[0].splitlines()[0] != tables[1].splitlines()[0]  # only the scan id differs


def test_same_fixture_elsewhere_differs_only_in_root_ids(tmp_path):
    first = inventory.scan(_roots(tmp_path / "a"))
    second = inventory.scan(_roots(tmp_path / "b"))
    ids_a = [r["root_id"] for r in first["roots"]]
    ids_b = [r["root_id"] for r in second["roots"]]
    assert len(ids_a) == len(ids_b) and set(ids_a).isdisjoint(ids_b)
    text = json.dumps({k: v for k, v in second.items() if k != "scan_id"})
    for old, new in zip(ids_b, ids_a, strict=True):
        text = text.replace(old, new)
    first.pop("scan_id")
    assert json.loads(text) == first
    hashes = lambda report: [s["content_hash"] for s in report["skills"]]  # noqa: E731
    assert hashes(first) == hashes(second)
