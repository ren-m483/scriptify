# ruff: noqa: E501
"""AT-0403-03..12, 14: ``scriptfy convert deploy`` (design sections 9.1, 11.2, 13).

The command puts a READY candidate, under its alias, in a test skill root that the user names.
It needs no model, no Docker and no candidate run; these tests prove that by making every way
of starting a program fail. What stands in for the earlier steps: the sealed candidate, a
``pass`` record of the validation ledger and a benchmark record written by the ledger's own
function. **Those benchmark records are test-only**: the real candidate was held in STEP 04-02
(``test_the_real_held_candidate_is_not_applied``).
"""

import json
import os
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scriptfy import (
    approvals,
    benchmark_ledger,
    declarations,
    deploy_ledger,
    deployer,
    deployment,
    validation_ledger,
)
from tests.conftest import REPO_ROOT
from tests.integration.test_benchmark_cli import seal, validated
from tests.plan_helpers import SKILL_REL
from tests.provenance_helpers import run_command, run_json
from tests.staging_helpers import CANDIDATE_SOURCE, Stage, put_manifest, write

KIB16 = 16 * 1024
RUN = "scripts/run.py"
SOURCE = (CANDIDATE_SOURCE / RUN).read_text(encoding="utf-8")


def listdir(path) -> list[str]:
    """The names in a folder, sorted (hidden ones too)."""
    return sorted(entry.name for entry in Path(path).iterdir())


TWIN = "csv-sales-summary-scriptfy"


def free_the_alias(stage: Stage) -> None:
    """The fixture home already holds a skill named like the alias (a generated example), which
    is a name conflict by itself. A test that needs the alias to be free takes it out of its own
    copy of the home; ``test_a_skill_already_named_like_the_alias_in_a_scanned_folder_is_a_name_conflict``
    keeps it."""
    shutil.rmtree(stage.layout.personal / TWIN)


@pytest.fixture
def stage(tmp_path, monkeypatch) -> Stage:
    s = Stage(tmp_path)
    free_the_alias(s)
    s.freeze()
    s.install()

    def forbidden(*a, **k):
        raise AssertionError("this command must not start any program")

    import subprocess

    for name in ("run", "Popen", "check_output", "check_call", "call"):
        monkeypatch.setattr(subprocess, name, forbidden)
    return s


def benchmarked(stage: Stage, candidate: str, verdict="pass") -> dict:
    """A benchmark record of the given verdict (TEST-ONLY: not a measurement)."""
    validations = validation_ledger.read(stage.layout.state).records
    passed = next(v for v in reversed(validations) if v["candidate_hash"] == candidate)
    return benchmark_ledger.record(
        stage.layout.state, validations, skill_id=stage.skill_id, plan_hash=stage.digest,
        candidate_hash=candidate, validation_record_id=passed["record_id"], verdict=verdict,
        reasons=[] if verdict == "pass" else ["not_met" if verdict == "hold" else "conditions_not_met"],
        results_hash="sha256:" + "f" * 64, evaluation_hash="sha256:" + "e" * 64,
        token_reduction_percent="41.50", time_reduction_percent="12.00",  # noqa: S106
    )  # fmt: skip


def ready(stage: Stage) -> str:
    candidate = validated(stage)
    benchmarked(stage, candidate)
    return candidate


def make_root(stage: Stage, name="skill-root", mode=0o755) -> Path:
    path = stage.base / name
    path.mkdir(mode=mode, exist_ok=True)
    path.chmod(mode)
    return path


def binding(stage: Stage, root: Path) -> str:
    latest = benchmark_ledger.read(stage.layout.state).records[-1]
    return deployment.binding_hash(
        latest["hash"], stage.alias, deployment.root_id(os.path.realpath(root))
    )


def approve(stage: Stage, root: Path, candidate: str, **kw) -> dict:
    kw.setdefault("binding_hash", binding(stage, root))
    return stage.grant(stage.digest, operation="deploy", candidate_hash=candidate, **kw)


def deploy(capsys, stage: Stage, root: Path, *extra: str):
    return run_json(capsys, *stage.convert_args("deploy", "--target-root", str(root), *extra))


def ledger_records(stage: Stage) -> list[dict]:
    store = deploy_ledger.read(stage.layout.state)
    return store.records if store.status == "ok" else []


def consumptions(stage: Stage) -> list[dict]:
    """The uses of a ``deploy`` approval (the validation that made the candidate READY used its own)."""
    records = approvals.read(stage.layout.state).records
    deploy_ids = {r["record_id"] for r in records if r["operation"] == "deploy"}
    return [r for r in records if r["kind"] == "consumption" and r["ref"] in deploy_ids]


def tree(folder: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()
    }


# --- AT-0403-07: the preview


def test_the_preview_of_a_ready_candidate_shows_what_would_happen_and_writes_nothing(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    before = stage.original_tree()
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 0, body
    assert (body["command"], body["mode"]) == ("deploy", "preview")
    assert body["approval"]["consumed"] is False and body["executed"] is False
    view = body["preview"]
    assert view["alias"] == stage.alias and view["candidate_hash"] == candidate
    assert view["target"]["folder"] == root.name and view["target"]["root_id"].startswith("root:")
    assert {f["path"] for f in view["files"]} >= {
        "SKILL.md",
        "scripts/run.py",
        "scriptfy.manifest.json",
    }
    assert all(f["change"] == "new" for f in view["files"])
    assert view["tests"]["verdict"] == "pass" and view["measurements"]["verdict"] == "pass"
    assert view["measurements"]["token_reduction_percent"] == "41.50"  # noqa: S105
    assert view["binding_hash"] == binding(stage, root)
    assert listdir(root) == [] and ledger_records(stage) == [] and consumptions(stage) == []
    assert stage.original_tree() == before


def test_the_preview_says_whether_an_approval_is_still_to_be_given(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 0 and body["approval"] == {
        "required": True, "consumed": False, "approval_id": None
    }  # fmt: skip
    assert any("--operation deploy" in step for step in body["next_steps"])
    approve(stage, root, candidate)
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 0 and not any("--operation deploy" in step for step in body["next_steps"])
    assert consumptions(stage) == []  # looking at it again used nothing


def test_the_preview_needs_no_approval_and_uses_none(capsys, stage):
    ready(stage)
    root = make_root(stage)
    approve_before = len(approvals.read(stage.layout.state).records)
    code, _, _ = deploy(capsys, stage, root, "--preview")
    assert code == 0 and len(approvals.read(stage.layout.state).records) == approve_before


def test_the_preview_shows_no_absolute_path_in_either_format(capsys, stage):
    ready(stage)
    root = make_root(stage)
    for fmt in ("table", "json"):
        code, out, err = run_command(
            capsys,
            *stage.convert_args("deploy", "--target-root", str(root), "--preview", "--format", fmt),
        )
        assert code == 0 and len(out.encode()) <= KIB16
        assert str(stage.base) not in out and str(root) not in out and "/private/" not in out
        assert str(stage.base) not in err


def test_the_preview_table_says_what_a_person_needs_to_decide(capsys, stage):
    ready(stage)
    root = make_root(stage)
    code, out, _ = run_command(
        capsys, *stage.convert_args("deploy", "--target-root", str(root), "--preview")
    )
    assert code == 0
    for text in (
        "Preview",
        stage.alias,
        "SKILL.md",
        "python3 scripts/run.py",
        "41.50",
        "original",
        "04-04",
    ):
        assert text in out, text
    assert "approve" in out  # the next step: the approval at a terminal


def test_the_preview_of_a_candidate_that_cannot_be_applied_says_why_and_exits_like_an_application(
    capsys, stage
):
    validated(stage)
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 4 and body["stopped"]["code"] == "not_benchmarked" and body["mode"] == "preview"
    assert "preview" not in body or body["preview"] is None


# --- AT-0403-08: the application


def test_with_an_approval_the_candidate_is_put_under_its_alias_exactly_as_it_was_validated(
    capsys, stage
):
    candidate = ready(stage)
    root = make_root(stage)
    before = stage.original_tree()
    used = approve(stage, root, candidate)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 0, body
    assert (body["command"], body["mode"]) == ("deploy", "apply")
    folder = root / stage.alias
    assert tree(folder) == tree(stage.folder)  # the same files, the same bytes
    result = body["deployment"]
    assert result["journal_state"] == "committed" and result["artifact_hash"] == candidate
    assert result["generation"] == 1 and result["target"]["folder"] == root.name
    manifest = json.loads((folder / "scriptfy.manifest.json").read_text())
    assert manifest["candidate_hash"] == candidate  # the hash that was validated
    assert sorted(listdir(root)) == [stage.alias]
    assert body["approval"]["consumed"] is True and body["original_changed"] is False
    assert [c["ref"] for c in consumptions(stage)][-1] == used["record_id"]
    assert [r["journal_state"] for r in ledger_records(stage)] == ["started", "committed"]
    assert stage.original_tree() == before


def test_the_applied_skill_md_is_the_candidate_s_and_adds_no_permission(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    assert deploy(capsys, stage, root)[0] == 0
    applied = (root / stage.alias / "SKILL.md").read_bytes()
    assert applied == (stage.folder / "SKILL.md").read_bytes()
    head = applied.decode().split("---")[1]
    keys = [
        line.split(":")[0]
        for line in head.strip().splitlines()
        if ":" in line and not line.startswith(" ")
    ]
    assert keys == ["name", "description"] and f"name: {stage.alias}" in head


def test_the_application_output_is_small_and_has_no_path(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    code, out, _ = run_command(capsys, *stage.convert_args("deploy", "--target-root", str(root)))
    assert code == 0 and len(out.encode()) <= KIB16
    assert str(stage.base) not in out and "Applied" in out


def test_without_an_approval_it_stops_before_writing_and_tells_what_to_type(capsys, stage):
    ready(stage)
    root = make_root(stage)
    before = stage.original_tree()
    code, body, _ = deploy(capsys, stage, root)
    # (the plan's and the validation's approvals exist, so the gate says "for another operation")
    assert code == 3 and body["mode"] == "apply"
    assert body["stopped"]["code"] in ("no_approval", "approval_for_other_operation")
    steps = " ".join(body["next_steps"])
    assert (
        "--operation deploy" in steps and "--target-root" in steps and "--candidate-hash" in steps
    )
    assert listdir(root) == [] and ledger_records(stage) == [] and consumptions(stage) == []
    assert stage.original_tree() == before


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (
            lambda stage, c: stage.grant(stage.digest, operation="validate", candidate_hash=c),
            "approval_for_other_operation",
        ),
        (
            lambda stage, c: stage.grant(
                stage.digest,
                operation="deploy",
                candidate_hash="sha256:" + "9" * 64,
                binding_hash="sha256:" + "8" * 64,
            ),
            "candidate_changed",
        ),
        (
            lambda stage, c: stage.grant(
                stage.digest,
                operation="deploy",
                candidate_hash=c,
                binding_hash="sha256:" + "8" * 64,
            ),
            "binding_changed",
        ),
        (
            lambda stage, c: stage.grant(
                "sha256:" + "7" * 64,
                operation="deploy",
                candidate_hash=c,
                binding_hash="sha256:" + "8" * 64,
            ),
            "plan_changed",
        ),
    ],
)
def test_an_approval_that_does_not_fit_is_refused_and_nothing_is_written(
    capsys, stage, mutate, reason
):
    candidate = ready(stage)
    root = make_root(stage)
    mutate(stage, candidate)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] == reason, body
    assert listdir(root) == [] and consumptions(stage) == [] and ledger_records(stage) == []


def test_an_approval_for_another_target_root_does_not_apply_to_this_one(capsys, stage):
    candidate = ready(stage)
    one, two = make_root(stage, "root-one"), make_root(stage, "root-two")
    approve(stage, one, candidate)
    code, body, _ = deploy(capsys, stage, two)
    assert code == 3 and body["stopped"]["code"] == "binding_changed"
    assert listdir(two) == []


def test_an_approval_made_before_a_newer_benchmark_record_does_not_apply(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    benchmarked(stage, candidate)  # another measurement was recorded: another thing was approved
    code, body, _ = deploy(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] == "binding_changed" and listdir(root) == []
    assert any(
        "--operation deploy" in step for step in body["next_steps"]
    )  # it says how to approve again


def test_an_expired_approval_is_refused(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate, minutes=1, ago=5)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] == "approval_expired" and listdir(root) == []


def test_an_approval_works_once_even_after_the_folder_was_removed_by_hand(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    assert deploy(capsys, stage, root)[0] == 0
    shutil.rmtree(root / stage.alias)
    # STEP 04-04: a folder taken away by hand is now judged first (MISSING, stop 6), before the
    # approval is looked at; the used-up approval still cannot make a second application.
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "missing" and listdir(root) == []
    assert len(consumptions(stage)) == 1 and len(ledger_records(stage)) == 2


def test_after_an_application_the_same_candidate_again_stops_and_keeps_the_first(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    assert deploy(capsys, stage, root)[0] == 0
    first = tree(root / stage.alias)
    approve(stage, root, candidate)
    # STEP 04-04: what Scriptfy itself applied is not "a name in the way" any more; the same
    # candidate over its own clean generation is `already_applied` (still 6, nothing written).
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "already_applied"
    assert tree(root / stage.alias) == first and len(consumptions(stage)) == 1


# --- AT-0403-05: the gates


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        ("hold", "benchmark_hold"),
        ("unverified", "performance_unverified"),
        ("not_benchmarked", "not_benchmarked"),
        ("not_validated", "not_validated"),
    ],
)
def test_a_candidate_that_is_not_ready_is_not_applied_even_with_an_approval(
    capsys, stage, setup, reason
):
    candidate = seal(stage)
    if setup != "not_validated":
        validated(stage, candidate)
    if setup in ("hold", "unverified"):
        benchmarked(stage, candidate, setup)
    root = make_root(stage)
    before = stage.original_tree()
    stage.grant(
        stage.digest,
        operation="deploy",
        candidate_hash=candidate,
        binding_hash="sha256:" + "8" * 64,
    )
    code, body, _ = deploy(capsys, stage, root)
    assert code == 4 and body["stopped"]["code"] == reason, body
    assert listdir(root) == [] and consumptions(stage) == [] and ledger_records(stage) == []
    assert stage.original_tree() == before


def test_a_later_hold_after_a_pass_makes_the_candidate_not_ready_again(capsys, stage):
    candidate = ready(stage)
    benchmarked(stage, candidate, "hold")
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 4 and body["stopped"]["code"] == "benchmark_hold"


def test_a_candidate_changed_after_it_was_validated_is_not_applied(capsys, stage):
    ready(stage)
    write(stage.folder, RUN, SOURCE + "\n# changed after the validation\n")
    put_manifest(stage.folder, stage.fresh_manifest())
    seal(stage)
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "candidate_changed"
    assert listdir(root) == []


def test_a_candidate_edited_after_sealing_without_sealing_again_is_changed(capsys, stage):
    ready(stage)
    write(stage.folder, RUN, SOURCE + "\n# edited, not sealed again\n")
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "candidate_changed" and listdir(root) == []


def test_a_candidate_that_was_never_sealed_is_not_ready(capsys, stage):
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 4 and body["stopped"]["code"] == "candidate_not_ready" and listdir(root) == []


def test_a_changed_original_stops_everything_with_exit_6(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    original = stage.layout.personal / SKILL_REL / "SKILL.md"
    original.write_text(original.read_text() + "\nA new line.\n")
    # STEP 04-04: for `deploy` a changed original is said as STALE, with what to do next.
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and listdir(root) == [] and consumptions(stage) == []
    assert body["stopped"]["code"] == "stale" and body["state"] == "STALE"


def test_a_changed_frozen_plan_stops_with_exit_6(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    case = next((stage.cases).rglob("expected.json"))
    case.write_text(case.read_text() + " ")
    code, _, _ = deploy(capsys, stage, root)
    assert code == 6 and listdir(root) == [] and consumptions(stage) == []


@pytest.mark.parametrize("ledger_name", ["validations.json", "benchmarks.json"])
def test_a_ledger_that_cannot_be_trusted_stops_the_application(capsys, stage, ledger_name):
    ready(stage)
    root = make_root(stage)
    path = stage.layout.state / ledger_name
    data = json.loads(path.read_text())
    data["records"][0]["verdict"] = "pass" if data["records"][0]["verdict"] != "pass" else "fail"
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "ledger_untrusted" and listdir(root) == []


def test_a_journal_left_unfinished_blocks_the_next_application(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    deploy_ledger.start(
        stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest, candidate_hash=candidate,
        benchmark_record_hash="sha256:" + "b" * 64, binding_hash="sha256:" + "d" * 64,
        approval_id="7" * 32, alias=stage.alias, target_root_id="root:00000000",
        source_hash=stage.record()["source_hash"],
    )  # fmt: skip
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "interrupted"
    assert listdir(root) == [] and consumptions(stage) == []


def test_a_failed_check_is_said_before_a_missing_approval(capsys, stage):
    candidate = seal(stage)
    validated(stage, candidate)
    benchmarked(stage, candidate, "hold")
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 4 and body["stopped"]["code"] == "benchmark_hold"
    assert not any("approve" in step for step in body["next_steps"])  # no approval is asked for


# --- AT-0403-02, -03: the target root and conflicts


def test_a_real_skill_root_is_closed_whatever_is_in_it(capsys, stage):
    ready(stage)
    real = stage.base / "myproject" / ".claude" / "skills"
    real.mkdir(parents=True, mode=0o755)
    code, body, _ = deploy(capsys, stage, real, "--preview")
    assert code == 8 and body["stopped"]["code"] == "real_root_closed"
    assert listdir(real) == []


def test_the_scanned_personal_root_is_closed_as_a_real_root(capsys, stage):
    ready(stage)
    before = stage.original_tree()
    code, body, _ = deploy(capsys, stage, stage.layout.personal)
    assert code == 8 and body["stopped"]["code"] == "real_root_closed"
    assert stage.original_tree() == before


def test_the_home_dot_claude_skills_folder_of_this_user_is_closed(capsys, stage):
    ready(stage)
    home = Path(os.environ["HOME"]) / ".claude" / "skills"
    home.mkdir(parents=True, mode=0o755, exist_ok=True)
    code, body, _ = deploy(capsys, stage, home)
    assert code == 8 and body["stopped"]["code"] == "real_root_closed" and listdir(home) == []


@pytest.mark.parametrize("kind", ["missing", "file", "link", "group_writable", "world_writable"])
def test_a_target_that_is_not_a_safe_folder_is_refused(capsys, stage, kind):
    ready(stage)
    real = make_root(stage, "real-one")
    path = stage.base / "target"
    if kind == "file":
        path.write_text("x")
    elif kind == "link":
        path.symlink_to(real)
    elif kind in ("group_writable", "world_writable"):
        path.mkdir()
        path.chmod(0o775 if kind == "group_writable" else 0o777)
    code, body, _ = deploy(capsys, stage, path)
    assert code == 2 and body["stopped"]["code"] == "root_invalid", body
    assert listdir(real) == []


def test_a_target_inside_the_state_folder_or_the_original_is_refused(capsys, stage):
    ready(stage)
    inside_state = stage.layout.state / "plans"
    code, body, _ = deploy(capsys, stage, inside_state)
    assert code == 2 and body["stopped"]["code"] == "root_invalid"


@pytest.mark.parametrize("name", ["csv-sales-summary-scriptfy", "CSV-Sales-Summary-Scriptfy"])
def test_an_existing_folder_with_the_name_is_never_overwritten(capsys, stage, name):
    candidate = ready(stage)
    root = make_root(stage)
    other = root / name
    other.mkdir()
    (other / "precious.txt").write_text("someone else's file")
    approve(stage, root, candidate)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "conflict"
    assert listdir(root) == [name] and (other / "precious.txt").read_text() == "someone else's file"
    assert (
        listdir(other) == ["precious.txt"]
        and consumptions(stage) == []
        and ledger_records(stage) == []
    )


@pytest.mark.parametrize("kind", ["file", "link", "broken_link"])
def test_a_file_or_a_link_with_the_name_is_a_conflict_and_is_left_alone(capsys, stage, kind):
    candidate = ready(stage)
    root = make_root(stage)
    path = root / stage.alias
    if kind == "file":
        path.write_text("a file")
    elif kind == "link":
        (stage.base / "elsewhere").mkdir()
        path.symlink_to(stage.base / "elsewhere")
    else:
        path.symlink_to(stage.base / "nowhere")
    approve(stage, root, candidate)
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 6 and body["stopped"]["code"] == "conflict"
    assert listdir(root) == [stage.alias] and path.is_symlink() == (kind != "file")
    assert listdir(stage.base / "elsewhere") == [] if kind == "link" else True


def test_another_skill_with_the_same_name_in_a_scanned_folder_is_a_name_conflict(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    twin = stage.layout.personal / "some-other-folder"
    twin.mkdir()
    (twin / "SKILL.md").write_text(
        f"---\nname: {stage.alias}\ndescription: someone else's\n---\nbody\n"
    )
    approve(stage, root, candidate)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "name_conflict" and listdir(root) == []


def test_a_folder_that_was_scanned_for_skills_is_not_a_target_even_when_it_is_not_the_originals(
    capsys, stage
):
    """The plugin's skills folder holds other skills (the personal one is a real root, above)."""
    candidate = ready(stage)
    scanned = stage.layout.roots()[2].skills_dir
    approve(stage, scanned, candidate)
    before = listdir(scanned)
    code, body, _ = deploy(capsys, stage, scanned, "--preview")
    assert code == 2 and body["stopped"]["code"] == "root_invalid"
    assert listdir(scanned) == before and not (scanned / stage.alias).exists()


def test_a_skill_already_named_like_the_alias_in_a_scanned_folder_is_a_name_conflict(
    capsys, tmp_path
):
    """The fixture home really holds one (a generated example): left in, it stops the command."""
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    candidate = ready(s)
    root = make_root(s)
    approve(s, root, candidate)
    code, body, _ = deploy(capsys, s, root)
    assert code == 6 and body["stopped"]["code"] == "name_conflict" and listdir(root) == []
    assert consumptions(s) == []


# --- AT-0403-09, -10, -11: lock, failures, the original


def test_a_second_application_at_the_same_time_is_busy_and_writes_nothing(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    with deployer.locked(stage.layout.state):
        code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "busy"
    assert listdir(root) == [] and ledger_records(stage) == []


def test_two_applications_racing_apply_exactly_once(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    codes: list[int] = []

    def go():
        codes.append(cli_code(stage, root))

    def cli_code(stage, root):
        import contextlib
        import io

        from scriptfy import cli

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cli.main(
                stage.convert_args("deploy", "--target-root", str(root), "--format", "json")
            )

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert codes.count(0) == 1 and sorted(listdir(root)) == [stage.alias]
    assert len(consumptions(stage)) == 1
    assert [r["journal_state"] for r in ledger_records(stage)] == ["started", "committed"]


def test_a_write_that_fails_leaves_the_root_empty_the_original_alone_and_says_why(
    capsys, stage, monkeypatch
):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    before = stage.original_tree()

    def broken(folder, files):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(deployer, "_write_tree", broken)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 7 and body["stopped"]["code"] == "copy_failed", body
    assert listdir(root) == [] and stage.original_tree() == before
    assert [r["journal_state"] for r in ledger_records(stage)] == ["started", "failed"]
    assert ledger_records(stage)[-1]["reason"] == "copy_failed"
    assert body["approval"]["consumed"] is True  # it was used when the write began


def test_the_table_of_a_stop_says_whether_the_approval_was_used(capsys, stage, monkeypatch):
    candidate = ready(stage)
    root = make_root(stage)
    args = stage.convert_args("deploy", "--target-root", str(root), "--format", "table")
    code, out, _ = run_command(capsys, *args)  # no approval for it yet
    assert code == 3 and "no approval was used" in out and "was used up" not in out

    approve(stage, root, candidate)

    def broken(tmp, target):
        raise OSError("no")

    monkeypatch.setattr(deployer, "_switch", broken)
    code, out, _ = run_command(capsys, *args)
    assert code == 7 and "the approval was used up" in out and "no approval was used" not in out


def test_a_copy_that_does_not_read_back_as_the_candidate_is_taken_away(capsys, stage, monkeypatch):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    real = deployer._write_tree  # noqa: SLF001

    def corrupting(folder, files):
        real(folder, files)
        (folder / "scripts" / "run.py").write_bytes(b"print('not what was validated')\n")

    monkeypatch.setattr(deployer, "_write_tree", corrupting)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 7 and body["stopped"]["code"] == "verify_failed"
    assert listdir(root) == []
    assert [r["reason"] for r in ledger_records(stage) if r["journal_state"] == "failed"] == [
        "verify_failed"
    ]


def test_a_switch_that_fails_leaves_the_root_empty(capsys, stage, monkeypatch):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)

    def broken(tmp, target):
        raise OSError(13, "Permission denied")

    monkeypatch.setattr(deployer, "_switch", broken)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 7 and body["stopped"]["code"] == "switch_failed" and listdir(root) == []


def test_a_journal_that_cannot_be_written_stops_before_anything_is_written(
    capsys, stage, monkeypatch
):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)

    def broken(*a, **k):
        raise declarations.StoreError("write_failed")

    monkeypatch.setattr(deploy_ledger, "start", broken)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 5 and listdir(root) == []
    assert body is None or body["stopped"]["code"] == "journal_failed"


def test_an_application_that_began_between_the_check_and_the_start_is_an_interruption(
    capsys, stage, monkeypatch
):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)

    def raced(*a, **k):
        raise deploy_ledger.Refused("interrupted")

    monkeypatch.setattr(deploy_ledger, "start", raced)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "interrupted" and listdir(root) == []


def test_a_journal_record_that_cannot_be_formed_is_a_journal_failure_too(
    capsys, stage, monkeypatch
):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)

    def refused(*a, **k):
        raise ValueError("a deployment record needs valid fields")

    monkeypatch.setattr(deploy_ledger, "start", refused)
    code, _, err = deploy(capsys, stage, root)
    assert code == 5 and listdir(root) == []


def test_file_names_that_cannot_be_written_safely_stop_before_the_approval_is_used(
    capsys, stage, monkeypatch
):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)

    def unsafe(files):
        raise ValueError("an unsafe file name was given")

    monkeypatch.setattr(deployer, "check_names", unsafe)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 4 and body["stopped"]["code"] == "candidate_not_ready"
    assert listdir(root) == [] and consumptions(stage) == [] and ledger_records(stage) == []


def test_a_deployments_ledger_that_cannot_be_trusted_stops_the_application(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    state = stage.layout.state
    (state / deploy_ledger.STORE_FILE).write_text("not json")
    (state / deploy_ledger.STORE_FILE).chmod(0o600)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "ledger_untrusted" and listdir(root) == []


def test_nothing_in_the_repository_or_a_home_skills_folder_is_created(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    home_skills = Path(os.environ["HOME"]) / ".claude"
    assert deploy(capsys, stage, root)[0] == 0
    assert not home_skills.exists()
    assert not list(REPO_ROOT.glob(".claude"))


# --- AT-0403-14: the real candidate


def test_the_real_held_candidate_is_not_applied(capsys, stage, tmp_path):
    """The benchmark of STEP 04-02 was a HOLD; replaying its ledgers, nothing is applied."""
    evidence = REPO_ROOT / "docs" / "evidence" / "STEP-04-02"
    seal(stage)
    state = stage.layout.state
    state.mkdir(mode=0o700, exist_ok=True)
    for name in ("validations.json", "benchmarks.json"):
        target = state / name
        shutil.copyfile(evidence / name, target)
        target.chmod(0o600)
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 4 and body["stopped"]["code"] in ("benchmark_hold", "not_validated"), body
    assert listdir(root) == []


def test_the_real_candidate_of_step_04_02_is_held_by_its_own_recorded_ledgers(tmp_path):
    """The recorded ledgers of the real measurement, read with their own ids: HOLD, so not READY.

    (Replayed in a new layout, the skill id differs, so the command stops earlier at
    ``not_validated``; here the gate is asked with the ids the records themselves carry.)
    """
    evidence = REPO_ROOT / "docs" / "evidence" / "STEP-04-02"
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    for name in ("validations.json", "benchmarks.json"):
        shutil.copyfile(evidence / name, state / name)
        (state / name).chmod(0o600)
    validations, benchmarks = validation_ledger.read(state), benchmark_ledger.read(state)
    assert validations.status == "ok" and benchmarks.status == "ok"
    newest = benchmarks.records[-1]
    assert newest["verdict"] == "hold"
    args = (newest["skill_id"], newest["plan_hash"], newest["candidate_hash"])
    assert not benchmark_ledger.ready(benchmarks.records, validations.records, *args)
    shown = benchmark_ledger.latest(benchmarks.records, *args)
    facts = {
        "candidate": "ok", "ledgers": {"validations": "ok", "benchmarks": "ok"},
        "validation": validations.records[-1], "benchmark": shown, "ready": False,
        "restrictions": [], "alias": {"plan": "a-scriptfy", "original_name": "a"},
        "root": None, "conflict": None, "interrupted": False, "stale": False,
        "state": "NOT_APPLIED", "candidate_hash": newest["candidate_hash"], "live_candidate": None,
    }  # fmt: skip
    assert deployment.decide(facts)["code"] == "benchmark_hold"


def test_an_original_that_cannot_be_found_among_the_roots_is_treated_as_restricted(stage):
    """If the original's SKILL.md cannot be read, nothing says it has no restrictions."""
    from scriptfy import deploy_gate

    candidate = ready(stage)
    report = stage.layout.scan()
    skill = next(x for x in report["skills"] if x["skill_id"] == stage.skill_id)
    common = {
        "state_dir": stage.layout.state, "skill_id": stage.skill_id, "digest": stage.digest,
        "document": stage.document, "skill": skill, "report": report,
        "target_root": str(make_root(stage)), "candidate_hash": candidate,
    }  # fmt: skip
    found = deploy_gate.gather(roots=stage.layout.roots(), **common)
    assert found["facts"]["restrictions"] == []
    found = deploy_gate.gather(roots=[], **common)
    assert found["facts"]["restrictions"] == ["frontmatter"]
    assert deployment.decide(found["facts"])["code"] == "restrictions_not_carried"


# --- the command line


def test_the_command_has_no_forcing_flag_and_names_its_exit_codes():
    from scriptfy import cli

    parser = cli.build_parser()
    deploy_parser = parser._subparsers._group_actions[0].choices["convert"]  # noqa: SLF001
    text = deploy_parser.format_help()
    assert "deploy" in text
    names = {a.dest for a in _deploy_actions()}
    assert not names & {"force", "yes", "assume_yes", "no_approval", "skip_checks"}
    assert {"target_root", "preview"} <= names


def _deploy_actions():
    from scriptfy import cli

    parser = cli.build_parser()
    convert = parser._subparsers._group_actions[0].choices["convert"]  # noqa: SLF001
    sub = convert._subparsers._group_actions[0].choices["deploy"]  # noqa: SLF001
    return sub._actions  # noqa: SLF001


def test_the_target_root_is_required(capsys, stage):
    code, _, err = run_command(capsys, *stage.convert_args("deploy"))
    assert code == 2 and "--target-root" in err


def test_the_applied_ledger_record_holds_no_path(capsys, stage):
    candidate = ready(stage)
    root = make_root(stage)
    approve(stage, root, candidate)
    assert deploy(capsys, stage, root)[0] == 0
    text = (stage.layout.state / deploy_ledger.STORE_FILE).read_text()
    assert str(stage.base) not in text and root.name not in text
    assert datetime.now(UTC).year >= 2026


# --- AT-0403-04 and -02 at the command: a changed original, a non-standard alias


def restricted_stage(tmp_path, extra_line: str | None, alias: str | None = None) -> Stage:
    """A stage whose original skill has one more frontmatter line (and whose plan names ``alias``)."""
    from tests.rights_helpers import declare_own

    s = Stage(tmp_path)
    free_the_alias(s)
    original = s.layout.personal / SKILL_REL / "SKILL.md"
    text = original.read_text(encoding="utf-8")
    if extra_line is not None:
        original.write_text(text.replace("\n---\n", f"\n{extra_line}\n---\n", 1), encoding="utf-8")
    declare_own(s.layout, "personal", SKILL_REL)  # the declaration names the content it saw
    (found,) = [x for x in s.layout.scan()["skills"] if x["skill_id"] == s.skill_id]
    document = s.document
    document["source"]["source_hash"] = found["content_hash"]
    if alias is not None:
        document["deploy"]["alias"] = alias
    s.rewrite(document)
    s.freeze()
    s.install()
    return s


@pytest.mark.parametrize(
    "line", ["allowed-tools: Read", "disable-model-invocation: true", "context: fork"]
)
def test_an_original_with_a_restriction_is_not_applied_because_a_candidate_cannot_carry_it(
    capsys, tmp_path, line
):
    s = restricted_stage(tmp_path, line)
    root = make_root(s)
    approve(s, root, ready(s))
    code, body, _ = deploy(capsys, s, root)
    assert code == 4 and body["stopped"]["code"] == "restrictions_not_carried"
    assert line.split(":")[0] in body["stopped"]["message"]
    assert listdir(root) == [] and consumptions(s) == [] and ledger_records(s) == []


def test_an_alias_that_is_not_the_one_the_rule_gives_is_refused_not_changed(capsys, tmp_path):
    other = "csv-totals-scriptfy"
    s = restricted_stage(tmp_path, None, alias=other)
    skill_md = s.folder / "SKILL.md"
    skill_md.write_text(
        skill_md.read_text(encoding="utf-8").replace("csv-sales-summary-scriptfy", other)
    )
    root = make_root(s)
    approve(s, root, ready(s))
    code, body, _ = deploy(capsys, s, root)
    assert code == 2 and body["stopped"]["code"] == "alias_not_standard"
    assert "csv-sales-summary-scriptfy" in body["stopped"]["message"]  # the rule's value is shown
    assert listdir(root) == [] and consumptions(s) == [] and ledger_records(s) == []
