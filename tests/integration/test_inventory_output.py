"""STEP 01-03 acceptance tests: saving the full report with --output, and the schemas.

See docs/evidence/STEP-01-03/acceptance.md (AT-0103-09, AT-0103-10).
"""

import hashlib
import json
from pathlib import Path

import pytest

from scriptfy import cli
from tests import fixturelib
from tests.inventory_helpers import make_skill, run_inventory, run_inventory_saved, snapshot
from tests.schema_check import errors as check

REPO = Path(__file__).resolve().parents[2]
REPORT_SCHEMA = json.loads((REPO / "schemas" / "inventory.schema.json").read_text())
SUMMARY_SCHEMA = json.loads((REPO / "schemas" / "inventory-summary.schema.json").read_text())


@pytest.fixture
def roots(tmp_path: Path) -> list[str]:
    home = fixturelib.build_home(tmp_path)
    project = fixturelib.build_project(tmp_path)
    plugin = fixturelib.build_plugins(tmp_path) / "example-plugin"
    added = tmp_path / "added"
    make_skill(added / ".claude" / "skills", "report-helper")
    return [
        "--personal-root", str(home / ".claude" / "skills"),
        "--project-root", str(project),
        "--add-dir", str(added),
        "--plugin-root", str(plugin),
        "--format", "json",
    ]  # fmt: skip


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "reports"
    folder.mkdir()
    return folder


def test_whole_fixture_is_over_16_kib_and_needs_output(capsys, roots):
    code, data, out, err = run_inventory(capsys, *roots)
    assert code == 8
    assert out == ""
    assert "16 KiB" in err
    assert "--output" in err


def test_output_saves_the_full_report_and_prints_a_summary(capsys, roots, out_dir):
    target = out_dir / "inventory.json"
    code, report, summary, err = run_inventory_saved(capsys, target, *roots)
    assert code == 0, err
    raw = target.read_bytes()
    assert len(raw) > cli.STDOUT_LIMIT_BYTES
    assert target.stat().st_mode & 0o777 == 0o600
    assert list(out_dir.iterdir()) == [target]  # no temporary file is left behind
    assert check(report, REPORT_SCHEMA) == []
    assert check(summary, SUMMARY_SCHEMA) == []
    assert list(summary) == ["schema_version", "scan_id", "report", "roots", "coverage", "counts"]
    assert summary["scan_id"] == report["scan_id"]
    assert summary["report"] == {
        "saved": True,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    assert summary["roots"] == report["roots"]
    reasons: dict[str, int] = {}
    for entry in report["coverage"]["not_scanned"]:
        reasons[entry["reason"]] = reasons.get(entry["reason"], 0) + 1
    assert summary["coverage"] == {
        "status": report["coverage"]["status"],
        "not_scanned_count": len(report["coverage"]["not_scanned"]),
        "not_scanned_by_reason": dict(sorted(reasons.items())),
        "scopes_not_checked": report["coverage"]["scopes_not_checked"],
    }
    statuses: dict[str, int] = {}
    for skill in report["skills"]:
        statuses[skill["status"]] = statuses.get(skill["status"], 0) + 1
    # STEP 01-04 added more counts (AT-0104-11); the four checked here are unchanged.
    counts = summary["counts"]
    assert {key: counts[key] for key in ("skills", "by_status", "conflicts", "excluded")} == {
        "skills": len(report["skills"]),
        "by_status": dict(sorted(statuses.items())),
        "conflicts": len(report["conflicts"]),
        "excluded": len(report["excluded"]),
    }
    assert list(counts) == [
        "skills", "by_status", "by_scope", "conflicts", "skills_in_conflicts", "incomplete",
        "frontmatter_problems", "warnings", "generated", "excluded",
    ]  # fmt: skip
    assert len(report["skills"]) == 27  # 20 personal, 2 synced, 3 project, 1 added, 1 plugin
    stdout_text = json.dumps(summary, ensure_ascii=False)
    assert len(stdout_text.encode()) <= cli.STDOUT_LIMIT_BYTES
    assert str(target) not in stdout_text
    assert "inventory.json" not in stdout_text


def test_saved_report_matches_what_stdout_would_show(capsys, tmp_path, out_dir):
    project = fixturelib.build_project(tmp_path)
    args = ("--project-root", str(project), "--format", "json")
    code, printed, _, _ = run_inventory(capsys, *args)
    assert code == 0
    code, saved, _, _ = run_inventory_saved(capsys, out_dir / "r.json", *args)
    assert code == 0
    printed.pop("scan_id")
    saved.pop("scan_id")
    assert saved == printed


def test_output_keeps_exit_code_2_for_bad_roots(capsys, tmp_path, out_dir):
    project = fixturelib.build_project(tmp_path)
    code, report, summary, err = run_inventory_saved(
        capsys,
        out_dir / "r.json",
        "--project-root", str(project),
        "--add-dir", str(tmp_path / "missing"),
        "--format", "json",
    )  # fmt: skip
    assert code == 2
    assert [r["status"] for r in summary["roots"]] == ["scanned", "not_found"]
    assert report["roots"] == summary["roots"]


def test_existing_output_file_is_never_overwritten(capsys, tmp_path, out_dir):
    project = fixturelib.build_project(tmp_path)
    target = out_dir / "keep.json"
    target.write_text("precious\n")
    code, summary, out, err = run_inventory(
        capsys, "--project-root", str(project), "--format", "json", "--output", str(target)
    )
    assert code == 2
    assert summary is None
    assert out == ""
    assert target.read_text() == "precious\n"
    assert "already exists" in err
    assert list(out_dir.iterdir()) == [target]


def test_output_path_that_is_a_symlink_is_refused(capsys, tmp_path, out_dir):
    project = fixturelib.build_project(tmp_path)
    victim = tmp_path / "victim.txt"
    victim.write_text("unchanged\n")
    link = out_dir / "link.json"
    link.symlink_to(victim)
    dangling = out_dir / "dangling.json"
    dangling.symlink_to(tmp_path / "does-not-exist.json")
    for target in (link, dangling):
        code, _, _, err = run_inventory(
            capsys, "--project-root", str(project), "--format", "json", "--output", str(target)
        )
        assert code == 2
    assert victim.read_text() == "unchanged\n"
    assert not (tmp_path / "does-not-exist.json").exists()


def test_output_without_existing_parent_folder_is_refused(capsys, tmp_path):
    project = fixturelib.build_project(tmp_path)
    target = tmp_path / "no-such-folder" / "r.json"
    code, _, out, err = run_inventory(
        capsys, "--project-root", str(project), "--format", "json", "--output", str(target)
    )
    assert code == 2
    assert out == ""
    assert not target.parent.exists()


@pytest.mark.parametrize("where", ["personal", "project_skills", "plugin", "synced"])
def test_output_inside_a_scanned_root_is_refused_and_nothing_is_written(capsys, tmp_path, where):
    home = fixturelib.build_home(tmp_path)
    project = fixturelib.build_project(tmp_path)
    plugin = fixturelib.build_plugins(tmp_path) / "example-plugin"
    personal = home / ".claude" / "skills"
    folders = {
        "personal": personal / "csv-sales-summary",
        "project_skills": project / ".claude" / "skills",
        "plugin": plugin,
        "synced": personal / "synced" / fixturelib.SYNCED_BUCKET,
    }
    before = {name: snapshot(path) for name, path in folders.items()}
    code, _, out, err = run_inventory(
        capsys,
        "--personal-root", str(personal),
        "--project-root", str(project),
        "--plugin-root", str(plugin),
        "--format", "json",
        "--output", str(folders[where] / "report.json"),
    )  # fmt: skip
    assert code == 2
    assert out == ""
    assert "inside" in err
    assert {name: snapshot(path) for name, path in folders.items()} == before


def test_output_in_the_project_folder_outside_its_skills_is_allowed(capsys, tmp_path):
    project = fixturelib.build_project(tmp_path)
    target = project / "inventory.json"
    code, report, _, _ = run_inventory_saved(
        capsys, target, "--project-root", str(project), "--format", "json"
    )
    assert code == 0
    assert len(report["skills"]) == 3


def test_schema_rejects_reports_missing_new_fields(tmp_path):
    from scriptfy import inventory

    report = inventory.scan([inventory.project_root(str(fixturelib.build_project(tmp_path)))])
    assert check(report, REPORT_SCHEMA) == []
    broken = json.loads(json.dumps(report))
    del broken["conflicts"]
    assert check(broken, REPORT_SCHEMA) != []
    broken = json.loads(json.dumps(report))
    broken["skills"][0]["scope"] = "enterprise"
    assert check(broken, REPORT_SCHEMA) != []
    broken = json.loads(json.dumps(report))
    del broken["coverage"]["scopes_not_checked"]
    assert check(broken, REPORT_SCHEMA) != []
