# ruff: noqa: E501, F811, F401
"""AT-0404-03..15: ``scriptfy rollback``, the update of ``convert deploy`` and the recovery.

What stands in for the earlier steps is the same as in ``test_deploy_cli``: a sealed candidate,
a ``pass`` record of the validation ledger and a benchmark record written by the ledger's own
function (TEST-ONLY: not a measurement). Nothing here starts a program (the ``stage`` fixture
makes every way of starting one fail). The original skill is checked unchanged where it matters.
"""

import json
import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from scriptfy import approvals, deploy_gate, deploy_ledger, deployer, deployment, inventory
from tests.integration.test_benchmark_cli import seal, validated
from tests.integration.test_deploy_cli import (
    RUN,
    SOURCE,
    approve,
    benchmarked,
    consumptions,
    deploy,
    ledger_records,
    listdir,
    make_root,
    ready,
    stage,
    tree,
)
from tests.plan_helpers import SKILL_REL
from tests.provenance_helpers import run_command, run_json
from tests.staging_helpers import Stage, put_manifest, write

KIB16 = 16 * 1024
# With other approvals of the skill in the ledger (the deploy one) the gate says so.
NOT_APPROVED = ("no_approval", "approval_for_other_operation")


# --- what stands in for the earlier steps


def next_candidate(stage: Stage, marker: str) -> str:
    """Change the staged candidate, seal it, validate it and measure it: a second READY one."""
    write(stage.folder, RUN, SOURCE + f"\n# {marker}\n")
    put_manifest(stage.folder, stage.fresh_manifest())
    candidate = validated(stage)
    benchmarked(stage, candidate)
    return candidate


def applied(capsys, stage: Stage, root: Path, *, candidate: str | None = None) -> dict:
    """Approve and apply the current READY candidate; the committed record."""
    candidate = candidate or ready(stage)
    approve(stage, root, candidate)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 0, body
    return body["deployment"]


def two_generations(capsys, stage: Stage, root: Path) -> tuple[str, str]:
    first = ready(stage)
    applied(capsys, stage, root, candidate=first)
    second = next_candidate(stage, "second")
    applied(capsys, stage, root, candidate=second)
    return first, second


def rollback(capsys, stage: Stage, root: Path, *extra: str):
    return run_json(
        capsys, "rollback", stage.skill_id, "--target-root", str(root), *stage.layout.args(),
        "--state-dir", str(stage.layout.state), *extra,
    )  # fmt: skip


def facts(stage: Stage, root: Path, alias: str | None = None) -> dict:
    """What the gate sees now (the helper that the tests use to give an approval of it)."""
    roots = stage.layout.roots()
    original = stage.layout.personal / SKILL_REL
    return deploy_gate.gather_rollback(
        state_dir=stage.layout.state, skill_id=stage.skill_id,
        original_hash=stage.record()["source_hash"], original_dirs=[str(original)],
        scanned_dirs=[str(r.skills_dir) for r in roots], target_root=str(root), alias=alias,
    )  # fmt: skip


def approve_rollback(stage: Stage, root: Path, **kw) -> dict:
    found = facts(stage, root)
    return stage.grant(
        found["approval"]["plan_hash"], operation="rollback",
        candidate_hash=found["approval"]["candidate_hash"], binding_hash=found["binding"], **kw,
    )  # fmt: skip


def rollback_uses(stage: Stage) -> list[dict]:
    records = approvals.read(stage.layout.state).records
    ids = {r["record_id"] for r in records if r["operation"] == "rollback"}
    return [r for r in records if r["kind"] == "consumption" and r["ref"] in ids]


def disk(stage: Stage, root: Path) -> dict:
    """Everything a rollback may change or must not: the folder, the original, the journal."""
    return {
        "root": tree(root) if root.exists() else None,
        "original": stage.original_tree(),
        "journal": len(ledger_records(stage)),
    }


# --- AT-0404-05: the first application is taken away again


def test_the_preview_of_a_rollback_says_what_would_happen_and_writes_nothing(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    before = disk(stage, root)
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0, body
    assert (body["command"], body["mode"]) == ("rollback", "preview")
    assert body["state"] == {"state": "DEPLOYED", "stale": False}
    assert (
        body["action"] == "remove"
        and body["generation"] == 1
        and body["previous_generation"] is None
    )
    assert body["approval"] == {"required": True, "consumed": False, "approval_id": None}
    assert body["executed"] is False and body["original_changed"] is False
    assert disk(stage, root) == before and rollback_uses(stage) == []
    assert any("--operation rollback" in step for step in body["next_steps"])


def test_a_rollback_needs_an_approval_and_refuses_without_one(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    before = disk(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] in NOT_APPROVED, body
    assert disk(stage, root) == before and rollback_uses(stage) == []


def test_the_first_application_is_removed_and_the_original_is_not_touched(capsys, stage):
    root = make_root(stage)
    first = applied(capsys, stage, root)
    original = stage.original_tree()
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert listdir(root) == [] and stage.original_tree() == original
    done = body["rollback"]
    assert done["journal_state"] == "committed" and done["generation"] == 1
    assert done["artifact_hash"] is None and body["approval"]["consumed"] is True
    ended = ledger_records(stage)[-1]
    assert ended["action"] == "rollback" and ended["journal_state"] == "committed"
    assert ended["deployment_id"] != first["deployment_id"]
    assert len(rollback_uses(stage)) == 1
    assert (
        body["original_changed"] is False
        and body["executed"] is False
        and body["host_execution"] is False
    )


def test_running_it_again_does_not_do_it_twice(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    approve_rollback(stage, root)
    assert rollback(capsys, stage, root)[0] == 0
    journal, uses = len(ledger_records(stage)), len(rollback_uses(stage))
    code, body, _ = rollback(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "nothing_to_roll_back", body
    assert len(ledger_records(stage)) == journal and len(rollback_uses(stage)) == uses
    assert listdir(root) == []


def test_an_approval_is_used_once_and_cannot_remove_a_later_application(capsys, stage):
    root = make_root(stage)
    first = ready(stage)
    applied(capsys, stage, root, candidate=first)
    approve_rollback(stage, root)
    assert rollback(capsys, stage, root)[0] == 0
    applied(capsys, stage, root, candidate=first)  # applied anew (a new approval of its own)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] in (
        *NOT_APPROVED,
        "approval_used",
        "binding_changed",
    ), body
    assert "SKILL.md" in listdir(root / stage.alias)  # the second application is still there


@pytest.mark.parametrize("operation", ["rollback", "deploy"])
def test_an_approval_that_is_used_up_at_the_last_moment_changes_nothing(
    capsys, stage, monkeypatch, operation
):
    from scriptfy import policy

    root = make_root(stage)
    first = ready(stage)
    applied(capsys, stage, root, candidate=first)
    before = disk(stage, root)
    if operation == "rollback":
        approve_rollback(stage, root)
    else:
        second = next_candidate(stage, "second")
        approve(stage, root, second)
        before = disk(stage, root)

    def lost(*args, **kw):  # someone else used the approval between the check and the use
        return {"allowed": True, "reason": None, "approval_id": "a" * 32, "consumed": False}

    monkeypatch.setattr(policy, "consume", lost)
    code, body, _ = (
        rollback(capsys, stage, root) if operation == "rollback" else deploy(capsys, stage, root)
    )
    assert code == 3 and body["stopped"]["code"] == "approval_used", body
    assert disk(stage, root) == before  # nothing written, nothing journalled


# --- AT-0404-06: the second generation goes back to the first


def test_an_update_goes_back_to_the_previous_verified_generation(capsys, stage):
    root = make_root(stage)
    first, second = two_generations(capsys, stage, root)
    assert deploy_gate.tree_hash(root / stage.alias) == second
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["action"] == "restore"
    assert body["generation"] == 2 and body["previous_generation"] == 1
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert deploy_gate.tree_hash(root / stage.alias) == first
    assert body["rollback"]["artifact_hash"] == first
    assert [r["journal_state"] for r in ledger_records(stage)[-2:]] == ["started", "committed"]
    assert sorted(p.name for p in root.iterdir()) == [stage.alias]  # no temporary folder is left


def test_after_a_rollback_the_generation_in_place_is_the_first_one_and_can_be_rolled_back_too(
    capsys, stage
):
    root = make_root(stage)
    first, _ = two_generations(capsys, stage, root)
    approve_rollback(stage, root)
    assert rollback(capsys, stage, root)[0] == 0
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["generation"] == 1 and body["action"] == "remove"
    approve_rollback(stage, root)
    assert rollback(capsys, stage, root)[0] == 0 and listdir(root) == []


def test_a_damaged_stored_generation_stops_the_restore_and_nothing_changes(capsys, stage):
    root = make_root(stage)
    two_generations(capsys, stage, root)
    first = ledger_records(stage)[0]
    stored = stage.layout.state / deployer.GENERATIONS / first["deployment_id"] / "SKILL.md"
    stored.write_bytes(b"damaged")
    approve_rollback(stage, root)
    before = disk(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "archive_missing", body
    assert disk(stage, root) == before and rollback_uses(stage) == []


# --- AT-0404-07: hand edits are shown and are not deleted without an approval


def test_a_hand_edit_is_shown_with_its_differences_and_where_it_would_be_saved(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    (root / stage.alias / "SKILL.md").write_bytes(b"my own words")
    (root / stage.alias / "notes.txt").write_text("a note")
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0, body
    assert body["state"] == {"state": "EDITED", "stale": False}
    changes = {e["path"]: e["change"] for e in body["diff"]["entries"]}
    assert changes == {"SKILL.md": "modified", "notes.txt": "added"}
    assert body["quarantine"].startswith("edited-")
    assert "my own words" not in json.dumps(body) and "a note" not in json.dumps(body)
    assert (root / stage.alias / "notes.txt").read_text() == "a note"


def test_an_edited_folder_is_not_removed_without_an_approval(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    (root / stage.alias / "notes.txt").write_text("a note")
    before = disk(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] in NOT_APPROVED
    assert disk(stage, root) == before and not (stage.layout.state / deployer.QUARANTINE).exists()


def test_with_an_approval_of_that_state_the_edits_are_saved_aside_and_then_the_folder_goes(
    capsys, stage
):
    root = make_root(stage)
    applied(capsys, stage, root)
    (root / stage.alias / "SKILL.md").write_bytes(b"my own words")
    (root / stage.alias / "notes.txt").write_text("a note")
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert listdir(root) == []
    kept = stage.layout.state / deployer.QUARANTINE / body["quarantine"]
    assert (kept / "SKILL.md").read_bytes() == b"my own words"
    assert (kept / "notes.txt").read_text() == "a note"
    assert (
        kept.stat().st_mode & 0o777 == 0o700
        and (kept / "notes.txt").stat().st_mode & 0o777 == 0o600
    )
    assert "quarantine" not in "".join(str(p) for p in root.iterdir())


def test_an_approval_of_one_edited_state_does_not_cover_another_edit(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    (root / stage.alias / "notes.txt").write_text("first edit")
    approve_rollback(stage, root)
    (root / stage.alias / "notes.txt").write_text("a different edit, made after the approval")
    before = disk(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] == "binding_changed", body
    assert disk(stage, root) == before and rollback_uses(stage) == []


def test_edits_that_cannot_be_saved_stop_the_rollback_and_are_not_removed(capsys, stage, tmp_path):
    root = make_root(stage)
    applied(capsys, stage, root)
    (root / stage.alias / "link").symlink_to(tmp_path)
    before = disk(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "edit_not_savable", body
    assert disk(stage, root) == before
    assert (root / stage.alias / "link").is_symlink()


def test_a_folder_edited_before_an_update_is_not_written_over(capsys, stage):
    root = make_root(stage)
    first = ready(stage)
    applied(capsys, stage, root, candidate=first)
    (root / stage.alias / "notes.txt").write_text("a note")
    second = next_candidate(stage, "second")
    approve(stage, root, second)
    before, used = disk(stage, root), len(consumptions(stage))
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "edited", body
    assert disk(stage, root) == before and len(consumptions(stage)) == used  # nothing used up


# --- a folder that was taken away by hand


def test_a_folder_removed_by_hand_is_closed_in_the_journal_with_an_approval(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    shutil.rmtree(root / stage.alias)
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["state"]["state"] == "MISSING" and body["action"] == "close"
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0 and listdir(root) == [] and body["rollback"]["journal_state"] == "committed"
    assert rollback(capsys, stage, root)[0] == 6


# --- AT-0404-08: the original changed


def edit_original(stage: Stage) -> None:
    path = stage.layout.personal / SKILL_REL / "SKILL.md"
    path.write_text(path.read_text(encoding="utf-8") + "\nA line added later.\n", encoding="utf-8")


def test_when_the_original_changes_an_application_is_refused_as_stale(capsys, stage):
    root = make_root(stage)
    candidate = ready(stage)
    approve(stage, root, candidate)
    edit_original(stage)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "stale", body
    assert body["state"] == "STALE"
    steps = " ".join(body["next_steps"])
    assert "analy" in steps and "approve" in steps and "validate" in steps
    assert listdir(root) == [] and ledger_records(stage) == [] and consumptions(stage) == []
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 6 and body["stopped"]["code"] == "stale"


def test_a_stale_update_is_refused_too_and_the_generation_in_place_is_not_touched(capsys, stage):
    root = make_root(stage)
    first = ready(stage)
    applied(capsys, stage, root, candidate=first)
    second = next_candidate(stage, "second")
    approve(stage, root, second)
    edit_original(stage)
    before = tree(root)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "stale"
    assert tree(root) == before


def test_the_preview_of_a_rollback_says_the_generation_is_stale_and_it_can_still_go(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    edit_original(stage)
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["state"] == {"state": "DEPLOYED", "stale": True}
    assert any("analy" in step for step in body["next_steps"])


# --- AT-0404-09: approvals that no longer fit


def test_an_approval_made_for_other_rights_is_not_used_by_a_rollback(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    found = facts(stage, root)
    rec = stage.record()
    approvals.grant(
        stage.layout.state, skill_id=stage.skill_id, operation="rollback",
        source_hash=rec["source_hash"], plan_hash=found["approval"]["plan_hash"],
        candidate_hash=found["approval"]["candidate_hash"], basis_hash="sha256:" + "0" * 64,
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
        binding_hash=found["binding"],
    )  # fmt: skip
    before = disk(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] == "policy_changed", body
    assert disk(stage, root) == before and rollback_uses(stage) == []


def test_a_deploy_approval_does_not_serve_a_rollback(capsys, stage):
    root = make_root(stage)
    candidate = applied(capsys, stage, root)["artifact_hash"]
    approve(stage, root, candidate)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] in NOT_APPROVED
    assert "SKILL.md" in listdir(root / stage.alias)


def test_an_expired_rollback_approval_is_refused(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    approve_rollback(stage, root, ago=120, minutes=10)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] == "approval_expired"
    assert "SKILL.md" in listdir(root / stage.alias)


# --- AT-0404-03: the update


def test_a_second_ready_candidate_is_put_over_the_first_as_the_next_generation(capsys, stage):
    root = make_root(stage)
    first, second = two_generations(capsys, stage, root)
    records = ledger_records(stage)
    assert [(r["action"], r["generation"], r["journal_state"]) for r in records] == [
        ("apply", 1, "started"), ("apply", 1, "committed"),
        ("apply", 2, "started"), ("apply", 2, "committed"),
    ]  # fmt: skip
    assert records[2]["previous_generation"] == 1
    assert (root / stage.alias / RUN).read_text(encoding="utf-8").endswith("# second\n")
    for record, digest in ((records[0], first), (records[2], second)):
        stored = stage.layout.state / deployer.GENERATIONS / record["deployment_id"]
        assert deploy_gate.tree_hash(stored) == digest
    assert sorted(p.name for p in root.iterdir()) == [stage.alias]


def test_the_preview_of_an_update_says_it_replaces_a_generation_and_what_changes(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    next_candidate(stage, "second")
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 0, body
    assert body["change"] == "update" and body["replaces_generation"] == 1
    changes = {f["path"]: f["change"] for f in body["preview"]["files"]}
    assert changes[RUN] == "modified" and changes["SKILL.md"] == "unchanged"
    assert changes["scriptfy.manifest.json"] == "modified"
    assert (root / stage.alias / RUN).read_text(encoding="utf-8") == SOURCE


def test_the_same_candidate_again_is_already_applied_and_nothing_is_done(capsys, stage):
    root = make_root(stage)
    candidate = applied(capsys, stage, root)["artifact_hash"]
    approve(stage, root, candidate)
    before, used = disk(stage, root), len(consumptions(stage))
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "already_applied", body
    assert disk(stage, root) == before and len(consumptions(stage)) == used


def test_an_update_needs_its_own_approval_of_the_new_candidate(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    next_candidate(stage, "second")
    before = disk(stage, root)
    code, body, _ = deploy(capsys, stage, root)  # the approval of the first one is not for this one
    assert code == 3 and body["stopped"]["code"] in (*NOT_APPROVED, "candidate_changed"), body
    assert disk(stage, root) == before


def test_an_application_that_failed_leaves_the_generation_in_place_as_it_was(
    capsys, stage, monkeypatch
):
    root = make_root(stage)
    first = ready(stage)
    applied(capsys, stage, root, candidate=first)
    second = next_candidate(stage, "second")
    approve(stage, root, second)
    before = tree(root)
    real = deployer._move
    calls = []

    def move(src, dst):
        calls.append((src.name, dst.name))
        if len(calls) == 2:  # the new folder cannot be put in place
            raise OSError("injected")
        real(src, dst)

    monkeypatch.setattr(deployer, "_move", move)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 7 and body["stopped"]["code"] == "switch_failed", body
    assert tree(root) == before and sorted(p.name for p in root.iterdir()) == [stage.alias]
    last = ledger_records(stage)[-1]
    assert last["journal_state"] == "failed" and last["reason"] == "switch_failed"
    assert not (
        stage.layout.state / deployer.GENERATIONS / ledger_records(stage)[-2]["deployment_id"]
    ).exists()


# --- AT-0404-10, 11: a process that died, a step that failed


def test_an_unfinished_application_stops_a_new_one_and_points_to_rollback(capsys, stage):
    root = make_root(stage)
    candidate = ready(stage)
    approve(stage, root, candidate)
    rid = deployment.root_id(os.path.realpath(root))
    deploy_ledger.start(  # the process "died" right after its start
        stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest, candidate_hash=candidate,
        benchmark_record_hash="sha256:" + "b" * 64, binding_hash="sha256:" + "c" * 64,
        approval_id="a" * 32, alias=stage.alias, target_root_id=rid,
        source_hash=stage.record()["source_hash"],
    )  # fmt: skip
    code, body, _ = deploy(capsys, stage, root)
    assert (
        code == 6
        and body["stopped"]["code"] == "interrupted"
        and "rollback" in body["stopped"]["message"]
    )
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["state"]["state"] == "INTERRUPTED" and body["action"] == "recover"
    assert listdir(root) == []


def test_recovery_needs_its_own_approval_and_then_closes_the_journal_and_leaves_no_temporary_folder(
    capsys, stage
):
    root = make_root(stage)
    candidate = ready(stage)
    rid = deployment.root_id(os.path.realpath(root))
    started = deploy_ledger.start(
        stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest, candidate_hash=candidate,
        benchmark_record_hash="sha256:" + "b" * 64, binding_hash="sha256:" + "c" * 64,
        approval_id="a" * 32, alias=stage.alias, target_root_id=rid,
        source_hash=stage.record()["source_hash"],
    )  # fmt: skip
    leftover = root / deployer.tmp_name(started["work_token"])
    leftover.mkdir()
    (leftover / "SKILL.md").write_text("half a copy")
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] in NOT_APPROVED
    assert leftover.exists()
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert listdir(root) == [] and body["rollback"]["journal_state"] == "failed"
    assert body["rollback"]["reason"] == "recovered"
    assert ledger_records(stage)[-1]["reason"] == "recovered"
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 6 and body["stopped"]["code"] == "nothing_to_roll_back"


def test_a_rollback_that_fails_in_a_step_puts_everything_back(capsys, stage, monkeypatch):
    root = make_root(stage)
    first, _ = two_generations(capsys, stage, root)
    approve_rollback(stage, root)
    before = tree(root)
    real = deployer._move
    calls = []

    def move(src, dst):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("injected")
        real(src, dst)

    monkeypatch.setattr(deployer, "_move", move)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 7 and body["stopped"]["code"] == "switch_failed", body
    assert tree(root) == before and sorted(p.name for p in root.iterdir()) == [stage.alias]
    assert ledger_records(stage)[-1]["journal_state"] == "failed"
    assert len(rollback_uses(stage)) == 1  # the approval was used up; the next one needs a new one


# --- not managed, ambiguous, unknown


def test_a_folder_with_the_alias_name_that_scriptfy_did_not_apply_is_left_alone(capsys, stage):
    root = make_root(stage)
    (root / stage.alias).mkdir()
    (root / stage.alias / "mine.txt").write_text("not scriptfy's")
    before = disk(stage, root)
    code, body, _ = rollback(capsys, stage, root, "--alias", stage.alias)
    assert code == 6 and body["stopped"]["code"] == "not_managed", body
    assert disk(stage, root) == before


def test_nothing_applied_means_nothing_to_roll_back(capsys, stage):
    root = make_root(stage)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "nothing_to_roll_back", body


def test_an_unknown_skill_or_a_missing_target_is_a_wrong_request(capsys, stage, tmp_path):
    root = make_root(stage)
    code, _, err = run_json(
        capsys, "rollback", "personal:nobody/none", "--target-root", str(root),
        *stage.layout.args(), "--state-dir", str(stage.layout.state),
    )  # fmt: skip
    assert code == 2 and "no skill" in err
    code, body, _ = rollback(capsys, stage, tmp_path / "missing")
    assert code == 2 and body["stopped"]["code"] == "root_invalid", body
    assert run_command(capsys, "rollback", stage.skill_id, *stage.layout.args())[0] == 2


def test_a_real_skill_folder_is_closed_to_a_rollback(capsys, stage, tmp_path):
    real = tmp_path / "elsewhere" / ".claude" / "skills"
    real.mkdir(parents=True, mode=0o755)
    (real / "something").mkdir()
    code, body, _ = rollback(capsys, stage, real)
    assert code == 8 and body["stopped"]["code"] == "real_root_closed", body
    assert listdir(real) == ["something"] and rollback_uses(stage) == []


def test_the_journal_that_cannot_be_trusted_stops_a_rollback_and_changes_nothing(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    path = stage.layout.state / deploy_ledger.STORE_FILE
    data = json.loads(path.read_text())
    data["records"][0]["alias"] = "evil-scriptfy"
    path.write_text(json.dumps(data))
    before = tree(root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "ledger_untrusted", body
    assert tree(root) == before


# --- the shape of what is said


def test_the_text_and_the_json_hold_no_absolute_path_and_fit_16_kib(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    (root / stage.alias / "notes.txt").write_text("a note")
    for fmt in ("table", "json"):
        code, out, err = run_command(
            capsys, "rollback", stage.skill_id, "--target-root", str(root), *stage.layout.args(),
            "--state-dir", str(stage.layout.state), "--preview", "--format", fmt,
        )  # fmt: skip
        assert code == 0 and len(out.encode()) <= KIB16
        assert str(stage.base) not in out and str(root) not in out and "/private/" not in out
        assert str(stage.base) not in err
    assert "edited-" in out and "notes.txt" in out


def test_the_table_says_what_a_person_needs_to_decide(capsys, stage):
    root = make_root(stage)
    applied(capsys, stage, root)
    code, out, _ = run_command(
        capsys, "rollback", stage.skill_id, "--target-root", str(root), *stage.layout.args(),
        "--state-dir", str(stage.layout.state), "--preview",
    )  # fmt: skip
    assert code == 0
    for word in ("DEPLOYED", "remove", "approve", "original"):
        assert word in out


def test_an_update_is_refused_when_the_generation_in_place_could_not_be_brought_back_after_it(
    capsys, stage
):
    root = make_root(stage)
    first = applied(capsys, stage, root)
    (stage.layout.state / deployer.GENERATIONS / first["deployment_id"] / "SKILL.md").write_bytes(
        b"damaged"
    )
    second = next_candidate(stage, "second")
    approve(stage, root, second)
    before, used = disk(stage, root), len(consumptions(stage))
    code, body, _ = deploy(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "archive_missing", body
    assert disk(stage, root) == before and len(consumptions(stage)) == used


def test_two_runs_at_once_do_not_apply_twice(capsys, stage):
    import threading

    root = make_root(stage)
    first = ready(stage)
    applied(capsys, stage, root, candidate=first)
    second = next_candidate(stage, "second")
    approve(stage, root, second)
    approve(stage, root, second)
    results: list[int] = []

    def run() -> None:
        import contextlib
        import io

        from scriptfy import cli

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            results.append(
                cli.main(
                    stage.convert_args("deploy", "--target-root", str(root), "--format", "json")
                )
            )

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    generations = [
        r["generation"] for r in ledger_records(stage) if r["journal_state"] == "committed"
    ]
    assert generations == [1, 2] and sorted(results) in ([0, 6], [0, 3])
    assert deploy_gate.tree_hash(root / stage.alias) == second
