"""STEP 01-04 acceptance tests: skills that Scriptfy generated (AT-0104-02, AT-01-11).

See docs/evidence/STEP-01-04/acceptance.md. A skill with ``scriptfy.manifest.json``
directly in its folder is shown as generated and excluded from conversion, even when
the manifest is broken (the safe side). A name ending in ``-scriptfy`` alone only warns.
"""

import json
from pathlib import Path

from scriptfy import inventory
from tests import fixturelib
from tests.inventory_helpers import make_skill, run_command, skill_at

MANIFEST = "scriptfy.manifest.json"
GOOD = {"schema_version": 1, "generated_by": "scriptfy", "generated_name": "x-scriptfy"}


def scan_personal(root: Path) -> dict:
    return inventory.scan([inventory.personal_root(str(root))])


def test_fixture_derivative_is_generated_and_excluded(tmp_path):
    home = fixturelib.build_home(tmp_path)
    report = scan_personal(home / ".claude" / "skills")
    derivative = skill_at(report, "personal", "csv-sales-summary-scriptfy")
    assert derivative["status"] == "ok"
    assert derivative["generated"] == {"by": "scriptfy", "manifest_status": "ok"}
    assert derivative["conversion_exclusion"] == "generated"
    assert derivative["warnings"] == []  # catalog expectation is unchanged
    others = [s for s in report["skills"] if s["relative_path"] != "csv-sales-summary-scriptfy"]
    assert others
    for skill in others:
        assert skill["generated"] is None, skill["skill_id"]
        assert skill["conversion_exclusion"] is None, skill["skill_id"]
    # Nothing else from the manifest is copied into the report.
    text = json.dumps(report)
    for leaked in ("plan_hash", "candidate_hash", "source_id", "1111111111111111"):
        assert leaked not in text


def _with_manifest(skills: Path, folder: str, content: bytes, where: str = MANIFEST) -> Path:
    skill = make_skill(skills, folder)
    target = skill / where
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return skill


def test_manifest_variants(tmp_path):
    skills = tmp_path / "skills"
    _with_manifest(skills, "good", json.dumps(GOOD).encode())
    _with_manifest(skills, "not-json", b"{not json")
    _with_manifest(skills, "not-object", b'["generated_by", "scriptfy"]')
    _with_manifest(skills, "other-tool", json.dumps({"generated_by": "other"}).encode())
    _with_manifest(skills, "duplicate-key", b'{"generated_by": "scriptfy", "generated_by": "x"}')
    _with_manifest(skills, "bad-utf8", b'{"generated_by": "scriptfy\xff"}')
    big = json.dumps({"generated_by": "scriptfy", "pad": "x" * (1024 * 1024)}).encode()
    _with_manifest(skills, "too-large", big)
    _with_manifest(skills, "in-subfolder", json.dumps(GOOD).encode(), f"references/{MANIFEST}")
    _with_manifest(skills, "wrong-case", json.dumps(GOOD).encode(), "Scriptfy.Manifest.json")
    report = scan_personal(skills)

    expected = {
        "good": "ok",
        "not-json": "invalid",
        "not-object": "invalid",
        "other-tool": "invalid",
        "duplicate-key": "invalid",
        "bad-utf8": "invalid",
        "too-large": "too_large",
    }
    for folder, manifest_status in expected.items():
        skill = skill_at(report, "personal", folder)
        assert skill["status"] == "ok", folder
        assert skill["generated"] == {"by": "scriptfy", "manifest_status": manifest_status}, folder
        assert skill["conversion_exclusion"] == "generated", folder
    for folder in ("in-subfolder", "wrong-case"):
        skill = skill_at(report, "personal", folder)
        assert skill["generated"] is None, folder
        assert skill["conversion_exclusion"] is None, folder


def test_manifest_in_a_skill_over_a_limit_is_not_read_but_still_excluded(tmp_path):
    skills = tmp_path / "skills"
    skill = _with_manifest(skills, "big-derivative", json.dumps(GOOD).encode())
    body = b"---\nname: big-derivative\ndescription: d\n---\n" + b"x" * (256 * 1024)
    (skill / "SKILL.md").write_bytes(body)
    report = scan_personal(skills)
    result = skill_at(report, "personal", "big-derivative")
    assert result["status"] == "incomplete"
    assert result["generated"] == {"by": "scriptfy", "manifest_status": "not_read"}
    assert result["conversion_exclusion"] == "generated"


def test_skill_that_cannot_be_listed_is_not_judged(tmp_path):
    skills = tmp_path / "skills"
    skill = _with_manifest(skills, "has-link", json.dumps(GOOD).encode())
    (skill / "escape.md").symlink_to(tmp_path)
    report = scan_personal(skills)
    result = skill_at(report, "personal", "has-link")
    assert result["status"] == "rejected"
    assert result["generated"] is None
    assert result["conversion_exclusion"] is None


def test_scriptfy_suffix_without_manifest_only_warns(tmp_path):
    skills = tmp_path / "skills"
    make_skill(skills, "notes-scriptfy")  # folder and name end in -scriptfy
    make_skill(
        skills,
        "plain-folder",
        "---\nname: plain-folder\ndescription: d\n---\nBody.\n",
    )
    make_skill(skills, "renamed", "---\nname: tool-scriptfy\ndescription: d\n---\nBody.\n")
    _with_manifest(skills, "real-scriptfy", json.dumps(GOOD).encode())
    report = scan_personal(skills)
    warned = skill_at(report, "personal", "notes-scriptfy")
    assert warned["generated"] is None
    assert warned["conversion_exclusion"] is None
    assert warned["warnings"] == ["scriptfy_suffix_without_manifest"]
    # The name (frontmatter) ends in -scriptfy although the folder does not.
    renamed = skill_at(report, "personal", "renamed")
    assert "scriptfy_suffix_without_manifest" in renamed["warnings"]
    assert skill_at(report, "personal", "plain-folder")["warnings"] == []
    real = skill_at(report, "personal", "real-scriptfy")
    assert "scriptfy_suffix_without_manifest" not in real["warnings"]
    assert real["conversion_exclusion"] == "generated"


def test_generated_skill_shows_in_table_and_summary(capsys, tmp_path):
    home = fixturelib.build_home(tmp_path)
    personal = str(home / ".claude" / "skills")
    code, out, err = run_command(capsys, "inventory", "--personal-root", personal)
    assert code == 0, err
    (row,) = [
        line for line in out.splitlines() if line.lstrip().startswith("csv-sales-summary-scriptfy")
    ]
    assert "generated by Scriptfy, not converted" in row
    assert "(manifest:" not in row
    code, out, err = run_command(capsys, "status", "--personal-root", personal, "--format", "json")
    assert code == 0, err
    assert json.loads(out)["counts"]["generated"] == 1
    code, out, err = run_command(capsys, "status", "--personal-root", personal)
    assert code == 0, err
    assert "Generated by Scriptfy (excluded from conversion): 1" in out


def test_broken_manifest_is_named_in_the_table(capsys, tmp_path):
    skills = tmp_path / "skills"
    _with_manifest(skills, "broken-scriptfy", b"{oops")
    code, out, err = run_command(capsys, "inventory", "--personal-root", str(skills))
    assert code == 0, err
    (row,) = [line for line in out.splitlines() if line.lstrip().startswith("broken-scriptfy")]
    assert "generated by Scriptfy, not converted (manifest: invalid)" in row
