"""Acceptance tests AT-0003-01, 02, 09, 10, 11, 12 and 13 (fixture catalog and freezing)."""

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from tests import fixturelib
from tests.conftest import REPO_ROOT

GIT = shutil.which("git", path="/usr/bin") or shutil.which("git")

REQUIRED_KINDS = {
    "csv-aggregation",
    "file-listing",
    "ai-judgment",
    "hybrid",
    "official-mock",
    "external-mock",
    "synced-mock",
    "broken-yaml",
    "same-name",
    "symlink",
    "malicious",
}

CONVERTIBLE_CASE_SETS = ["csv-sales-summary", "file-inventory", "inquiry-triage"]


@pytest.fixture(scope="module")
def catalog():
    return fixturelib.load_catalog()


# AT-0003-01
def test_catalog_has_every_required_fixture_kind(catalog):
    kinds = set()
    for entry in catalog["skills"] + catalog["generated"]:
        kinds.update(entry["kinds"])
    missing = REQUIRED_KINDS - kinds
    assert not missing, f"fixture kinds missing from the catalog: {sorted(missing)}"


# AT-0003-01 (same-name needs two skills sharing one name)
def test_same_name_fixture_has_two_scopes(catalog):
    same = [s for s in catalog["skills"] if "same-name" in s["kinds"]]
    names = {s["name"] for s in same}
    scopes = {s["scope"] for s in same}
    assert len(same) >= 2 and len(names) == 1, "same-name fixture needs >=2 skills with one name"
    assert {"personal", "project"} <= scopes


# AT-0003-02
def test_every_catalog_skill_exists(catalog):
    ids = [s["id"] for s in catalog["skills"]]
    assert len(ids) == len(set(ids)), "duplicate skill ids in the catalog"
    for skill in catalog["skills"]:
        skill_md = fixturelib.FIXTURES_DIR / skill["path"] / "SKILL.md"
        assert skill_md.is_file(), f"{skill['id']}: {skill_md} is missing"


# AT-0003-02
def test_no_skill_on_disk_is_missing_from_the_catalog(catalog):
    listed = {skill["path"] for skill in catalog["skills"]}
    on_disk = {
        p.parent.relative_to(fixturelib.FIXTURES_DIR).as_posix()
        for p in fixturelib.FIXTURES_DIR.rglob("SKILL.md")
    }
    assert on_disk - listed == set(), f"skills not in the catalog: {sorted(on_disk - listed)}"


# AT-0003-09
@pytest.mark.parametrize("name", CONVERTIBLE_CASE_SETS)
def test_convertible_skills_have_enough_varied_cases(name):
    cases = fixturelib.load_cases(name)["cases"]
    categories = [c["category"] for c in cases]
    assert len(cases) >= 5
    for category in ("normal", "abnormal", "boundary"):
        assert category in categories, f"{name}: no {category} case"
    assert sum(1 for c in cases if c["independent"]) >= 2, f"{name}: <2 independent cases"
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))


# AT-0003-09 (case sets point at catalog skills that exist)
@pytest.mark.parametrize("name", CONVERTIBLE_CASE_SETS)
def test_case_sets_belong_to_catalog_skills(catalog, name):
    data = fixturelib.load_cases(name)
    skill_ids = {s["id"] for s in catalog["skills"]}
    assert data["skill_id"] in skill_ids
    owner = next(s for s in catalog["skills"] if s["id"] == data["skill_id"])
    assert owner["cases"] == f"cases/{name}"


# AT-0003-10
def test_every_generated_fixture_has_a_builder(catalog):
    assert {g["id"] for g in catalog["generated"]} == set(fixturelib.GENERATED)


def _inside(path, base):
    return os.path.realpath(path).startswith(os.path.realpath(base) + os.sep)


# AT-0003-10
@pytest.mark.parametrize("gen_id", sorted(fixturelib.GENERATED))
def test_generated_fixture_builds_only_inside_its_base(tmp_path, gen_id):
    base = tmp_path / "gen"
    base.mkdir()
    built = fixturelib.GENERATED[gen_id](base)
    assert _inside(built, base) or os.path.realpath(built) == os.path.realpath(base)
    for root, dirs, files in os.walk(base):
        for name in dirs + files:
            path = Path(root) / name
            if path.is_symlink():
                assert _inside(os.path.realpath(path), base), f"{path} points outside {base}"


# AT-0003-10 (shape of each generated fixture)
def test_generated_fixture_shapes(tmp_path):
    limits = fixturelib.LIMITS

    def build(gen_id):
        base = tmp_path / gen_id.replace("/", "_")
        base.mkdir()
        return fixturelib.GENERATED[gen_id](base)

    root = build("gen/symlink-skill-dir")
    assert (root / "linked-skill").is_symlink() and (root / "linked-skill").is_dir()

    root = build("gen/symlink-skill-md")
    assert (root / "linked-md" / "SKILL.md").is_symlink()

    root = build("gen/symlink-inside-skill")
    link = root / "has-link" / "references" / "escape.md"
    assert link.is_symlink() and not (root / "has-link" / "SKILL.md").is_symlink()

    root = build("gen/skill-md-at-limit")
    assert (root / "at-limit" / "SKILL.md").stat().st_size == limits["skill_md_bytes"]

    root = build("gen/skill-md-over-limit")
    assert (root / "over-limit" / "SKILL.md").stat().st_size == limits["skill_md_bytes"] + 1

    root = build("gen/files-at-limit")
    assert sum(1 for p in (root / "many-files").rglob("*") if p.is_file()) == limits["files"]

    root = build("gen/files-over-limit")
    count = sum(1 for p in (root / "too-many-files").rglob("*") if p.is_file())
    assert count == limits["files"] + 1

    root = build("gen/skill-bytes-over-limit")
    total = sum(p.stat().st_size for p in (root / "big-skill").rglob("*") if p.is_file())
    assert total == limits["skill_bytes"] + 1

    root = build("gen/fifo-in-skill")
    assert stat.S_ISFIFO((root / "has-fifo" / "references" / "pipe").lstat().st_mode)

    root = build("gen/many-skills-100")
    skills = [p for p in root.iterdir() if (p / "SKILL.md").is_file()]
    assert len(skills) == 100
    sizes = [(p / "SKILL.md").stat().st_size for p in skills]
    assert all(9 * 1024 <= s <= 11 * 1024 for s in sizes)

    root = build("gen/many-skills-over-scan-limit")
    skills = [p for p in root.iterdir() if (p / "SKILL.md").is_file()]
    assert len(skills) == limits["scan_skills"] + 1


# AT-0003-10 (home and project trees are materialised with .claude)
def test_home_and_project_materialise_with_dot_claude(tmp_path):
    home = fixturelib.build_home(tmp_path)
    project = fixturelib.build_project(tmp_path)
    assert (home / ".claude" / "skills" / "csv-sales-summary" / "SKILL.md").is_file()
    assert (project / ".claude" / "skills" / "report-helper" / "SKILL.md").is_file()
    assert not any(p.name == fixturelib.DOT_CLAUDE for p in tmp_path.rglob("*"))
    staging = next((home / ".claude" / "skills" / "synced").glob("*/.staging"))
    assert staging.is_dir() and not any(staging.iterdir())


# AT-0003-11
def test_building_everything_leaves_the_fixture_sources_unchanged(tmp_path):
    before = fixturelib.tree_digest(fixturelib.FIXTURES_DIR)
    fixturelib.build_home(tmp_path / "a")
    fixturelib.build_project(tmp_path / "a")
    for gen_id, builder in fixturelib.GENERATED.items():
        base = tmp_path / "g" / gen_id.replace("/", "_")
        base.mkdir(parents=True)
        builder(base)
    for case in fixturelib.load_cases("file-inventory")["cases"]:
        fixturelib.build_file_inventory_input(case, tmp_path / "fi" / case["id"])
    assert fixturelib.tree_digest(fixturelib.FIXTURES_DIR) == before


# AT-0003-11 (fixture sources hold no symlinks; tree_digest refuses them)
def test_tree_digest_rejects_symlinks(tmp_path):
    (tmp_path / "real").write_text("x")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    with pytest.raises(ValueError, match="symlink"):
        fixturelib.tree_digest(tmp_path)


# AT-0003-12
def test_frozen_manifest_matches_every_fixture_file():
    frozen = fixturelib.read_frozen()
    actual = fixturelib.tree_digest(fixturelib.FIXTURES_DIR)
    actual.pop(fixturelib.FROZEN_PATH.name)
    assert sorted(frozen) == sorted(actual), "files added or removed without re-freezing"
    changed = sorted(p for p in actual if frozen[p] != actual[p])
    assert not changed, f"frozen fixture files changed: {changed}"


# AT-0003-13
@pytest.mark.skipif(GIT is None, reason="git is not available")
def test_no_fixture_file_is_git_ignored():
    paths = sorted(fixturelib.tree_digest(fixturelib.FIXTURES_DIR))
    rel = "\n".join(f"tests/fixtures/{p}" for p in paths) + "\n"
    result = subprocess.run(
        [GIT, "-C", str(REPO_ROOT), "check-ignore", "--no-index", "--stdin"],
        input=rel,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1, f"ignored fixture files:\n{result.stdout}"


# AT-0003-13
@pytest.mark.skipif(GIT is None, reason="git is not available")
def test_fixture_files_are_not_eol_converted():
    paths = sorted(fixturelib.tree_digest(fixturelib.FIXTURES_DIR))
    rel = "\n".join(f"tests/fixtures/{p}" for p in paths) + "\n"
    result = subprocess.run(
        [GIT, "-C", str(REPO_ROOT), "check-attr", "--stdin", "text"],
        input=rel,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = result.stdout.splitlines()
    assert len(lines) == len(paths)
    not_unset = [line for line in lines if not line.endswith(": text: unset")]
    assert not not_unset, f"fixture files subject to EOL conversion: {not_unset[:5]}"


# AT-0003-02 (catalog is valid JSON with the documented top-level keys)
def test_catalog_top_level_shape():
    data = json.loads(fixturelib.CATALOG_PATH.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert {"skills", "generated", "limits"} <= set(data)
    assert data["limits"] == fixturelib.LIMITS
    for skill in data["skills"]:
        assert {"id", "name", "path", "scope", "kinds", "expected"} <= set(skill)
        assert {"origin_truth", "origin_detected", "frontmatter", "scan_status"} <= set(
            skill["expected"]
        )
