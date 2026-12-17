# ruff: noqa: E501
"""AT-0403-06: ``scriptfy approve --operation deploy`` (design sections 7.3, 13, 15).

The dialog is run with a real pseudo-terminal, the way a person would answer it. The ledgers
a READY candidate rests on are written by their own functions (test-only records).
"""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from scriptfy import approvals, benchmark_ledger, deployment
from tests.integration.test_benchmark_cli import seal, validated
from tests.integration.test_deploy_cli import benchmarked, free_the_alias, make_root
from tests.provenance_helpers import run_command, run_in_terminal
from tests.rights_helpers import approve_args
from tests.staging_helpers import Stage


def listdir(path) -> list[str]:
    """The names in a folder, sorted (hidden ones too)."""
    return sorted(entry.name for entry in Path(path).iterdir())


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    free_the_alias(s)
    s.freeze()
    s.install()
    return s


def args(stage: Stage, root, candidate, *extra: str, plan=True):
    more = ["--plan", str(stage.plan_path)] if plan else []
    return approve_args(
        stage.layout, stage.skill_id, "deploy", *more,
        "--candidate-hash", candidate, "--target-root", str(root), *extra,
    )  # fmt: skip


def deploy_records(stage: Stage, kind="approval"):
    return [
        r for r in approvals.read(stage.layout.state).records
        if r["kind"] == kind and r["operation"] == "deploy"
    ]  # fmt: skip


def make_ready(stage: Stage) -> str:
    candidate = validated(stage)
    benchmarked(stage, candidate)
    return candidate


def test_the_dialog_shows_the_candidate_the_alias_the_root_and_the_measurements(stage):
    candidate = make_ready(stage)
    root = make_root(stage)
    code, terminal, _, err = run_in_terminal(args(stage, root, candidate), ["deploy"])
    assert code == 0, err
    for text in (candidate, stage.alias, root.name, "root:", "41.50", "Type deploy"):
        assert text in terminal, text
    assert str(stage.base) not in terminal  # no absolute path
    assert "this computer" in terminal and "original" in terminal


def test_the_approval_is_recorded_with_the_candidate_the_plan_and_the_binding(stage):
    candidate = make_ready(stage)
    root = make_root(stage)
    code, _, _, err = run_in_terminal(args(stage, root, candidate), ["deploy"])
    assert code == 0, err
    (record,) = deploy_records(stage)
    assert record["candidate_hash"] == candidate and record["plan_hash"] == stage.digest
    latest = benchmark_ledger.read(stage.layout.state).records[-1]
    expected = deployment.binding_hash(
        latest["hash"], stage.alias, deployment.root_id(os.path.realpath(root))
    )
    assert record["ref"] == expected and record["scope"] == "once"
    assert listdir(root) == []  # approving writes nothing


@pytest.mark.parametrize("answer", ["", "validate", "plan", "yes", "DEPLOY", "deploy now"])
def test_any_other_answer_records_nothing(stage, answer):
    candidate = make_ready(stage)
    root = make_root(stage)
    code, _, _, _ = run_in_terminal(args(stage, root, candidate), [answer])
    assert code == 3 and deploy_records(stage) == []


def test_it_cannot_be_given_without_a_terminal(capsys, stage):
    candidate = make_ready(stage)
    code, _, err = run_command(capsys, *args(stage, make_root(stage), candidate))
    assert code == 3 and "no_terminal" in err and deploy_records(stage) == []


@pytest.mark.parametrize("missing", ["plan", "candidate", "root"])
def test_the_plan_the_candidate_hash_and_the_target_root_are_all_needed(capsys, stage, missing):
    candidate = make_ready(stage)
    root = make_root(stage)
    parts = approve_args(stage.layout, stage.skill_id, "deploy")
    if missing != "plan":
        parts += ["--plan", str(stage.plan_path)]
    if missing != "candidate":
        parts += ["--candidate-hash", candidate]
    if missing != "root":
        parts += ["--target-root", str(root)]
    code, _, err = run_command(capsys, *parts)
    assert code == 2 and "nothing was recorded" in err and deploy_records(stage) == []


def test_the_target_root_goes_only_with_a_deploy_approval(capsys, stage):
    code, _, err = run_command(
        capsys,
        *approve_args(stage.layout, stage.skill_id, "plan", "--plan", str(stage.plan_path),
                      "--target-root", str(make_root(stage))),
    )  # fmt: skip
    assert code == 2 and "only with --operation deploy" in err


def test_a_candidate_hash_that_is_not_a_hash_is_refused(capsys, stage):
    code, _, err = run_command(capsys, *args(stage, make_root(stage), "xyz"))
    assert code == 2 and "sha256:" in err


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        ("hold", "benchmark_hold"),
        ("unverified", "performance_unverified"),
        ("not_benchmarked", "not_benchmarked"),
        ("not_validated", "not_validated"),
    ],
)
def test_a_candidate_that_is_not_ready_gets_no_approval_to_be_applied(capsys, stage, setup, reason):
    candidate = seal(stage)
    if setup != "not_validated":
        validated(stage, candidate)
    if setup in ("hold", "unverified"):
        benchmarked(stage, candidate, setup)
    code, terminal, _, err = run_in_terminal(args(stage, make_root(stage), candidate), ["deploy"])
    assert code == 3 and reason in err and deploy_records(stage) == []
    assert "Type deploy" not in terminal  # it does not even ask


def test_a_real_skill_root_gets_no_approval(stage):
    candidate = make_ready(stage)
    real = stage.base / "p" / ".claude" / "skills"
    real.mkdir(parents=True, mode=0o755)
    code, _, _, err = run_in_terminal(args(stage, real, candidate), ["deploy"])
    assert code == 8 and "real_root_closed" in err and deploy_records(stage) == []


def test_a_name_that_is_taken_gets_no_approval(stage):
    candidate = make_ready(stage)
    root = make_root(stage)
    (root / stage.alias).mkdir()
    code, _, _, err = run_in_terminal(args(stage, root, candidate), ["deploy"])
    assert code == 3 and "conflict" in err and deploy_records(stage) == []


def test_exclude_is_still_a_way_out_and_records_the_skill_as_left_out(stage):
    candidate = make_ready(stage)
    code, _, _, _ = run_in_terminal(args(stage, make_root(stage), candidate), ["exclude"])
    assert code == 0 and deploy_records(stage) == []
    assert [r for r in approvals.read(stage.layout.state).records if r["decision"] == "excluded"]


def test_an_approval_of_another_operation_has_no_binding_and_deploy_needs_one(stage):
    # The ledger accepts a ``ref`` only on a deploy approval.
    with pytest.raises(ValueError, match="binding"):
        approvals.grant(
            stage.layout.state, skill_id=stage.skill_id, operation="validate",
            source_hash="sha256:" + "1" * 64, plan_hash=None, candidate_hash=None,
            basis_hash="sha256:" + "2" * 64,
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
            binding_hash="sha256:" + "3" * 64,
        )  # fmt: skip


def test_a_new_benchmark_record_while_the_user_is_deciding_records_nothing(stage):
    candidate = make_ready(stage)
    root = make_root(stage)

    def meanwhile(_index):
        benchmarked(stage, candidate)  # another measurement: what was shown is no longer the latest

    code, _, _, err = run_in_terminal(
        args(stage, root, candidate), ["deploy"], before_answer=meanwhile
    )
    assert code == 6 and "changed while you were deciding" in err
    assert deploy_records(stage) == []


def test_the_name_taken_while_the_user_is_deciding_records_nothing(stage):
    candidate = make_ready(stage)
    root = make_root(stage)
    code, _, _, err = run_in_terminal(
        args(stage, root, candidate), ["deploy"],
        before_answer=lambda _i: (root / stage.alias).mkdir(),
    )  # fmt: skip
    assert code == 6 and "changed while you were deciding" in err
    assert deploy_records(stage) == []


# --- STEP 04-04: the dialog of an update says which generation it replaces


def test_the_dialog_of_an_update_says_it_replaces_a_generation_and_keeps_it(capsys, stage):
    from tests.integration.test_deploy_cli import approve as give
    from tests.integration.test_deploy_cli import deploy as apply_it
    from tests.integration.test_rollback_cli import next_candidate

    first = make_ready(stage)
    root = make_root(stage)
    give(stage, root, first)
    assert apply_it(capsys, stage, root)[0] == 0
    second = next_candidate(stage, "second")
    code, terminal, _, err = run_in_terminal(args(stage, root, second), ["deploy"])
    assert code == 0, err
    assert "replace generation 1" in terminal and "restored" in terminal
    assert "all new" not in terminal


def test_the_same_candidate_again_gets_no_approval_to_be_applied(capsys, stage):
    from tests.integration.test_deploy_cli import approve as give
    from tests.integration.test_deploy_cli import deploy as apply_it

    first = make_ready(stage)
    root = make_root(stage)
    give(stage, root, first)
    assert apply_it(capsys, stage, root)[0] == 0
    code, _, _, err = run_in_terminal(args(stage, root, first), ["deploy"])
    assert code == 3 and "already_applied" in err
    assert len(deploy_records(stage)) == 1  # only the one that was given for the application
