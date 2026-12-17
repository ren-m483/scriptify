# ruff: noqa: E501
"""AT-0401-08, 10, 11, 12: ``scriptfy convert validate`` (design section 11).

These tests use a fake ``docker`` program that runs nothing, and replace only the step that
would run the cases (``isolated_run.run_all``) with recorded case results; everything else is
the real command: the gates before a run, the approval, reading the candidate and the cases,
the judgement, the ledger and the exit codes. The runs in a real container are in
``test_validate_docker.py``. An approval is recorded by a helper that stands in for the person
at the terminal; it is a test record, not anyone's approval.
"""

import json

import pytest

from scriptfy import approvals, isolated_run, plan, staging, validation, validation_ledger
from tests.fake_docker import FakeDocker
from tests.provenance_helpers import run_command, run_json
from tests.staging_helpers import CANDIDATE_SOURCE, SKILL_REL, Stage, put_manifest, write

RUN = "scripts/run.py"
SOURCE = (CANDIDATE_SOURCE / RUN).read_text(encoding="utf-8")
KIB16 = 16 * 1024


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


@pytest.fixture
def fake(tmp_path, monkeypatch):
    def make(**config) -> FakeDocker:
        import tests.unit.test_runner as unit

        config.setdefault("stdout", json.dumps(unit.GOOD_PROBE))
        made = FakeDocker(tmp_path / "bin", **config)
        monkeypatch.setenv("PATH", str(made.folder))
        return made

    return make


def seal(stage: Stage) -> str:
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["sealed"] and report["problems_total"] == 0
    return report["candidate_hash"]


def grant(stage: Stage, candidate: str, **kw) -> dict:
    return stage.grant(stage.digest, operation="validate", candidate_hash=candidate, **kw)


def used(stage: Stage) -> int:
    return len(
        [
            r
            for r in approvals.read(stage.layout.state).records
            if r["kind"] == "consumption" and r["operation"] == "validate"
        ]
    )


def ledger_records(stage: Stage) -> list[dict]:
    return validation_ledger.read(stage.layout.state).records


def original_file(stage: Stage, output=None, **top) -> str:
    """Write an ``original-results.json`` for the stage's plan and return its path."""
    record = stage.frozen_record()
    cases = isolated_run.load_cases(record, stage.cases)
    runs = [
        {
            "case_id": c["id"],
            "input_sha256": c["input_sha256"],
            "output_text": json.dumps(c["expected"]) if output is None else output(c),
            "is_error": False,
            "cost_usd": 0.05,
            "duration_ms": 8000,
        }
        for c in cases
    ]
    body = {
        "schema_version": 1,
        "plan_hash": record["plan_hash"],
        "source_hash": record["plan"]["source"]["source_hash"],
        "executed_at": "2026-12-17T01:02:03Z",
        "tool": "claude-code 2.1.333",
        "model": "sonnet",
        "runs": runs,
    } | top
    path = stage.base / "original-results.json"
    path.write_text(json.dumps(body))
    return str(path)


def case_row(case: dict, *, passed=True, **change) -> dict:
    row = {
        "id": case["id"],
        "independent": case["independent"],
        "category": case["category"],
        "passed": passed,
        "not_run": False,
        "failures": []
        if passed
        else [{"code": "result_differs", "message": "the result differs: $.row_count"}],
        "exit_code": 0 if case["expected"]["status"] == "ok" else 2,
        "seconds": 0.4,
        "stdout_bytes": 90,
        "stderr_bytes": 0,
        "stderr": "",
        "out_files": ["result.json"],
        "killed_reason": None,
        "oom_killed": False,
        "container_removed": True,
        "out_peak_bytes": 90,
        "infra_error": None,
        "result_value": case["expected"] if passed else None,
    }
    return row | change


@pytest.fixture
def cases_run(monkeypatch):
    """Replace the container step. ``cases_run(fail=..., after=..., not_run=...)`` sets it up."""
    calls: list[dict] = []

    def install(*, fail=(), after=None, not_run=()):
        def fake_run_all(
            record, cases, files, manifest, *, base_dir, env, limits=None, keep_result=False
        ):
            calls.append({"keep_result": keep_result, "cases": [c["id"] for c in cases]})
            results = []
            for c in cases:
                if c["id"] in not_run:
                    results.append(
                        case_row(
                            c,
                            passed=False,
                            not_run=True,
                            infra_error="x",
                            failures=[
                                {"code": "not_run", "message": "the candidate could not be run"}
                            ],
                            exit_code=None,
                        )
                    )
                    break
                results.append(case_row(c, passed=c["id"] not in fail))
            if after:
                after()
            return results

        monkeypatch.setattr(isolated_run, "run_all", fake_run_all)
        return calls

    return install


def validate(capsys, stage: Stage, *extra: str):
    return run_json(capsys, *stage.convert_args("validate", *extra))


def ready(stage: Stage) -> str:
    candidate = seal(stage)
    grant(stage, candidate)
    return candidate


def change_candidate(stage: Stage, n: int) -> str:
    write(stage.folder, RUN, SOURCE + f"\n# fix {n}\n")
    put_manifest(stage.folder, stage.fresh_manifest())  # a new candidate is sealed afresh
    candidate = seal(stage)
    grant(stage, candidate)
    return candidate


# --- the verdicts


def test_a_candidate_that_passes_everything_is_validated(capsys, stage, fake, cases_run):
    candidate = ready(stage)
    fake()
    calls = cases_run()
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert code == 0, data
    assert data["verdict"] == "pass" and data["state"] == "VALIDATED" and data["changed"] is False
    assert data["candidate_hash"] == candidate and data["host_execution"] is False
    assert [g["id"] for g in data["gates"] if not g["passed"]] == []
    assert data["summary"]["cases_passed"] == 8 and data["summary"]["equivalent_cases"] == 8
    assert data["approval"] == {"consumed": True} and used(stage) == 1
    assert calls[0]["keep_result"] is True and len(calls[0]["cases"]) == 8
    (record,) = ledger_records(stage)
    assert record["verdict"] == "pass" and record["candidate_hash"] == candidate
    assert record["original_hash"] == data["original"]["hash"]
    assert "READY" not in {data["state"], data["verdict"]}


def test_without_the_original_results_the_candidate_is_not_validated(
    capsys, stage, fake, cases_run
):
    ready(stage)
    fake()
    cases_run()
    code, data, _ = validate(capsys, stage)
    assert code == 4
    assert data["verdict"] == "incomplete" and data["state"] is None
    assert [g["id"] for g in data["gates"] if not g["passed"]] == ["G09"]
    assert (
        data["original"]["usable"] is False
        and "no original" in data["original"]["problems"][0].lower()
    )
    assert any("original" in step for step in data["next_steps"])
    assert [r["verdict"] for r in ledger_records(stage)] == ["incomplete"]


def test_original_results_for_another_plan_are_refused_and_the_verdict_is_incomplete(
    capsys, stage, fake, cases_run
):
    ready(stage)
    fake()
    cases_run()
    path = original_file(stage, plan_hash="sha256:" + "0" * 64)
    code, data, _ = validate(capsys, stage, "--original-results", path)
    assert code == 4 and data["verdict"] == "incomplete"
    assert data["original"]["usable"] is False and "another plan" in data["original"]["problems"][0]


def test_a_failing_case_fails_the_validation_and_is_recorded(capsys, stage, fake, cases_run):
    candidate = ready(stage)
    fake()
    cases_run(fail={"csv-05-bad-quantity"})
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert code == 4 and data["verdict"] == "fail" and data["state"] is None
    failed = [g["id"] for g in data["gates"] if not g["passed"]]
    assert "G01" in failed and "G02" in failed
    row = next(r for r in data["rows"] if r["id"] == "csv-05-bad-quantity")
    assert row["candidate"] == "fail" and row["failures"][0]["code"] == "result_differs"
    (record,) = ledger_records(stage)
    assert record["verdict"] == "fail" and record["candidate_hash"] == candidate
    assert "G01" in record["gates_failed"] and record["cases_passed"] == 7
    assert data["ledger"]["retries_left"] == 2 and data["ledger"]["stopped"] is False
    assert any("hash must change" in step or "fix" in step.lower() for step in data["next_steps"])


def test_a_wrong_original_does_not_fail_a_correct_candidate(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    cases_run()

    def output(c):
        return (
            "I could not do this"
            if c["id"] == "csv-03-quoted-unicode-ties"
            else json.dumps(c["expected"])
        )

    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage, output))
    assert code == 0 and data["verdict"] == "pass"
    assert (
        data["summary"]["original_cases_failed"] == 1 and data["summary"]["equivalent_cases"] == 7
    )


def test_a_case_that_could_not_be_run_is_exit_7_and_not_a_failed_attempt(
    capsys, stage, fake, cases_run
):
    ready(stage)
    fake()
    cases_run(not_run={"csv-02-header-only"})
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert code == 7 and data["verdict"] == "incomplete"
    (record,) = ledger_records(stage)
    assert record["verdict"] == "incomplete"
    assert (
        validation_ledger.standing(ledger_records(stage), stage.skill_id, stage.digest)["fails"]
        == 0
    )


# --- the retries (AT-08-07)


def test_after_two_fixes_that_fail_the_third_failure_stops_the_work(capsys, stage, fake, cases_run):
    fake()
    calls = cases_run(fail={"csv-01-normal"})
    original = original_file(stage)
    ready(stage)
    assert validate(capsys, stage, "--original-results", original)[0] == 4
    change_candidate(stage, 1)
    code, data, _ = validate(capsys, stage, "--original-results", original)
    assert code == 4 and data["ledger"]["retries_left"] == 1
    change_candidate(stage, 2)
    code, data, _ = validate(capsys, stage, "--original-results", original)
    assert code == 4 and data["ledger"] == data["ledger"] | {
        "retries_left": 0,
        "stopped": True,
        "fails": 3,
    }
    assert any("stop" in step.lower() for step in data["next_steps"])
    runs_before, approvals_before = len(calls), used(stage)
    change_candidate(stage, 3)  # a fourth, fixed candidate, with its own approval
    code, data, _ = validate(capsys, stage, "--original-results", original)
    assert code == 4 and data["stopped"]["code"] == "retries_exhausted"
    assert data["approval"] == {"consumed": False} and data["executed"] is False
    assert len(calls) == runs_before and used(stage) == approvals_before
    assert len(ledger_records(stage)) == 3


def test_the_same_candidate_is_not_run_again_after_it_failed(capsys, stage, fake, cases_run):
    fake()
    calls = cases_run(fail={"csv-01-normal"})
    original = original_file(stage)
    candidate = ready(stage)
    assert validate(capsys, stage, "--original-results", original)[0] == 4
    grant(stage, candidate)  # a new approval for the very same candidate
    before = len(calls)
    code, data, _ = validate(capsys, stage, "--original-results", original)
    assert code == 4 and data["stopped"]["code"] == "same_candidate_failed"
    assert len(calls) == before and data["approval"] == {"consumed": False}


def test_a_fixed_candidate_that_passes_is_validated_after_a_failure(capsys, stage, fake, cases_run):
    fake()
    cases_run(fail={"csv-01-normal"})
    original = original_file(stage)
    ready(stage)
    assert validate(capsys, stage, "--original-results", original)[0] == 4
    cases_run()  # the fix works
    candidate = change_candidate(stage, 1)
    code, data, _ = validate(capsys, stage, "--original-results", original)
    assert code == 0 and data["state"] == "VALIDATED"
    standing = validation_ledger.standing(ledger_records(stage), stage.skill_id, stage.digest)
    assert standing["validated"] == [candidate] and standing["fails"] == 1


def test_an_incomplete_run_can_be_repeated_with_the_same_candidate(capsys, stage, fake, cases_run):
    fake()
    cases_run()
    candidate = ready(stage)
    assert validate(capsys, stage)[0] == 4  # no original results yet
    grant(stage, candidate)
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert code == 0 and data["verdict"] == "pass"


def test_a_ledger_that_was_tampered_with_stops_before_anything_runs(capsys, stage, fake, cases_run):
    fake()
    calls = cases_run(fail={"csv-01-normal"})
    original = original_file(stage)
    ready(stage)
    assert validate(capsys, stage, "--original-results", original)[0] == 4
    path = stage.layout.state / validation_ledger.STORE_FILE
    data = json.loads(path.read_text())
    data["records"][0]["verdict"] = "pass"
    data["records"][0]["gates_failed"] = []
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    change_candidate(stage, 1)
    before = len(calls)
    code, _, err = run_command(
        capsys, *stage.convert_args("validate", "--original-results", original)
    )
    assert code == 6 and "validations.json" in err and "chain" in err
    assert len(calls) == before and used(stage) == 1


# --- the gates before a run are those of `convert run`


def test_without_an_approval_validation_is_refused(capsys, stage, fake, cases_run):
    seal(stage)
    fake()
    calls = cases_run()
    code, data, _ = validate(capsys, stage)
    assert code == 3 and "--operation validate" in " ".join(data["next_steps"])
    assert "convert validate" in " ".join(data["next_steps"])
    assert calls == [] and used(stage) == 0 and ledger_records(stage) == []


def test_an_unsealed_candidate_is_not_validated(capsys, stage, fake, cases_run):
    fake()
    calls = cases_run()
    code, data, _ = validate(capsys, stage)
    assert code == 4 and data["stopped"]["code"] == "candidate_not_ready" and calls == []


def test_without_docker_validation_is_blocked_and_the_approval_is_kept(
    capsys, stage, tmp_path, monkeypatch, cases_run
):
    ready(stage)
    empty = tmp_path / "nothing"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    calls = cases_run()
    code, data, _ = validate(capsys, stage)
    assert code == 5 and data["stopped"]["code"] == "environment_blocked"
    assert used(stage) == 0 and calls == [] and ledger_records(stage) == []


def test_a_plan_the_runner_cannot_judge_stops_with_exit_8(capsys, tmp_path, monkeypatch):
    s = Stage(tmp_path)
    s.document["contract"]["allowed_domains"] = ["example.com"]
    s.rewrite(s.document)
    s.freeze()
    empty = tmp_path / "nothing"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    code, data, _ = run_json(capsys, *s.convert_args("validate"))
    assert (
        code == 8
        and data["stopped"]["code"] == "plan_unsupported"
        and data["command"] == "validate"
    )


def test_a_changed_case_file_stops_with_exit_6_and_runs_nothing(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    calls = cases_run()
    victim = stage.cases / "csv-01-normal" / "input.csv"
    victim.write_text(victim.read_text() + "tampered\n")
    code, _, err = run_command(capsys, *stage.convert_args("validate"))
    assert code == 6 and "changed" in err and calls == [] and used(stage) == 0


@pytest.mark.parametrize("what", ["missing", "directory", "huge", "link"])
def test_an_original_results_path_that_cannot_be_read_is_an_input_error_and_nothing_is_used(
    capsys, stage, fake, cases_run, what
):
    ready(stage)
    fake()
    calls = cases_run()
    path = stage.base / "orig.json"
    if what == "directory":
        path.mkdir()
    elif what == "huge":
        path.write_bytes(b" " * (validation.MAX_ORIGINAL_BYTES + 10))
    elif what == "link":
        target = stage.base / "real.json"
        target.write_text("{}")
        path.symlink_to(target)
    code, _, err = run_command(
        capsys, *stage.convert_args("validate", "--original-results", str(path))
    )
    assert code == 2 and "original" in err and calls == [] and used(stage) == 0


# --- nothing may move during a run (AT-08-06)


def test_the_original_skill_and_the_frozen_files_are_the_same_after_validation(
    capsys, stage, fake, cases_run
):
    ready(stage)
    fake()
    cases_run()
    before = (stage.original_tree(), {p: p.read_bytes() for p in stage.frozen_files()})
    original = original_file(stage)
    code, _, _ = validate(capsys, stage, "--original-results", original)
    assert code == 0
    assert (stage.original_tree(), {p: p.read_bytes() for p in stage.frozen_files()}) == before


def test_a_candidate_changed_during_the_run_is_not_validated(capsys, stage, fake, cases_run):
    candidate = ready(stage)
    fake()
    cases_run(after=lambda: write(stage.folder, RUN, SOURCE + "\n# changed during the run\n"))
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert (
        code == 6
        and data["verdict"] == "fail"
        and data["state"] is None
        and data["changed"] is True
    )
    assert [g["id"] for g in data["gates"] if not g["passed"]] == ["G06"]
    (record,) = ledger_records(stage)
    assert record["verdict"] == "fail" and record["gates_failed"] == ["G06"]
    assert record["candidate_hash"] == candidate


def test_a_case_file_changed_during_the_run_is_not_validated(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    victim = stage.cases / "csv-06-independent-normal" / "expected.json"

    def tamper():
        victim.write_text(victim.read_text().replace("ok", "ok "))

    cases_run(after=tamper)
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert code == 6 and data["verdict"] == "fail" and data["state"] is None
    assert "G04" in [g["id"] for g in data["gates"] if not g["passed"]]


def test_the_frozen_plan_changed_during_the_run_is_not_validated(capsys, stage, fake, cases_run):
    ready(stage)
    fake()

    def tamper():
        text = stage.frozen.read_text()
        assert '"ordered_arrays": true' in text
        stage.frozen.write_text(text.replace('"ordered_arrays": true', '"ordered_arrays": false'))

    cases_run(after=tamper)
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert code == 6 and data["state"] is None
    assert "G04" in [g["id"] for g in data["gates"] if not g["passed"]]


def test_the_original_skill_changed_during_the_run_is_not_validated(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    skill = stage.layout.personal / SKILL_REL / "SKILL.md"

    def tamper():
        skill.write_text(skill.read_text() + "\nChanged while the candidate was being validated.\n")

    cases_run(after=tamper)
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert code == 6 and data["verdict"] == "fail" and data["state"] is None
    assert "G05" in [g["id"] for g in data["gates"] if not g["passed"]]
    assert (
        validation_ledger.standing(ledger_records(stage), stage.skill_id, stage.digest)["validated"]
        == []
    )


# --- what is printed (AT-0401-12)


def test_the_text_report_has_the_verdict_the_gates_and_every_case(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    cases_run(fail={"csv-05-bad-quantity"})
    code, out, _ = run_command(
        capsys, *stage.convert_args("validate", "--original-results", original_file(stage))
    )
    assert code == 4 and "Result: FAIL" in out
    for name in (
        "G01",
        "G09",
        "csv-05-bad-quantity",
        "csv-08-independent-three-decimals",
        "R04",
        "K02",
    ):
        assert name in out
    assert "READY" not in out.replace("not READY", "") and len(out.encode()) < KIB16
    assert "The one-time approval was used up" in out


def test_the_text_report_of_a_pass_says_validated_and_not_ready(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    cases_run()
    code, out, _ = run_command(
        capsys, *stage.convert_args("validate", "--original-results", original_file(stage))
    )
    assert code == 0 and "Result: PASS" in out and "VALIDATED" in out
    assert "READY" not in out.replace("not READY", "") and "performance" in out.lower()


def test_hostile_text_in_the_originals_output_is_never_printed_raw(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    cases_run()

    def output(c):
        return "\x1b[2J\x1b]0;pwned\x07 sk-ant-api03-" + "x" * 40 + " " + "Z" * 9000

    code, out, _ = run_command(
        capsys, *stage.convert_args("validate", "--original-results", original_file(stage, output))
    )
    assert code == 0  # the original being wrong does not fail the candidate
    assert (
        "\x1b" not in out
        and "\x07" not in out
        and "sk-ant" not in out
        and "ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ" not in out
    )
    assert len(out.encode()) < KIB16


def test_the_json_report_fits_in_16_kib(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    cases_run(
        fail={
            c
            for c in (
                "csv-01-normal",
                "csv-02-header-only",
                "csv-03-quoted-unicode-ties",
                "csv-04-missing-column",
            )
        }
    )
    _, out, _ = run_command(
        capsys,
        *stage.convert_args(
            "validate", "--format", "json", "--original-results", original_file(stage)
        ),
    )
    assert len(out.encode()) < KIB16 and json.loads(out)["verdict"] == "fail"


def test_validation_reports_that_nothing_ran_on_the_host(capsys, stage, fake, cases_run):
    ready(stage)
    fake()
    cases_run()
    code, data, _ = validate(capsys, stage, "--original-results", original_file(stage))
    assert code == 0 and data["host_execution"] is False and data["executed"] is True
    assert plan.plan_hash(stage.document) == stage.digest
