# ruff: noqa: E501
"""AT-0401-09, 10, 13: ``convert validate`` with the real Docker and the original skill's real runs.

The recorded outputs are those of the original csv-sales-summary skill, run once per frozen case
with Claude Code on 2026-12-17 (``docs/evidence/STEP-04-01/original-runs.json``). Everything
else is as in production: the candidate runs only in a container. An approval is recorded by a
helper that stands in for the person at the terminal; it is a test record, not anyone's approval.
"""

import json

import pytest

from scriptfy import isolated_run, staging, validation_ledger
from tests.conftest import REPO_ROOT
from tests.provenance_helpers import run_command, run_json
from tests.staging_helpers import CANDIDATE_SOURCE, Stage, put_manifest, write

pytestmark = pytest.mark.docker

RUN = "scripts/run.py"
SOURCE = (CANDIDATE_SOURCE / RUN).read_text(encoding="utf-8")
RECORDED = REPO_ROOT / "docs" / "evidence" / "STEP-04-01" / "original-runs.json"
SORT = "key=lambda name: (-groups[name][2], name)"


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


def seal(stage: Stage) -> str:
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["problems_total"] == 0 and report["sealed"]
    return report["candidate_hash"]


def approve(stage: Stage) -> str:
    candidate = seal(stage)
    stage.grant(stage.digest, operation="validate", candidate_hash=candidate)
    return candidate


def install(stage: Stage, source: str) -> None:
    write(stage.folder, RUN, source)
    put_manifest(stage.folder, stage.fresh_manifest())


def recorded_original(stage: Stage) -> str:
    """The real recorded runs, written as an ``original-results.json`` for this plan."""
    data = json.loads(RECORDED.read_text())
    record = stage.frozen_record()
    runs = [
        {
            k: r[k]
            for k in (
                "case_id",
                "input_sha256",
                "output_text",
                "is_error",
                "cost_usd",
                "duration_ms",
            )
        }
        for r in data["runs"]
    ]
    body = {
        "schema_version": 1,
        "plan_hash": record["plan_hash"],
        "source_hash": record["plan"]["source"]["source_hash"],
        "executed_at": "2026-12-17T01:02:03Z",
        "tool": "claude-code 2.1.333",
        "model": "sonnet",
        "runs": runs,
    }
    path = stage.base / "original-results.json"
    path.write_text(json.dumps(body))
    return str(path)


def validate(capsys, stage: Stage, original: str | None = None):
    extra = ["--original-results", original] if original else []
    return run_json(capsys, *stage.convert_args("validate", *extra))


def test_the_recorded_runs_are_the_originals_for_the_eight_frozen_cases(stage):
    data = json.loads(RECORDED.read_text())
    cases = isolated_run.load_cases(stage.frozen_record(), stage.cases)
    assert [r["case_id"] for r in data["runs"]] == [c["id"] for c in cases]
    assert [r["input_sha256"] for r in data["runs"]] == [c["input_sha256"] for c in cases]
    assert all(r["is_error"] is False for r in data["runs"]) and data["spent_usd"] < 2.0


def test_the_first_candidate_is_validated_against_the_real_recorded_originals(capsys, stage):
    candidate = approve(stage)
    code, data, err = validate(capsys, stage, recorded_original(stage))
    assert code == 0, (data, err)
    assert (
        data["verdict"] == "pass"
        and data["state"] == "VALIDATED"
        and data["candidate_hash"] == candidate
    )
    assert [g["id"] for g in data["gates"] if not g["passed"]] == []
    assert data["summary"]["cases_passed"] == 8 and data["summary"]["independent_passed"] == 3
    assert data["summary"]["critical_passed"] == 10
    assert data["summary"]["original_cases_passed"] + data["summary"]["original_cases_failed"] == 8
    assert data["summary"]["equivalent_cases"] == data["summary"]["original_cases_passed"]
    assert data["host_execution"] is False and data["approval"] == {"consumed": True}
    (record,) = validation_ledger.read(stage.layout.state).records
    assert record["verdict"] == "pass" and record["cases_passed"] == 8


def test_the_text_report_of_a_real_validation_fits_and_lists_every_case(capsys, stage):
    approve(stage)
    code, out, _ = run_command(
        capsys, *stage.convert_args("validate", "--original-results", recorded_original(stage))
    )
    assert code == 0 and "Result: PASS" in out and len(out.encode()) < 16 * 1024
    for name in ("csv-01-normal", "csv-07-independent-negative", "G01", "G09", "R10"):
        assert name in out


def test_without_the_original_runs_a_real_pass_is_incomplete(capsys, stage):
    approve(stage)
    code, data, _ = validate(capsys, stage)
    assert code == 4 and data["verdict"] == "incomplete" and data["summary"]["cases_passed"] == 8


def test_a_wrong_candidate_fails_then_a_fixed_one_is_validated(capsys, stage):
    original = recorded_original(stage)
    install(stage, SOURCE.replace(SORT, "key=lambda name: (groups[name][2], name)"))
    wrong = approve(stage)
    code, data, _ = validate(capsys, stage, original)
    assert code == 4 and data["verdict"] == "fail" and data["state"] is None
    assert data["summary"]["cases_passed"] < 8
    assert {g["id"] for g in data["gates"] if not g["passed"]} >= {"G01", "G02"}
    assert data["ledger"] == data["ledger"] | {"fails": 1, "retries_left": 2, "stopped": False}
    install(stage, SOURCE)
    fixed = approve(stage)
    assert fixed != wrong
    code, data, _ = validate(capsys, stage, original)
    assert code == 0 and data["state"] == "VALIDATED"
    verdicts = [r["verdict"] for r in validation_ledger.read(stage.layout.state).records]
    assert verdicts == ["fail", "pass"]


def test_after_two_fixes_that_fail_the_work_stops_and_no_container_is_started(capsys, stage):
    original = recorded_original(stage)
    breaks = [  # three different mistakes, each caught by the frozen cases
        (SORT, "key=lambda name: (groups[name][2], name)"),
        ("quantity_all += count", "quantity_all += count + 1"),
        ("EXIT_ERROR = 2", "EXIT_ERROR = 1"),
    ]
    for n, (old, new) in enumerate(breaks):
        install(stage, SOURCE.replace(old, new))
        approve(stage)
        code, data, _ = validate(capsys, stage, original)
        assert code == 4 and data["verdict"] == "fail", (n, data["verdict"])
    assert data["ledger"] == data["ledger"] | {"fails": 3, "stopped": True, "retries_left": 0}
    install(stage, SOURCE)
    candidate = approve(stage)  # the right candidate, and a fresh approval
    code, data, _ = validate(capsys, stage, original)
    assert code == 4 and data["stopped"]["code"] == "retries_exhausted"
    assert data["executed"] is False and data["approval"] == {"consumed": False}
    assert data["candidate_hash"] == candidate
    assert len(validation_ledger.read(stage.layout.state).records) == 3
