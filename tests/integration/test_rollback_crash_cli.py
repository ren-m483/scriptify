# ruff: noqa: E501
"""AT-0404-10, 12: a process that dies in the middle of an update or a rollback.

The command is run in a child process that exits at once (``os._exit``, no clean-up, no
``finally``) at one chosen step. What is on the disk then is what a power cut would leave. The
next commands must see the unfinished journal, refuse to go on, recover only with an approval,
and leave the generation that was in place exactly as it was; and the same step must then be
possible again, once.
"""

import subprocess
import sys

import pytest

from scriptfy import approvals, deploy_gate, deploy_ledger
from tests.integration.test_benchmark_cli import validated
from tests.integration.test_deploy_cli import (
    approve,
    benchmarked,
    deploy,
    free_the_alias,
    ledger_records,
    make_root,
    tree,
)
from tests.integration.test_rollback_cli import (
    approve_rollback,
    next_candidate,
    rollback,
    rollback_uses,
)
from tests.staging_helpers import Stage

CHILD = """
import os, sys
from scriptfy import cli, deploy_ledger, deployer

point = sys.argv[1]
calls = [0]
real_move = deployer._move
real_finish = deploy_ledger.finish


def move(src, dst):
    calls[0] += 1
    if point == "first_move" and calls[0] == 1:
        os._exit(77)
    if point == "second_move" and calls[0] == 2:
        os._exit(77)
    real_move(src, dst)


def finish(state_dir, started, journal_state, **kw):
    if point == "before_commit" and journal_state == "committed":
        os._exit(77)
    return real_finish(state_dir, started, journal_state, **kw)


real_switch = deployer._switch


def switch(tmp, target):  # the first application puts its copy in place with this one
    if point == "first_move":
        os._exit(77)
    real_switch(tmp, target)


deployer._move = move
deployer._switch = switch
deploy_ledger.finish = finish
sys.exit(cli.main(sys.argv[2:]))
"""

POINTS = ["first_move", "second_move", "before_commit"]


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    free_the_alias(s)
    s.freeze()
    s.install()
    return s


def crash(point: str, *args: str) -> int:
    done = subprocess.run(  # noqa: S603 - the project's own interpreter and code, on test data
        [sys.executable, "-c", CHILD, point, *args], capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 77, (done.returncode, done.stdout[-400:], done.stderr[-400:])
    return done.returncode


def convert_args(stage: Stage, root, *extra: str) -> list[str]:
    return [*stage.convert_args("deploy", "--target-root", str(root), "--format", "json"), *extra]


def rollback_cli(stage: Stage, root) -> list[str]:
    return [
        "rollback", stage.skill_id, "--target-root", str(root), *stage.layout.args(),
        "--state-dir", str(stage.layout.state), "--format", "json",
    ]  # fmt: skip


def two(capsys, stage: Stage, root):
    first = validated(stage)
    benchmarked(stage, first)
    approve(stage, root, first)
    assert deploy(capsys, stage, root)[0] == 0
    return first


@pytest.mark.parametrize("point", POINTS)
def test_an_update_that_died_is_recovered_with_an_approval_and_the_generation_in_place_is_unchanged(
    capsys, stage, point
):
    root = make_root(stage)
    two(capsys, stage, root)
    before = tree(root)
    second = next_candidate(stage, "second")
    approve(stage, root, second)
    crash(point, *convert_args(stage, root))
    records = ledger_records(stage)
    assert records[-1]["journal_state"] == "started" and records[-1]["generation"] == 2
    # the next application is refused, and says what to do
    code, body, _ = deploy(capsys, stage, root)
    assert (
        code == 6
        and body["stopped"]["code"] == "interrupted"
        and "rollback" in body["stopped"]["message"]
    )
    # the state is told, and nothing is written by looking
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["state"]["state"] == "INTERRUPTED" and body["action"] == "recover"
    journal = len(ledger_records(stage))
    # recovery needs its own approval
    code, body, _ = rollback(capsys, stage, root)
    assert code == 3 and len(ledger_records(stage)) == journal
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert (
        body["rollback"]["journal_state"] == "failed" and body["rollback"]["reason"] == "recovered"
    )
    assert tree(root) == before and sorted(p.name for p in root.iterdir()) == [stage.alias]
    assert not (stage.layout.state / "generations" / records[-1]["deployment_id"]).exists()
    # running it again does nothing twice
    journal, uses = len(ledger_records(stage)), len(rollback_uses(stage))
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["state"]["state"] == "DEPLOYED" and body["generation"] == 1
    assert len(ledger_records(stage)) == journal and len(rollback_uses(stage)) == uses
    # and the update can be made after it, with an approval of its own
    approve(stage, root, second)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 0, body
    assert body["deployment"]["generation"] == 2 and sorted(p.name for p in root.iterdir()) == [
        stage.alias
    ]


@pytest.mark.parametrize("point", POINTS)
def test_a_rollback_that_died_is_recovered_and_can_then_be_done_once(capsys, stage, point):
    root = make_root(stage)
    first = two(capsys, stage, root)
    second = next_candidate(stage, "second")
    approve(stage, root, second)
    assert deploy(capsys, stage, root)[0] == 0
    before = tree(root)
    approve_rollback(stage, root)
    crash(point, *rollback_cli(stage, root))
    assert (
        ledger_records(stage)[-1]["action"] == "rollback"
        and ledger_records(stage)[-1]["journal_state"] == "started"
    )
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["state"]["state"] == "INTERRUPTED", body
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert body["rollback"]["reason"] == "recovered" and tree(root) == before
    assert sorted(p.name for p in root.iterdir()) == [stage.alias]
    # after the recovery the rollback itself can be done, and only once
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert deploy_gate.tree_hash(root / stage.alias) == first
    assert rollback(capsys, stage, root)[0] == 3  # the approval is used up; no second rollback


def test_a_first_application_that_died_leaves_nothing_but_a_recoverable_journal(capsys, stage):
    candidate = validated(stage)
    benchmarked(stage, candidate)
    root = make_root(stage)
    approve(stage, root, candidate)
    crash("before_commit", *convert_args(stage, root))
    assert ledger_records(stage)[-1]["journal_state"] == "started"
    code, body, _ = rollback(capsys, stage, root, "--preview")
    assert code == 0 and body["state"]["state"] == "INTERRUPTED"
    approve_rollback(stage, root)
    code, body, _ = rollback(capsys, stage, root)
    assert code == 0, body
    assert sorted(p.name for p in root.iterdir()) == []  # no folder, no temporary folder
    assert deploy_ledger.read(stage.layout.state).status == "ok"


def test_a_recovery_does_not_touch_a_folder_someone_else_put_in_the_place(capsys, stage):
    candidate = validated(stage)
    benchmarked(stage, candidate)
    root = make_root(stage)
    approve(stage, root, candidate)
    crash("first_move", *convert_args(stage, root))
    assert (root / stage.alias).is_dir()  # the empty folder the application had claimed
    (root / stage.alias / "mine.txt").write_text("not scriptfy's")  # and now it holds something
    code, body, _ = rollback(capsys, stage, root, "--preview", "--alias", stage.alias)
    assert code == 6 and body["stopped"]["code"] == "recovery_unsafe", body
    assert (root / stage.alias / "mine.txt").read_text() == "not scriptfy's"
    assert approvals.read(stage.layout.state).status == "ok"
