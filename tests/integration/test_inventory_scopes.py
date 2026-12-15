"""STEP 01-03 acceptance tests: scopes, synced skills, plugins and name conflicts.

See docs/evidence/STEP-01-03/acceptance.md. Every fixture is copied to tmp_path first.
"""

import json
import shutil
from pathlib import Path

import pytest

from scriptfy import inventory
from tests import fixturelib
from tests.inventory_helpers import (
    conflict_named,
    make_skill,
    resolutions,
    root_of,
    run_inventory,
    run_inventory_saved,
    skill_at,
    snapshot,
)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return fixturelib.build_home(tmp_path)


@pytest.fixture
def personal(home: Path) -> Path:
    return home / ".claude" / "skills"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return fixturelib.build_project(tmp_path)


@pytest.fixture
def plugin(tmp_path: Path) -> Path:
    return fixturelib.build_plugins(tmp_path) / "example-plugin"


def bucket_of(personal: Path) -> Path:
    return personal / "synced" / fixturelib.SYNCED_BUCKET


def scan(*roots: inventory.Root) -> dict:
    return inventory.scan(list(roots))


def P(path: Path) -> inventory.Root:  # noqa: N802 - short names keep the tables readable
    return inventory.personal_root(str(path))


def J(path: Path) -> inventory.Root:  # noqa: N802
    return inventory.project_root(str(path))


def A(path: Path) -> inventory.Root:  # noqa: N802
    return inventory.added_root(str(path))


def G(path: Path) -> inventory.Root:  # noqa: N802
    return inventory.plugin_root(str(path))


# --- AT-0103-01 / AT-01-03: same name in personal and project


def test_personal_and_project_with_the_same_name_are_both_listed_and_reported(personal, project):
    report = scan(P(personal), J(project))
    mine = skill_at(report, "personal", "report-helper")
    theirs = skill_at(report, "project", "report-helper")
    assert mine["status"] == theirs["status"] == "ok"
    assert mine["skill_id"] != theirs["skill_id"]
    conflict = conflict_named(report, "report-helper")
    assert conflict["winner"] == mine["skill_id"]
    assert resolutions(conflict) == {mine["skill_id"]: "runs", theirs["skill_id"]: "shadowed"}
    assert [m["scope"] for m in conflict["members"]] == ["personal", "project"]
    assert mine["same_name_candidates"] == [theirs["skill_id"]]
    assert theirs["same_name_candidates"] == [mine["skill_id"]]
    assert mine["invocation_name"] == theirs["invocation_name"] == "report-helper"
    # Nothing else in the fixtures shares a name.
    assert [c["name"] for c in report["conflicts"]] == ["report-helper"]
    others = [s for s in report["skills"] if s["relative_path"] != "report-helper"]
    assert all(s["same_name_candidates"] == [] for s in others)


# --- AT-0103-02: precedence rules built in the test


def test_added_directory_loses_to_personal_and_runs_with_a_prefix(tmp_path):
    personal = tmp_path / "personal"
    make_skill(personal, "verify")
    cli = tmp_path / "cli"
    make_skill(cli / ".claude" / "skills", "verify")
    report = scan(P(personal), A(cli))
    conflict = conflict_named(report, "verify")
    mine = skill_at(report, "personal", "verify")["skill_id"]
    added = skill_at(report, "added", "verify")["skill_id"]
    assert conflict["winner"] == mine
    assert resolutions(conflict) == {mine: "runs", added: "prefixed"}


def test_project_beats_added_and_first_added_directory_beats_later_ones(tmp_path, project):
    make_skill(tmp_path / "cli" / ".claude" / "skills", "report-helper")
    make_skill(tmp_path / "web" / ".claude" / "skills", "report-helper")
    make_skill(tmp_path / "cli" / ".claude" / "skills", "lint")
    make_skill(tmp_path / "web" / ".claude" / "skills", "lint")
    report = scan(J(project), A(tmp_path / "cli"), A(tmp_path / "web"))
    proj = skill_at(report, "project", "report-helper")["skill_id"]
    cli_helper, web_helper = (
        s["skill_id"]
        for s in report["skills"]
        if s["scope"] == "added" and s["relative_path"] == "report-helper"
    )
    conflict = conflict_named(report, "report-helper")
    assert conflict["winner"] == proj
    assert resolutions(conflict) == {proj: "runs", cli_helper: "prefixed", web_helper: "prefixed"}
    cli_lint, web_lint = (
        s["skill_id"]
        for s in report["skills"]
        if s["scope"] == "added" and s["relative_path"] == "lint"
    )
    conflict = conflict_named(report, "lint")
    assert conflict["winner"] == cli_lint
    assert resolutions(conflict) == {cli_lint: "runs", web_lint: "prefixed"}


def test_added_directories_with_the_same_folder_name_make_the_prefix_unknown(tmp_path):
    first = tmp_path / "a" / "cli"
    second = tmp_path / "b" / "cli"
    make_skill(first / ".claude" / "skills", "verify")
    make_skill(second / ".claude" / "skills", "verify")
    report = scan(A(first), A(second))
    one, two = (s["skill_id"] for s in report["skills"])
    conflict = conflict_named(report, "verify")
    assert conflict["winner"] == one
    assert resolutions(conflict) == {one: "runs", two: "unknown"}


def test_synced_short_name_goes_to_the_personal_skill(personal):
    make_skill(personal, "mock-official-docs")
    report = scan(P(personal))
    mine = skill_at(report, "personal", "mock-official-docs")["skill_id"]
    synced = skill_at(report, "synced", "mock-official-docs")["skill_id"]
    conflict = conflict_named(report, "mock-official-docs")
    assert conflict["winner"] == mine
    assert resolutions(conflict) == {mine: "runs", synced: "full_name_only"}


def test_two_skills_in_one_root_claiming_one_name_are_unknown_not_picked(tmp_path):
    root = tmp_path / "personal"
    make_skill(root, "shared")
    make_skill(root, "alpha", "---\nname: shared\ndescription: Also shared.\n---\n")
    report = scan(P(root))
    alpha = skill_at(report, "personal", "alpha")
    shared = skill_at(report, "personal", "shared")
    assert alpha["invocation_name"] == "shared"
    conflict = conflict_named(report, "shared")
    assert conflict["winner"] is None
    assert resolutions(conflict) == {alpha["skill_id"]: "unknown", shared["skill_id"]: "unknown"}


def test_declared_name_and_folder_name_both_count(tmp_path, project):
    root = tmp_path / "personal"
    make_skill(root, "deploy-staging", "---\nname: report-helper\ndescription: D.\n---\n")
    report = scan(P(root), J(project))
    mine = skill_at(report, "personal", "deploy-staging")
    assert mine["invocation_name"] == "report-helper"
    conflict = conflict_named(report, "report-helper")
    proj = skill_at(report, "project", "report-helper")["skill_id"]
    assert conflict["winner"] == mine["skill_id"]
    assert resolutions(conflict) == {mine["skill_id"]: "runs", proj: "shadowed"}
    assert not [c for c in report["conflicts"] if c["name"] == "deploy-staging"]


def test_folder_name_alone_can_clash(tmp_path):
    """A skill whose name differs from its folder still answers to the folder name."""
    personal = tmp_path / "personal"
    make_skill(personal, "alpha", "---\nname: beta\ndescription: D.\n---\n")
    project = tmp_path / "project"
    make_skill(project / ".claude" / "skills", "alpha")
    report = scan(P(personal), J(project))
    mine = skill_at(report, "personal", "alpha")["skill_id"]
    theirs = skill_at(report, "project", "alpha")["skill_id"]
    conflict = conflict_named(report, "alpha")
    assert conflict["winner"] == mine
    assert resolutions(conflict) == {mine: "runs", theirs: "shadowed"}


def test_plugin_skills_never_clash_with_other_scopes_but_clash_with_the_same_plugin(
    tmp_path, plugin
):
    root = tmp_path / "personal"
    make_skill(root, "plugin-helper")
    copy = tmp_path / "copy" / "example-plugin"
    shutil.copytree(plugin, copy)
    report = scan(P(root), G(plugin), G(copy))
    names = [c["name"] for c in report["conflicts"]]
    assert names == ["example-plugin:plugin-helper"]
    conflict = report["conflicts"][0]
    assert conflict["winner"] is None
    assert set(resolutions(conflict).values()) == {"unknown"}
    assert skill_at(report, "personal", "plugin-helper")["same_name_candidates"] == []


def test_same_skill_in_two_synced_buckets_is_unknown(personal):
    other = personal / "synced" / "00000000-0000-4000-8000-000000000002"
    shutil.copytree(bucket_of(personal), other)
    report = scan(P(personal))
    conflict = conflict_named(report, "mock-official-docs")
    assert conflict["winner"] is None
    assert set(resolutions(conflict).values()) == {"unknown"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("---\nname: tool\ndescription: D.\n---\n", "tool"),
        ("No frontmatter at all.\n", "folder"),
        ("---\ndescription: D.\n---\n", "folder"),  # no name key: the folder name is used
        ("---\nname: [unclosed\n---\n", None),  # broken YAML: how Claude Code reads it is unknown
        ("---\nname: Bad Name\ndescription: D.\n---\n", None),  # an invalid name is not guessed
        ("---\nname: ''\ndescription: D.\n---\n", None),
    ],
)
def test_invocation_name_rules(tmp_path, text, expected):
    root = tmp_path / "personal"
    make_skill(root, "folder", text)
    (skill,) = scan(P(root))["skills"]
    assert skill["status"] == "ok"
    assert skill["invocation_name"] == expected


def test_skills_that_are_not_ok_have_no_invocation_name(tmp_path):
    root = tmp_path / "personal"
    (root / "no-skill-md").mkdir(parents=True)
    make_skill(root, "empty", "")
    report = scan(P(root))
    assert [s["invocation_name"] for s in report["skills"]] == [None, None]


# --- AT-0103-03 / AT-01-08: synced skills


def test_synced_bucket_is_recognised_read_only_with_manifest_source(personal):
    before = snapshot(personal)
    report = scan(P(personal))
    assert snapshot(personal) == before
    personal_root = root_of(report, "personal")
    bucket = root_of(report, "synced")
    assert [r["scope"] for r in report["roots"]] == ["personal", "synced"]
    assert bucket["parent_root_id"] == personal_root["root_id"]
    assert bucket["option"] == "--personal-root"
    assert bucket["root_id"].startswith("synced:")
    assert bucket["status"] == "scanned"
    assert bucket["skill_count"] == 2
    assert bucket["manifest_status"] == "ok"
    assert personal_root["skill_count"] == 20
    assert personal_root["parent_root_id"] is None
    synced = [s for s in report["skills"] if s["scope"] == "synced"]
    assert [s["relative_path"] for s in synced] == ["mock-example-skill", "mock-official-docs"]
    catalog = {s["name"]: s["expected"] for s in fixturelib.load_catalog()["skills"]}
    sources = {"mock-official-docs": "anthropic", "mock-example-skill": "anthropic-example"}
    # "(c) Example Official Vendor." has no year, so it is not read as a copyright line.
    holders = {"mock-official-docs": [], "mock-example-skill": ["Example Official Vendor"]}
    for skill in synced:
        rel = skill["relative_path"]
        assert skill["status"] == catalog[rel]["scan_status"]
        assert skill["frontmatter"]["status"] == catalog[rel]["frontmatter"]
        assert skill["warnings"] == catalog[rel]["warnings"]
        assert skill["invocation_name"] == f"anthropic-skills:{rel}"
        # STEP 02-01 adds the license file's copyright holders after the manifest source.
        assert skill["evidence"] == [
            {"kind": "synced_manifest", "source": sources[rel]},
            {"kind": "license_file", "file": "LICENSE.txt", "copyright_holders": holders[rel]},
        ]
        assert skill["root_id"] == bucket["root_id"]
        assert skill["content_hash"].startswith("sha256:")
        assert skill["files"] == ["LICENSE.txt", "SKILL.md"]
    assert {"root_id": bucket["root_id"], "relative_path": ".staging", "reason": "staging"} in (
        report["excluded"]
    )
    text = json.dumps(report)
    for hidden in (
        "skill_synthetic_",
        ".bucket-",
        ".last-complete-round",
        fixturelib.SYNCED_BUCKET,
    ):
        assert hidden not in text
    # The synced folder is no longer "not supported" and nothing in it is left unscanned.
    assert not [n for n in report["coverage"]["not_scanned"] if "synced" in str(n["relative_path"])]


def test_personal_skills_have_no_evidence_yet(personal):
    report = scan(P(personal))
    assert all(s["evidence"] == [] for s in report["skills"] if s["scope"] == "personal")
    assert report["not_collected"] == [
        "origin",
        "license_terms",
        "git_remote",
        "installed_plugin_metadata",
    ]


# --- AT-0103-04: synced edge cases


def _without_license(evidence: list[dict]) -> list[dict]:
    """The manifest evidence only: ``license_file`` entries come from the skill folder."""
    return [e for e in evidence if e["kind"] != "license_file"]


def _manifest(personal: Path) -> Path:
    return bucket_of(personal) / "manifest.json"


@pytest.mark.parametrize(
    ("content", "status"),
    [
        (None, "missing"),
        (b"{not json", "invalid"),
        (b'{"skills": [], "skills": []}', "invalid"),  # duplicate key
        (b'{"skills": "no list"}', "invalid"),
        (b"[]", "invalid"),
        (b"\xff\xfe", "invalid"),
    ],
)
def test_broken_or_missing_manifest_gives_no_evidence(personal, content, status):
    manifest = _manifest(personal)
    manifest.unlink()
    if content is not None:
        manifest.write_bytes(content)
    report = scan(P(personal))
    assert root_of(report, "synced")["manifest_status"] == status
    synced = [s for s in report["skills"] if s["scope"] == "synced"]
    assert len(synced) == 2
    assert all(s["status"] == "ok" for s in synced)
    assert all(_without_license(s["evidence"]) == [] for s in synced)


def test_ambiguous_or_untyped_manifest_entries_give_no_evidence(personal):
    manifest = _manifest(personal)
    data = json.loads(manifest.read_text())
    data["skills"].append(dict(data["skills"][0]))  # mock-official-docs twice
    data["skills"][1]["source"] = 7  # mock-example-skill: not a string
    manifest.write_text(json.dumps(data))
    report = scan(P(personal))
    assert root_of(report, "synced")["manifest_status"] == "ok"
    assert all(
        _without_license(s["evidence"]) == [] for s in report["skills"] if s["scope"] == "synced"
    )


def test_manifest_symlink_or_oversized_manifest_is_not_read(personal, tmp_path):
    manifest = _manifest(personal)
    outside = tmp_path / "outside.json"
    outside.write_text(manifest.read_text())
    manifest.unlink()
    manifest.symlink_to(outside)
    report = scan(P(personal))
    assert root_of(report, "synced")["manifest_status"] == "rejected"
    manifest.unlink()
    manifest.write_bytes(b" " * (1024 * 1024 + 1))
    report = scan(P(personal))
    assert root_of(report, "synced")["manifest_status"] == "too_large"


def test_synced_symlink_is_not_followed(tmp_path):
    root = tmp_path / "personal"
    root.mkdir()
    elsewhere = tmp_path / "elsewhere"
    make_skill(elsewhere / "bucket", "secret-skill")
    (root / "synced").symlink_to(elsewhere)
    report = scan(P(root))
    rid = root_of(report, "personal")["root_id"]
    assert report["skills"] == []
    assert [r["scope"] for r in report["roots"]] == ["personal"]
    assert {"root_id": rid, "relative_path": "synced", "reason": "symlink"} in report["coverage"][
        "not_scanned"
    ]
    assert "secret-skill" not in json.dumps(report)


def test_hidden_folders_links_and_files_inside_synced(tmp_path):
    root = tmp_path / "personal"
    synced = root / "Synced"  # the reserved name is matched in any capitalization
    make_skill(synced / "bucket-a", "one")
    (synced / ".bucket-a").write_text("")
    make_skill(synced / ".hidden", "two")
    (synced / "link").symlink_to(synced / "bucket-a")
    make_skill(synced / "bucket-a" / ".other", "three")
    report = scan(P(root))
    rid = root_of(report, "personal")["root_id"]
    bucket = root_of(report, "synced")
    assert [s["relative_path"] for s in report["skills"]] == ["one"]
    assert bucket["manifest_status"] == "missing"
    not_scanned = report["coverage"]["not_scanned"]
    assert {"root_id": rid, "relative_path": "Synced/.hidden", "reason": "hidden_directory"} in (
        not_scanned
    )
    assert {"root_id": rid, "relative_path": "Synced/link", "reason": "symlink"} in not_scanned
    assert {
        "root_id": bucket["root_id"],
        "relative_path": ".other",
        "reason": "hidden_directory",
    } in not_scanned
    assert report["coverage"]["status"] == "incomplete"


def test_synced_in_a_project_is_an_ordinary_skill(project):
    make_skill(project / ".claude" / "skills", "synced")
    report = scan(J(project))
    assert skill_at(report, "project", "synced")["invocation_name"] == "synced"
    assert [r["scope"] for r in report["roots"]] == ["project"]


# --- AT-0103-05 / AT-01-09: plugins


def test_plugin_root_skills_are_namespaced_and_read_only(plugin):
    before = snapshot(plugin)
    report = scan(G(plugin))
    assert snapshot(plugin) == before
    root = root_of(report, "plugin")
    assert root["status"] == "scanned"
    assert root["option"] == "--plugin-root"
    assert root["plugin_name"] == "example-plugin"
    assert root["manifest_status"] == "ok"
    assert root["skill_count"] == 1
    assert root["root_id"].startswith("plugin:")
    (skill,) = report["skills"]
    assert skill["scope"] == "plugin"
    assert skill["relative_path"] == "plugin-helper"
    assert skill["status"] == "ok"
    assert skill["invocation_name"] == "example-plugin:plugin-helper"
    expected = next(
        s["expected"] for s in fixturelib.load_catalog()["skills"] if s["name"] == "plugin-helper"
    )
    assert skill["frontmatter"]["status"] == expected["frontmatter"]
    assert skill["warnings"] == expected["warnings"]
    assert report["conflicts"] == []
    assert report["coverage"]["status"] == "complete"
    # STEP 02-01: the author is evidence of the origin and is reported as such. The rest of
    # the manifest (URL, version, license) is still not copied into the report.
    assert skill["evidence"] == [{"kind": "plugin_manifest", "author": "Example Vendor"}]
    for leaked in ("plugins.example.com", "1.2.3", "Apache-2.0"):
        assert leaked not in json.dumps(report)
    assert json.dumps(report).count("Example Vendor") == 1


def _plugin_json(plugin: Path) -> Path:
    return plugin / ".claude-plugin" / "plugin.json"


def test_plugin_without_manifest_takes_the_folder_name(plugin):
    shutil.rmtree(plugin / ".claude-plugin")
    report = scan(G(plugin))
    root = root_of(report, "plugin")
    assert (root["status"], root["manifest_status"], root["plugin_name"]) == (
        "scanned",
        "missing",
        "example-plugin",
    )
    assert report["skills"][0]["invocation_name"] == "example-plugin:plugin-helper"


@pytest.mark.parametrize(
    ("content", "manifest_status"),
    [
        (b"{broken", "invalid"),
        (b'{"name": "a", "name": "b"}', "invalid"),
        (b'{"version": "1"}', "invalid"),
        (b'{"name": ""}', "invalid"),
        (b'{"name": "has space"}', "invalid"),
        (b'{"name": "has:colon"}', "invalid"),
        (b'{"name": "a/b"}', "invalid"),
        (b'{"name": "at@sign"}', "invalid"),
        (b'{"name": "bidi\\u202eevil"}', "invalid"),
        (b'{"name": "ctrl\\u0007"}', "invalid"),
        (b'{"name": 5}', "invalid"),
        (b"[]", "invalid"),
    ],
)
def test_invalid_plugin_manifest_stops_the_plugin_without_reading_skills(
    plugin, content, manifest_status
):
    _plugin_json(plugin).write_bytes(content)
    report = scan(G(plugin))
    root = root_of(report, "plugin")
    assert (root["status"], root["manifest_status"]) == ("invalid_plugin", manifest_status)
    assert root["plugin_name"] is None
    assert root["skill_count"] is None
    assert report["skills"] == []
    assert report["coverage"]["status"] == "incomplete"
    assert inventory.unscanned_roots(report) == []  # not a mistake in how the root was given


def test_plugin_manifest_symlink_is_rejected(plugin, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text('{"name": "example-plugin"}')
    _plugin_json(plugin).unlink()
    _plugin_json(plugin).symlink_to(outside)
    root = root_of(scan(G(plugin)), "plugin")
    assert (root["status"], root["manifest_status"]) == ("invalid_plugin", "rejected")
    shutil.rmtree(plugin / ".claude-plugin")
    (plugin / ".claude-plugin").symlink_to(tmp_path)
    root = root_of(scan(G(plugin)), "plugin")
    assert (root["status"], root["manifest_status"]) == ("invalid_plugin", "rejected")


def test_custom_skill_paths_and_single_skill_plugins_are_recorded_as_unsupported(plugin):
    data = json.loads(_plugin_json(plugin).read_text())
    data["skills"] = "./extra"
    _plugin_json(plugin).write_text(json.dumps(data))
    report = scan(G(plugin))
    rid = root_of(report, "plugin")["root_id"]
    assert len(report["skills"]) == 1  # the default skills/ folder is still scanned
    assert {
        "root_id": rid,
        "relative_path": None,
        "reason": "custom_skill_paths_not_supported",
    } in report["coverage"]["not_scanned"]

    shutil.rmtree(plugin / "skills")
    del data["skills"]
    _plugin_json(plugin).write_text(json.dumps(data))
    (plugin / "SKILL.md").write_text("---\nname: example-plugin\ndescription: D.\n---\n")
    report = scan(G(plugin))
    root = root_of(report, "plugin")
    assert root["status"] == "no_skills_directory"
    assert {
        "root_id": root["root_id"],
        "relative_path": None,
        "reason": "single_skill_plugin_not_supported",
    } in report["coverage"]["not_scanned"]
    assert report["coverage"]["status"] == "incomplete"


def test_plugin_skills_folder_symlink_is_an_input_error(capsys, plugin, tmp_path):
    target = tmp_path / "elsewhere"
    shutil.move(plugin / "skills", target)
    (plugin / "skills").symlink_to(target)
    code, data, _, err = run_inventory(capsys, "--plugin-root", str(plugin), "--format", "json")
    assert code == 2
    assert data["roots"][0]["status"] == "symlink"
    assert data["skills"] == []
    assert "symbolic link" in err


# --- AT-0103-07: added directories and legacy commands


def test_added_directories_are_scanned_in_order(capsys, tmp_path):
    for name in ("first", "second"):
        make_skill(tmp_path / name / ".claude" / "skills", f"{name}-skill")
    code, data, _, _ = run_inventory(
        capsys,
        "--add-dir", str(tmp_path / "first"),
        "--add-dir", str(tmp_path / "second"),
        "--format", "json",
    )  # fmt: skip
    assert code == 0
    assert [(r["scope"], r["option"]) for r in data["roots"]] == [
        ("added", "--add-dir"),
        ("added", "--add-dir"),
    ]
    assert [s["relative_path"] for s in data["skills"]] == ["first-skill", "second-skill"]
    assert all(s["scope"] == "added" for s in data["skills"])


def test_missing_added_directory_is_exit_2(capsys, tmp_path):
    code, data, _, err = run_inventory(
        capsys, "--add-dir", str(tmp_path / "nope"), "--format", "json"
    )
    assert code == 2
    assert data["roots"][0]["status"] == "not_found"
    assert "--add-dir" in err


@pytest.mark.parametrize("factory", ["project", "added"])
def test_legacy_commands_folder_is_recorded_not_read(tmp_path, factory):
    base = tmp_path / "base"
    make_skill(base / ".claude" / "skills", "real-skill")
    commands = base / ".claude" / "commands"
    commands.mkdir()
    (commands / "deploy.md").write_text("canary-command-text\n")
    root = J(base) if factory == "project" else A(base)
    report = scan(root)
    rid = report["roots"][0]["root_id"]
    assert {
        "root_id": rid,
        "relative_path": None,
        "reason": "legacy_commands_not_supported",
    } in report["coverage"]["not_scanned"]
    assert "canary-command-text" not in json.dumps(report)
    assert "deploy" not in [c["name"] for c in report["conflicts"]]


# --- AT-0103-08: scopes not checked are named, never reported as absent


def test_scopes_not_checked_are_listed(personal, project, plugin):
    report = scan(P(personal))
    assert report["coverage"]["scopes_not_checked"] == [
        {"scope": "project", "reason": "not_requested"},
        {"scope": "added", "reason": "not_requested"},
        {"scope": "plugin", "reason": "not_requested"},
        {"scope": "enterprise", "reason": "path_unconfirmed"},
        {"scope": "project_parent_directories", "reason": "not_supported"},
        {"scope": "nested", "reason": "not_supported"},
        {"scope": "bundled", "reason": "not_listable"},
        {"scope": "mcp", "reason": "not_supported"},
        {"scope": "legacy_commands", "reason": "not_supported"},
    ]
    report = scan(J(project), A(project), G(plugin))
    assert report["coverage"]["scopes_not_checked"][:2] == [
        {"scope": "personal", "reason": "not_requested"},
        {"scope": "plugin", "reason": "only_named_plugin_roots"},
    ]
    assert len(report["coverage"]["scopes_not_checked"]) == 8


def test_scan_orders_roots_by_scope_whatever_order_they_come_in(tmp_path, personal, project):
    added = tmp_path / "added"
    make_skill(added / ".claude" / "skills", "added-skill")
    report = scan(A(added), J(project), P(personal))
    assert [r["scope"] for r in report["roots"]] == ["personal", "synced", "project", "added"]


def test_cli_roots_follow_the_documented_order(capsys, tmp_path, personal, project, plugin):
    added = tmp_path / "added"
    make_skill(added / ".claude" / "skills", "added-skill")
    output = tmp_path / "out" / "report.json"
    output.parent.mkdir()
    code, report, _, _ = run_inventory_saved(
        capsys,
        output,
        "--plugin-root", str(plugin),
        "--add-dir", str(added),
        "--project-root", str(project),
        "--personal-root", str(personal),
        "--format", "json",
    )  # fmt: skip
    assert code == 0
    assert [r["scope"] for r in report["roots"]] == [
        "personal",
        "synced",
        "project",
        "added",
        "plugin",
    ]
    scopes = [s["scope"] for s in report["skills"]]
    assert scopes == sorted(scopes, key=["personal", "synced", "project", "added", "plugin"].index)
    assert output.stat().st_mode & 0o777 == 0o600
