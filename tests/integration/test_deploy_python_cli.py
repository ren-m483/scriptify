# ruff: noqa: F401, F811  (the fixture ``stage`` is imported and then used by name)
"""AT-0409-04: ``scriptfy convert deploy`` checks the python3 of this computer against the
candidate's declared minimum before anything is written or any approval is used.

The version is read by ``hostpython.probe``; here it is replaced by a fake so that the numbers are
exact (the real probe is tested in ``tests/unit/test_min_python.py``). Everything else is the
real command on a real sealed candidate (see ``test_deploy_cli.py`` for what stands in for the
earlier steps).
"""

import json

import pytest

from scriptfy import hostpython
from tests.integration.test_benchmark_cli import validated
from tests.integration.test_deploy_cli import (  # noqa: F401  (stage is a fixture)
    approve,
    benchmarked,
    consumptions,
    deploy,
    ledger_records,
    listdir,
    make_root,
    stage,
)
from tests.provenance_helpers import run_command
from tests.staging_helpers import MANIFEST, put_manifest, read


def declare(stage, value) -> None:
    data = json.loads(read(stage.folder, MANIFEST))
    if value is not None:
        data["runtime"] = data["runtime"] | {"min_python": value}
    put_manifest(stage.folder, data)


def ready_with(stage, minimum) -> str:
    declare(stage, minimum)
    candidate = validated(stage)
    benchmarked(stage, candidate)
    return candidate


@pytest.fixture
def probe(monkeypatch):
    seen = {"calls": 0, "answer": {"found": "3.12.1", "reason": None}}

    def fake(*args, **kwargs):
        seen["calls"] += 1
        return seen["answer"]

    monkeypatch.setattr(hostpython, "probe", fake)
    return seen


def test_a_new_enough_python_is_said_in_the_preview_and_nothing_is_written(capsys, stage, probe):
    ready_with(stage, "3.9")
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 0, body
    fact = body["preview"]["host_python"]
    assert fact["status"] == "ok" and fact["declared"] == "3.9" and fact["found"] == "3.12.1"
    assert probe["calls"] == 1
    assert listdir(root) == [] and ledger_records(stage) == [] and consumptions(stage) == []


def test_an_old_python_stops_the_preview_with_exit_3_and_both_numbers(capsys, stage, probe):
    ready_with(stage, "3.10")
    probe["answer"] = {"found": "3.9.6", "reason": None}
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 3, body
    assert body["stopped"]["code"] == "host_python_too_old"
    assert "3.10" in body["stopped"]["message"] and "3.9.6" in body["stopped"]["message"]
    assert listdir(root) == []


def test_an_old_python_stops_the_application_before_any_approval_is_used(capsys, stage, probe):
    candidate = ready_with(stage, "3.10")
    probe["answer"] = {"found": "3.9.6", "reason": None}
    root = make_root(stage)
    approve(stage, root, candidate)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 3 and body["stopped"]["code"] == "host_python_too_old"
    assert body["approval"]["consumed"] is False
    assert listdir(root) == [] and consumptions(stage) == [] and ledger_records(stage) == []


def test_a_python_that_cannot_be_read_stops_it_and_says_why(capsys, stage, probe):
    ready_with(stage, "3.9")
    probe["answer"] = {"found": None, "reason": "no python3 was found on the PATH"}
    code, body, _ = deploy(capsys, stage, make_root(stage), "--preview")
    assert code == 3 and body["stopped"]["code"] == "host_python_unknown"
    assert "no python3" in body["stopped"]["message"]


def test_a_good_python_lets_the_application_through_with_the_same_approval(capsys, stage, probe):
    candidate = ready_with(stage, "3.9")
    root = make_root(stage)
    approve(stage, root, candidate)
    code, body, _ = deploy(capsys, stage, root)
    assert code == 0, body
    assert body["deployment"]["journal_state"] == "committed"
    assert body["preview"]["host_python"]["status"] == "ok"
    assert sorted(listdir(root)) == [stage.alias]


def test_a_candidate_with_no_declared_minimum_is_not_probed_and_is_said_not_checked(
    capsys, stage, probe
):
    ready_with(stage, None)
    root = make_root(stage)
    code, body, _ = deploy(capsys, stage, root, "--preview")
    assert code == 0, body
    assert probe["calls"] == 0
    assert body["preview"]["host_python"]["status"] == "not_declared"
    code, out, _ = run_command(
        capsys, *stage.convert_args("deploy", "--target-root", str(root), "--preview")
    )
    assert code == 0 and "declares no minimum" in out and "not checked" in out


def test_the_table_says_the_minimum_and_the_python_found(capsys, stage, probe):
    ready_with(stage, "3.9")
    probe["answer"] = {"found": "3.9.6", "reason": None}
    root = make_root(stage)
    code, out, _ = run_command(
        capsys, *stage.convert_args("deploy", "--target-root", str(root), "--preview")
    )
    assert code == 0
    assert "needs Python 3.9 or newer" in out and "3.9.6" in out and "ok" in out


def test_the_approval_dialog_does_not_ask_python_for_anything(capsys, stage, probe):
    candidate = ready_with(stage, "3.9")
    root = make_root(stage)
    approve(stage, root, candidate)  # the same approval as an application with no check at all
    assert probe["calls"] == 0
