# ruff: noqa: E501
"""AT-0402-09, 10, 11: ``scriptfy convert benchmark`` (design section 12).

The command reads a results file that someone recorded and judges it. It needs neither a model
nor Docker nor an approval, and these tests prove that by making every way of starting a
program fail. What the tests stand in for is the person who ran ``run_benchmark.py`` (the file)
and the earlier validation (a ``pass`` record written by the ledger's own function).
"""

import json
import stat

import pytest

from scriptfy import benchmark_ledger, plan, staging, validation_ledger
from tests.provenance_helpers import run_command, run_json
from tests.staging_helpers import CANDIDATE_SOURCE, Stage, put_manifest, write
from tests.unit import test_benchmark as ub

RUN = "scripts/run.py"
SOURCE = (CANDIDATE_SOURCE / RUN).read_text(encoding="utf-8")
KIB16 = 16 * 1024


@pytest.fixture
def stage(tmp_path, monkeypatch) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    s.install()

    def forbidden(*a, **k):
        raise AssertionError("this command must not start any program")

    import subprocess

    for name in ("run", "Popen", "check_output", "check_call", "call"):
        monkeypatch.setattr(subprocess, name, forbidden)
    return s


def seal(stage: Stage) -> str:
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["sealed"] and report["problems_total"] == 0
    return report["candidate_hash"]


def validated(stage: Stage, candidate: str | None = None) -> str:
    """Seal the candidate and write the ``pass`` the benchmark rests on."""
    candidate = candidate or seal(stage)
    validation_ledger.record(
        stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest,
        candidate_hash=candidate, verdict="pass", gates_failed=[], cases_passed=8,
        cases_total=8, original_hash=None, evaluation_hash="sha256:" + "e" * 64,
    )  # fmt: skip
    return candidate


def results_file(stage: Stage, candidate_hash: str, name="benchmark-results.json", **kw) -> str:
    kw.setdefault("plan_hash", stage.digest)
    body = ub.results(candidate_hash=candidate_hash, **kw)
    path = stage.base / name
    path.write_text(json.dumps(body))
    return str(path)


def bench(capsys, stage: Stage, path: str, *extra: str):
    return run_json(capsys, *stage.convert_args("benchmark", "--results", path, *extra))


def verdicts(stage: Stage) -> list[dict]:
    store = benchmark_ledger.read(stage.layout.state)
    return store.records if store.status == "ok" else []


def test_a_candidate_that_cuts_tokens_is_ready_and_nothing_else_is_used(capsys, stage):
    cand = validated(stage)
    code, body, _ = bench(capsys, stage, results_file(stage, cand, original=20000, candidate=14000))
    assert code == 0, body
    assert (body["command"], body["verdict"], body["state"]) == ("benchmark", "pass", "READY")
    assert body["ledger"]["recorded"] is True and body["approval"] == {"consumed": False}
    assert body["executed"] is False and body["host_execution"] is False
    assert body["criteria"]["tokens"]["percent"] == "30.00"
    (record,) = verdicts(stage)
    assert record["verdict"] == "pass" and record["candidate_hash"] == cand
    assert record["token_reduction_percent"] == "30.00" and record["reasons"] == []  # noqa: S105
    validations = validation_ledger.read(stage.layout.state).records
    assert benchmark_ledger.ready(verdicts(stage), validations, stage.skill_id, stage.digest, cand)


def test_a_candidate_that_is_not_good_enough_is_held_with_exit_4(capsys, stage):
    cand = validated(stage)
    code, body, _ = bench(capsys, stage, results_file(stage, cand, original=20000, candidate=19000))
    assert code == 4 and body["verdict"] == "hold" and body["state"] is None
    assert body["reasons"] == ["not_met"] and body["performance_status"] == "HOLD"
    (record,) = verdicts(stage)
    assert record["verdict"] == "hold"
    validations = validation_ledger.read(stage.layout.state).records
    assert not benchmark_ledger.ready(
        verdicts(stage), validations, stage.skill_id, stage.digest, cand
    )


def test_a_benchmark_that_cannot_be_verified_is_exit_7_and_never_ready(capsys, stage):
    cand = validated(stage)
    code, body, _ = bench(capsys, stage, results_file(stage, cand, reps=2))
    assert code == 7 and body["verdict"] == "unverified"
    assert body["performance_status"] == "PERFORMANCE_UNVERIFIED" and body["state"] is None
    assert verdicts(stage)[0]["verdict"] == "unverified"


def test_without_a_passing_validation_it_stops_and_writes_nothing(capsys, stage):
    cand = seal(stage)
    code, body, _ = bench(capsys, stage, results_file(stage, cand))
    assert code == 4 and body["stopped"]["code"] == "not_validated"
    assert body["executed"] is False
    assert benchmark_ledger.read(stage.layout.state).status == "absent"


def test_a_failed_validation_is_not_enough(capsys, stage):
    cand = seal(stage)
    validation_ledger.record(
        stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest,
        candidate_hash=cand, verdict="fail", gates_failed=["G01"], cases_passed=4,
        cases_total=8, original_hash=None, evaluation_hash="sha256:" + "e" * 64,
    )  # fmt: skip
    code, body, _ = bench(capsys, stage, results_file(stage, cand))
    assert code == 4 and body["stopped"]["code"] == "not_validated"
    assert verdicts(stage) == []


def test_a_candidate_changed_after_its_validation_is_not_validated(capsys, stage):
    validated(stage)
    write(stage.folder, RUN, SOURCE + "\n# changed after the validation\n")
    put_manifest(stage.folder, stage.fresh_manifest())
    changed = seal(stage)
    code, body, _ = bench(capsys, stage, results_file(stage, changed))
    assert code == 4 and body["stopped"]["code"] == "not_validated"
    assert body["candidate_hash"] == changed


def test_an_unsealed_candidate_stops(capsys, stage):
    cand = validated(stage)
    write(stage.folder, RUN, SOURCE + "\n# not sealed\n")
    code, body, _ = bench(capsys, stage, results_file(stage, cand))
    assert code == 4 and body["stopped"]["code"] == "candidate_not_ready"
    assert verdicts(stage) == []


def test_results_for_another_candidate_are_a_change_and_exit_6(capsys, stage):
    validated(stage)
    path = results_file(stage, "sha256:" + "9" * 64)
    code, out, err = run_command(capsys, *stage.convert_args("benchmark", "--results", path))
    assert code == 6 and "another candidate" in err + out
    assert verdicts(stage) == []


def test_results_for_another_plan_exit_6_and_nothing_is_recorded(capsys, stage):
    cand = validated(stage)
    path = results_file(stage, cand, plan_hash="sha256:" + "8" * 64)
    code, out, err = run_command(capsys, *stage.convert_args("benchmark", "--results", path))
    assert code == 6 and "another plan" in err + out
    assert verdicts(stage) == []


@pytest.mark.parametrize(
    "write_file",
    [
        lambda p: p.write_text("not json"),
        lambda p: p.write_text("[]"),
        lambda p: p.write_text(json.dumps({"schema_version": 1})),
        lambda p: p.write_bytes(b"\xff\xfe"),
    ],
)
def test_a_results_file_that_is_wrong_is_exit_2_and_nothing_is_recorded(capsys, stage, write_file):
    validated(stage)
    path = stage.base / "bad.json"
    write_file(path)
    code, out, err = run_command(capsys, *stage.convert_args("benchmark", "--results", str(path)))
    assert code == 2 and "benchmark" in err
    assert verdicts(stage) == []


def test_a_missing_results_file_or_option_is_exit_2(capsys, stage):
    validated(stage)
    code, _, err = run_command(
        capsys, *stage.convert_args("benchmark", "--results", str(stage.base / "nope.json"))
    )
    assert code == 2 and "nope.json" in err
    code, _, _ = run_command(capsys, *stage.convert_args("benchmark"))
    assert code == 2


def test_a_tampered_ledger_stops_before_anything_is_judged(capsys, stage):
    cand = validated(stage)
    path = results_file(stage, cand, candidate=14000, original=20000)
    ok, _, _ = bench(capsys, stage, path)
    assert ok == 0
    ledger_path = stage.layout.state / benchmark_ledger.STORE_FILE
    data = json.loads(ledger_path.read_text())
    data["records"][0]["verdict"] = "hold"
    ledger_path.write_text(json.dumps(data))
    ledger_path.chmod(0o600)
    before = ledger_path.read_bytes()
    code, body, err = bench(capsys, stage, path)
    assert code == 6 and "benchmarks.json" in err
    assert ledger_path.read_bytes() == before


def test_a_tampered_validation_ledger_is_not_trusted_either(capsys, stage):
    cand = validated(stage)
    path = results_file(stage, cand)
    ledger_path = stage.layout.state / validation_ledger.STORE_FILE
    data = json.loads(ledger_path.read_text())
    data["records"][0]["cases_passed"] = 1
    ledger_path.write_text(json.dumps(data))
    ledger_path.chmod(0o600)
    code, _, err = bench(capsys, stage, path)
    assert code == 6 and "validations.json" in err
    assert verdicts(stage) == []


def test_a_changed_frozen_plan_is_exit_6(capsys, stage):
    cand = validated(stage)
    path = results_file(stage, cand)
    frozen = stage.frozen
    text = frozen.read_text()
    assert '"ordered_arrays": true' in text
    frozen.write_text(text.replace('"ordered_arrays": true', '"ordered_arrays": false', 1))
    code, _, err = bench(capsys, stage, path)
    assert code == 6
    assert verdicts(stage) == []


def test_the_answer_is_small_and_never_holds_what_the_model_wrote(capsys, stage):
    cand = validated(stage)
    secret = "MODEL-SAID-THIS-SECRET-TEXT"  # noqa: S105

    def speak(sessions):
        sessions[1]["output_text"] = secret
        sessions[3]["output_text"] = "\x1b[31m" + secret

    path = results_file(stage, cand, mutate=speak)
    code, out, _ = run_command(
        capsys, *stage.convert_args("benchmark", "--results", path, "--format", "json")
    )
    assert len(out.encode()) <= KIB16 and secret not in out
    code, out, _ = run_command(capsys, *stage.convert_args("benchmark", "--results", path))
    assert len(out.encode()) <= KIB16 and secret not in out and "\x1b" not in out
    assert "HOLD" in out and "quality" in out.lower()


def test_the_table_names_the_verdict_the_numbers_and_what_is_missing(capsys, stage):
    cand = validated(stage)
    code, out, _ = run_command(
        capsys,
        *stage.convert_args(
            "benchmark", "--results", results_file(stage, cand, original=20000, candidate=14000)
        ),
    )
    assert code == 0
    for word in ("READY", "30.00", "total_tokens", "median", "Break-even", "N/A", "alternat"):
        assert word in out, word


def test_the_report_files_are_private_new_and_the_same_as_the_answer(capsys, stage):
    cand = validated(stage)
    path = results_file(stage, cand, original=20000, candidate=14000)
    folder = stage.base / "report"
    code, body, _ = bench(capsys, stage, path, "--report-dir", str(folder))
    assert code == 0
    for name in ("comparison.json", "comparison.md"):
        assert stat.S_IMODE((folder / name).stat().st_mode) == 0o600
    saved = json.loads((folder / "comparison.json").read_text())
    assert saved["evaluation_hash"] == body["evaluation_hash"] and saved["verdict"] == "pass"
    assert "READY" in (folder / "comparison.md").read_text()
    again, _, err = run_command(
        capsys, *stage.convert_args("benchmark", "--results", path, "--report-dir", str(folder))
    )
    assert again == 2 and "overwrite" in err
    assert len(verdicts(stage)) == 1  # the refused run recorded nothing


@pytest.mark.parametrize("kind", ["file", "link"])
def test_a_report_folder_that_is_not_a_plain_folder_is_refused_before_judging(capsys, stage, kind):
    cand = validated(stage)
    path = results_file(stage, cand)
    target = stage.base / "report"
    if kind == "file":
        target.write_text("x")
    else:
        real = stage.base / "real"
        real.mkdir()
        target.symlink_to(real)
    code, _, err = run_command(
        capsys, *stage.convert_args("benchmark", "--results", path, "--report-dir", str(target))
    )
    assert code == 2 and verdicts(stage) == []


def test_two_verdicts_are_chained_and_the_latest_one_counts(capsys, stage):
    cand = validated(stage)
    assert bench(capsys, stage, results_file(stage, cand, original=20000, candidate=19000))[0] == 4
    assert bench(capsys, stage, results_file(stage, cand, original=20000, candidate=14000))[0] == 0
    first, second = verdicts(stage)
    assert second["prev"] == first["hash"] and (first["verdict"], second["verdict"]) == (
        "hold",
        "pass",
    )


def test_the_command_does_not_change_the_candidate_the_skill_or_the_approvals(capsys, stage):
    from scriptfy import approvals

    cand = validated(stage)
    before_tree, before_original = stage.folder.stat().st_mtime_ns, stage.original_tree()
    before_approvals = approvals.read(stage.layout.state).records
    bench(capsys, stage, results_file(stage, cand, original=20000, candidate=14000))
    assert stage.original_tree() == before_original
    assert approvals.read(stage.layout.state).records == before_approvals
    assert staging.inspect(stage.folder, stage.frozen_record(), [])["candidate_hash"] == cand
    assert stage.folder.stat().st_mtime_ns == before_tree
    assert plan.read_frozen(stage.frozen)["plan_hash"] == stage.digest


def test_a_file_for_this_candidate_with_a_broken_part_is_exit_2(capsys, stage):
    cand = validated(stage)
    path = results_file(stage, cand, conditions=5)
    code, out, err = run_command(capsys, *stage.convert_args("benchmark", "--results", path))
    assert code == 2 and "conditions" in err
    assert verdicts(stage) == []
