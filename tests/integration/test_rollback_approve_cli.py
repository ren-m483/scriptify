# ruff: noqa: E501
"""AT-0404-09: ``scriptfy approve --operation rollback`` (design sections 7.3, 13, 15).

The dialog is run with a real pseudo-terminal, the way a person would answer it. An application
to be rolled back is made with the ``convert deploy`` command itself (the approval of that one is
written by the ledger's own function, as in ``test_deploy_cli``).
"""

import os
from pathlib import Path

import pytest

from scriptfy import approvals, deploy_gate, deployer, deployment
from tests.integration.test_benchmark_cli import validated
from tests.integration.test_deploy_cli import (
    approve,
    benchmarked,
    deploy,
    free_the_alias,
    make_root,
)
from tests.integration.test_rollback_cli import facts, rollback
from tests.provenance_helpers import run_command, run_in_terminal
from tests.rights_helpers import approve_args
from tests.staging_helpers import Stage


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    free_the_alias(s)
    s.freeze()
    s.install()
    return s


def applied(capsys, stage: Stage) -> Path:
    """A READY candidate applied under its alias in a new test root (through the command)."""
    candidate = validated(stage)
    benchmarked(stage, candidate)
    root = make_root(stage)
    approve(stage, root, candidate)
    assert deploy(capsys, stage, root)[0] == 0
    return root


def args(stage: Stage, root, *extra: str):
    return approve_args(
        stage.layout, stage.skill_id, "rollback", "--target-root", str(root), *extra
    )


def rollback_approvals(stage: Stage, kind="approval"):
    return [
        r for r in approvals.read(stage.layout.state).records
        if r["kind"] == kind and r["operation"] == "rollback"
    ]  # fmt: skip


def test_the_dialog_says_what_would_be_taken_away_and_that_the_original_is_not_touched(
    capsys, stage
):
    root = applied(capsys, stage)
    code, terminal, _, err = run_in_terminal(args(stage, root), ["rollback"])
    assert code == 0, err
    for text in (
        stage.alias,
        root.name,
        "root:",
        "DEPLOYED",
        "removed",
        "original skill is not changed",
        "Type rollback",
    ):
        assert text in terminal, text
    assert str(stage.base) not in terminal  # no absolute path


def test_the_approval_is_recorded_with_the_generation_and_the_state_it_was_given_for(capsys, stage):
    root = applied(capsys, stage)
    code, _, _, err = run_in_terminal(args(stage, root), ["rollback"])
    assert code == 0, err
    (record,) = rollback_approvals(stage)
    found = facts(stage, root)
    assert record["plan_hash"] == found["approval"]["plan_hash"] == stage.digest
    assert record["candidate_hash"] == found["approval"]["candidate_hash"]
    assert record["ref"] == found["binding"] and record["scope"] == "once"
    live = found["live"]
    seen = deployer.observe(
        root, stage.alias, verify_tree=deploy_gate.tree_hash, artifact_hash=live["artifact_hash"]
    )
    assert record["ref"] == deployment.rollback_binding(
        "rollback",
        live["deployment_id"],
        seen["state_hash"],
        deployment.root_id(os.path.realpath(root)),
    )
    assert (root / stage.alias / "SKILL.md").exists()  # approving writes nothing


def test_an_approval_made_in_the_dialog_is_the_one_the_command_uses_and_it_is_used_once(
    capsys, stage
):
    root = applied(capsys, stage)
    assert run_in_terminal(args(stage, root), ["rollback"])[0] == 0
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert not (root / stage.alias).exists() and body["approval"]["consumed"] is True
    assert len(rollback_approvals(stage, "consumption")) == 1
    code, body, _ = rollback(capsys, stage, root)
    assert code == 6 and body["stopped"]["code"] == "nothing_to_roll_back"


def test_the_dialog_shows_the_edits_and_where_they_will_be_saved_but_not_their_content(
    capsys, stage
):
    root = applied(capsys, stage)
    (root / stage.alias / "notes.txt").write_text("a private note")
    (root / stage.alias / "SKILL.md").write_bytes(b"my own words")
    code, terminal, _, err = run_in_terminal(args(stage, root), ["rollback"])
    assert code == 0, err
    for text in (
        "EDITED",
        "notes.txt",
        "SKILL.md",
        "added",
        "modified",
        "edited-",
        "never deletes",
    ):
        assert text in terminal, text
    assert "a private note" not in terminal and "my own words" not in terminal
    found = facts(stage, root)
    (record,) = rollback_approvals(stage)
    assert record["ref"] == found["binding"] and found["quarantine"] in terminal


@pytest.mark.parametrize("answer", ["", "deploy", "yes", "ROLLBACK", "rollback now"])
def test_any_other_answer_records_nothing(capsys, stage, answer):
    root = applied(capsys, stage)
    code, _, _, _ = run_in_terminal(args(stage, root), [answer])
    assert code == 3 and rollback_approvals(stage) == []


def test_it_cannot_be_given_without_a_terminal(capsys, stage):
    root = applied(capsys, stage)
    code, _, err = run_command(capsys, *args(stage, root))
    assert code == 3 and "no_terminal" in err and rollback_approvals(stage) == []


def test_a_target_root_is_needed_and_a_plan_or_a_candidate_is_not_taken(capsys, stage):
    root = applied(capsys, stage)
    code, _, err = run_command(capsys, *approve_args(stage.layout, stage.skill_id, "rollback"))
    assert code == 2 and "--target-root" in err
    for extra in (["--plan", str(stage.plan_path)], ["--candidate-hash", "sha256:" + "a" * 64]):
        code, _, err = run_command(capsys, *args(stage, root, *extra))
        assert code == 2 and "nothing was recorded" in err
    assert rollback_approvals(stage) == []


def test_an_alias_goes_only_with_a_rollback_approval(capsys, stage):
    code, _, err = run_command(
        capsys, *approve_args(stage.layout, stage.skill_id, "plan", "--alias", "x-scriptfy")
    )
    assert code == 2 and "--alias" in err


def test_nothing_applied_gets_no_approval(capsys, stage):
    code, _, _, err = run_in_terminal(args(stage, make_root(stage)), ["rollback"])
    assert code == 3 and "nothing_to_roll_back" in err and rollback_approvals(stage) == []


def test_a_real_skill_root_gets_no_approval(stage, tmp_path):
    real = tmp_path / "elsewhere" / ".claude" / "skills"
    real.mkdir(parents=True, mode=0o755)
    code, _, _, err = run_in_terminal(args(stage, real), ["rollback"])
    assert code == 8 and "real_root_closed" in err and rollback_approvals(stage) == []


def test_exclude_is_still_a_way_out(capsys, stage):
    root = applied(capsys, stage)
    code, _, _, _ = run_in_terminal(args(stage, root), ["exclude"])
    assert code == 0 and rollback_approvals(stage) == []


def test_a_folder_edited_while_the_user_is_deciding_records_nothing(capsys, stage):
    root = applied(capsys, stage)

    def edit_now(index: int) -> None:
        if index == 0:
            (root / stage.alias / "notes.txt").write_text("edited while deciding")

    code, _, _, err = run_in_terminal(args(stage, root), ["rollback"], before_answer=edit_now)
    assert code == 6 and "changed while you were deciding" in err
    assert rollback_approvals(stage) == []


def test_a_stale_generation_can_still_be_approved_for_rollback_and_the_dialog_says_stale(
    capsys, stage
):
    root = applied(capsys, stage)
    original = stage.layout.personal / "csv-sales-summary" / "SKILL.md"
    original.write_text(
        original.read_text(encoding="utf-8") + "\nA line added later.\n", encoding="utf-8"
    )
    code, terminal, _, err = run_in_terminal(args(stage, root), ["rollback"])
    assert code == 0, err
    assert "STALE" in terminal


def test_the_approval_does_not_hold_for_a_different_state_of_the_folder(capsys, stage):
    root = applied(capsys, stage)
    assert run_in_terminal(args(stage, root), ["rollback"])[0] == 0
    (root / stage.alias / "notes.txt").write_text("edited after the approval")
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] == "binding_changed"
    assert (root / stage.alias / "notes.txt").exists()
    assert rollback_approvals(stage, "consumption") == []  # still unused, only not for this state
