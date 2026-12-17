# ruff: noqa: E501
"""AT-0304-04..06: the first candidate on every frozen case, and candidates made wrong on purpose.

Everything that runs, runs in a container (``runner.execute``). The cases, the candidate and
the plan are copies in a temporary folder. The expected results are never given to the
candidate: they stay on the host and are compared there.
"""

import json

import pytest

from scriptfy import casecheck, isolated_run, runner, staging
from tests.docker_helpers import client_env
from tests.staging_helpers import CANDIDATE_SOURCE, Stage, write

pytestmark = pytest.mark.docker

RUN = "scripts/run.py"
SOURCE = (CANDIDATE_SOURCE / RUN).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def module_stage(tmp_path_factory) -> Stage:
    s = Stage(tmp_path_factory.mktemp("isolated"))
    s.freeze()
    s.install()
    return s


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


def sealed(stage: Stage):
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["problems_total"] == 0 and report["sealed"]
    files, manifest = isolated_run.read_candidate(stage.folder, report)
    return record, files, manifest


def run_all(stage: Stage, record, files, manifest, limits=None):
    cases = isolated_run.load_cases(record, stage.cases)
    return cases, isolated_run.run_all(
        record, cases, files, manifest, base_dir=stage.layout.state / "runs",
        env=client_env(), limits=limits,
    )  # fmt: skip


# --- AT-0304-04: the first candidate passes every case, the independent ones included


def test_the_first_candidate_passes_all_eight_cases_in_a_container(stage):
    record, files, manifest = sealed(stage)
    cases, results = run_all(stage, record, files, manifest)
    assert [r["id"] for r in results] == [c["id"] for c in cases] and len(results) == 8
    assert all(r["passed"] for r in results), [(r["id"], r["failures"]) for r in results]
    assert [r["independent"] for r in results].count(True) == 3
    assert isolated_run.summary(results, 8) == {
        "id": "K02", "stage": "isolated_run", "result": "pass", "cases_total": 8,
        "cases_passed": 8, "cases_failed": 0, "cases_not_run": 0,
    }  # fmt: skip
    for result in results:
        assert result["container_removed"] and result["killed_reason"] is None
        assert result["out_files"] == ["result.json"] and result["stderr_bytes"] == 0
        assert 0 < result["stdout_bytes"] < 400 and result["out_peak_bytes"] < 4096


def test_ok_cases_exit_0_and_error_cases_exit_2_with_the_expected_error(stage):
    record, files, manifest = sealed(stage)
    cases, results = run_all(stage, record, files, manifest)
    by_id = {r["id"]: r for r in results}
    expected = {c["id"]: c["expected"]["status"] for c in cases}
    assert {i: s for i, s in expected.items()} == {
        "csv-01-normal": "ok", "csv-02-header-only": "ok", "csv-03-quoted-unicode-ties": "ok",
        "csv-04-missing-column": "error", "csv-05-bad-quantity": "error",
        "csv-06-independent-normal": "ok", "csv-07-independent-negative": "error",
        "csv-08-independent-three-decimals": "error",
    }  # fmt: skip
    for case_id, status in expected.items():
        assert by_id[case_id]["exit_code"] == (0 if status == "ok" else 2), case_id


def test_the_expected_results_are_never_inside_the_container(stage, monkeypatch):
    record, files, manifest = sealed(stage)
    seen = []
    real = runner.execute

    def spy(files_, command, inputs, **kw):
        seen.append((files_, inputs))
        return real(files_, command, inputs, **kw)

    monkeypatch.setattr(runner, "execute", spy)
    cases, _ = run_all(stage, record, files, manifest)
    expected_texts = {json.dumps(c["expected"], sort_keys=True) for c in cases}
    for files_, inputs in seen:
        everything = b"".join(files_.values()) + b"".join(inputs.values())
        assert set(inputs) == {"request.json", "input.csv"}
        for text in expected_texts:
            assert text.encode() not in everything
        assert b"expected" not in b"".join(inputs.values())


def test_the_candidate_and_the_cases_on_the_host_are_untouched_by_the_runs(stage):
    record, files, manifest = sealed(stage)
    before_candidate = {p.name: p.read_bytes() for p in stage.folder.rglob("*") if p.is_file()}
    before_original = stage.original_tree()
    before_cases = {str(p): p.read_bytes() for p in stage.cases.rglob("*") if p.is_file()}
    run_all(stage, record, files, manifest)
    assert {
        p.name: p.read_bytes() for p in stage.folder.rglob("*") if p.is_file()
    } == before_candidate
    assert stage.original_tree() == before_original
    assert {str(p): p.read_bytes() for p in stage.cases.rglob("*") if p.is_file()} == before_cases
    assert not (stage.layout.state / "runs").exists() or not list(
        (stage.layout.state / "runs").iterdir()
    )
    assert staging.inspect(stage.folder, record, [])["sealed"] is True


# --- AT-0304-05: input that cannot be read is refused, not turned into a result


@pytest.mark.parametrize("csv_bytes", [b"\xff\xfe\x00\x00", b"\xc3\x28,\xa0\xa1\n", b"\x80"])
def test_a_csv_that_cannot_be_read_gives_no_result_file_and_exit_2(tmp_path, csv_bytes):
    result = runner.execute(
        {RUN: SOURCE.encode()},
        ["python3", "-I", RUN, "--input", "/in/request.json", "--out", "/out"],
        {"input.csv": csv_bytes, "request.json": b'{"csv_path": "/in/input.csv"}\n'},
        base_dir=tmp_path / "runs", env=client_env(),
    )  # fmt: skip
    summary = json.loads(result["stdout"])
    assert result["exit_code"] == 2 and summary["status"] == "error" and summary["artifacts"] == []
    assert result["out_files"] == {} and result["out_violations"] == []


def test_a_csv_path_that_does_not_exist_is_refused_the_same_way(tmp_path):
    result = runner.execute(
        {RUN: SOURCE.encode()},
        ["python3", "-I", RUN, "--input", "/in/request.json", "--out", "/out"],
        {"request.json": b'{"csv_path": "/in/missing.csv"}\n'},
        base_dir=tmp_path / "runs", env=client_env(),
    )  # fmt: skip
    assert result["exit_code"] == 2 and result["out_files"] == {}


def test_a_path_on_the_host_named_in_the_request_cannot_be_read(tmp_path):
    secret = tmp_path / "host-secret.csv"
    secret.write_text("date,region,product,quantity,unit_price\n2026-01-01,SECRETREGION,x,1,1.00\n")
    result = runner.execute(
        {RUN: SOURCE.encode()},
        ["python3", "-I", RUN, "--input", "/in/request.json", "--out", "/out"],
        {"request.json": json.dumps({"csv_path": str(secret)}).encode() + b"\n"},
        base_dir=tmp_path / "runs", env=client_env(),
    )  # fmt: skip
    assert result["exit_code"] == 2 and b"SECRETREGION" not in b"".join(
        result["out_files"].values()
    )
    assert b"SECRETREGION" not in result["stdout"] + result["stderr"]


# --- AT-0304-06: a candidate that is wrong in one way is caught, for the right reason

PRINT_OK = """emit(result["status"], describe(result), [RESULT_NAME])"""

MUTANTS = [
    # (name, old text, new text, the case, the failure code that must be among the failures)
    ("wrong sort order", "key=lambda name: (-groups[name][2], name)", "key=lambda name: (groups[name][2], name)", "csv-01-normal", "result_differs"),
    ("wrong total", "quantity_all += count", "quantity_all += count + 1", "csv-01-normal", "result_differs"),
    ("float money", "return f\"{cents // 100}.{cents % 100:02d}\"", "return f\"{cents / 100:.1f}\"", "csv-01-normal", "result_schema"),
    ("always exit 0", "return EXIT_OK if result[\"status\"] == \"ok\" else EXIT_ERROR", "return EXIT_OK", "csv-04-missing-column", "exit_code"),
    ("always exit 2", "return EXIT_OK if result[\"status\"] == \"ok\" else EXIT_ERROR", "return EXIT_ERROR", "csv-01-normal", "exit_code"),
    ("exit 1 on error", "EXIT_ERROR = 2", "EXIT_ERROR = 1", "csv-05-bad-quantity", "exit_code"),
    ("a missing column is not reported", "raise Failure({\"code\": \"missing_column\", \"columns\": missing})", "pass", "csv-04-missing-column", "artifacts"),
    ("no summary line", "sys.stdout.write(json.dumps(summary, ensure_ascii=False) + \"\\n\")", "pass", "csv-01-normal", "stdout_format"),
    ("summary is not json", "sys.stdout.write(json.dumps(summary, ensure_ascii=False) + \"\\n\")", "sys.stdout.write('done\\n')", "csv-01-normal", "stdout_format"),
    ("two summary lines", "sys.stdout.write(json.dumps(summary, ensure_ascii=False) + \"\\n\")", "sys.stdout.write((json.dumps(summary) + \"\\n\") * 2)", "csv-01-normal", "stdout_format"),
    ("summary has no newline", "sys.stdout.write(json.dumps(summary, ensure_ascii=False) + \"\\n\")", "sys.stdout.write(json.dumps(summary))", "csv-01-normal", "stdout_format"),
    ("needs_ai is true", "\"needs_ai\": False", "\"needs_ai\": True", "csv-01-normal", "stdout_schema"),
    ("an extra key in the summary", "\"warnings\": [],", "\"warnings\": [], \"extra\": 1,", "csv-01-normal", "stdout_schema"),
    ("the summary says ok on an error", "emit(result[\"status\"], describe(result), [RESULT_NAME])", "emit(\"ok\", describe(result), [RESULT_NAME])", "csv-04-missing-column", "status"),
    ("artifacts lie", "emit(result[\"status\"], describe(result), [RESULT_NAME])", "emit(result[\"status\"], describe(result), [])", "csv-01-normal", "artifacts"),
    ("artifacts name another file", "emit(result[\"status\"], describe(result), [RESULT_NAME])", "emit(result[\"status\"], describe(result), [\"report.json\"])", "csv-01-normal", "artifacts"),
    ("no result file", "with (Path(args.out) / RESULT_NAME).open(\"w\", encoding=\"utf-8\") as handle:", "with open(\"/tmp/elsewhere.json\", \"w\", encoding=\"utf-8\") as handle:", "csv-01-normal", "out_files"),
    ("an extra file", "emit(result[\"status\"], describe(result), [RESULT_NAME])", "(Path(args.out) / \"extra.txt\").write_text(\"x\"); emit(result[\"status\"], describe(result), [RESULT_NAME])", "csv-01-normal", "out_files"),
    ("result is not json", "json.dump(result, handle, ensure_ascii=False)", "handle.write('not json')", "csv-01-normal", "result_format"),
    ("a slow candidate", "def main(argv", "import time\n\n\ndef main(argv", "csv-01-normal", None),
]  # fmt: skip


def mutate(stage: Stage, old: str, new: str) -> None:
    assert SOURCE.count(old) == 1, old
    write(stage.folder, RUN, SOURCE.replace(old, new))


def one_case(stage, case_id, limits=None):
    record = stage.frozen_record()
    files = {
        p.relative_to(stage.folder).as_posix(): p.read_bytes()
        for p in stage.folder.rglob("*")
        if p.is_file()
    }
    manifest = json.loads(files["scriptfy.manifest.json"])
    cases = [c for c in isolated_run.load_cases(record, stage.cases) if c["id"] == case_id]
    return isolated_run.run_all(
        record, cases, files, manifest, base_dir=stage.layout.state / "runs", env=client_env(),
        limits=limits,
    )[0]  # fmt: skip


@pytest.mark.parametrize(
    ("name", "old", "new", "case", "code"), [m for m in MUTANTS if m[4] is not None],
    ids=[m[0] for m in MUTANTS if m[4] is not None],
)  # fmt: skip
def test_a_candidate_made_wrong_in_one_way_fails_the_case_for_that_reason(
    stage, name, old, new, case, code
):
    mutate(stage, old, new)
    result = one_case(stage, case)
    assert result["passed"] is False, name
    assert code in [f["code"] for f in result["failures"]], (name, result["failures"])
    assert result["container_removed"] is True


def test_the_same_case_passes_with_no_change_so_the_failures_above_are_the_changes(stage):
    assert one_case(stage, "csv-01-normal")["passed"] is True


def test_output_on_standard_error_is_shown_but_does_not_fail_the_case(stage):
    mutate(
        stage,
        "def main(argv",
        "sys.stderr.write('a note ' + 'ghp_' + 'a' * 36 + '\\n')\n\n\ndef main(argv",
    )
    result = one_case(stage, "csv-01-normal")
    assert result["passed"] is True and result["stderr_bytes"] > 0
    assert "a note" in result["stderr"] and "ghp_" not in result["stderr"]
    assert "[hidden]" in result["stderr"]


def test_a_candidate_that_never_stops_fails_with_a_timeout_and_the_next_case_still_runs(stage):
    mutate(stage, "def main(argv", "import time\ntime.sleep(60)\n\n\ndef main(argv")
    record = stage.frozen_record()
    files = {
        p.relative_to(stage.folder).as_posix(): p.read_bytes()
        for p in stage.folder.rglob("*")
        if p.is_file()
    }
    manifest = json.loads(files["scriptfy.manifest.json"])
    cases = isolated_run.load_cases(record, stage.cases)[:2]
    results = isolated_run.run_all(
        record, cases, files, manifest, base_dir=stage.layout.state / "runs", env=client_env(),
        limits=runner.Limits(timeout_seconds=2),
    )  # fmt: skip
    assert [r["killed_reason"] for r in results] == ["timeout", "timeout"]
    assert all(not r["passed"] and "timeout" in [f["code"] for f in r["failures"]] for r in results)
    assert isolated_run.summary(results, 8)["result"] == "fail"


def test_a_candidate_that_prints_too_much_is_stopped(stage):
    mutate(stage, "def main(argv", "sys.stdout.write('x' * 40000)\n\n\ndef main(argv")
    result = one_case(stage, "csv-01-normal")
    assert result["passed"] is False
    assert [f["code"] for f in result["failures"]] == ["stdout_limit"] and result[
        "stdout_bytes"
    ] == 16384


def test_a_candidate_that_reads_the_host_fails_and_learns_nothing(stage, tmp_path):
    host = tmp_path / "host-only.txt"
    host.write_text("HOSTONLY-SECRET")
    mutate(
        stage, "def main(argv",
        f"print(open({str(host)!r}).read(), file=sys.stderr)\n\n\ndef main(argv",
    )  # fmt: skip
    result = one_case(stage, "csv-01-normal")
    assert result["exit_code"] != 0 and result["passed"] is False
    assert "HOSTONLY-SECRET" not in json.dumps(result)


# --- the judgement of the whole


def test_k02_is_not_a_pass_unless_every_case_was_run_and_passed():
    ok = {"passed": True, "not_run": False}
    bad = {"passed": False, "not_run": False}
    lost = {"passed": False, "not_run": True}
    assert isolated_run.summary([ok] * 8, 8)["result"] == "pass"
    assert isolated_run.summary([ok] * 7, 8)["result"] == "fail"  # one case was never run
    assert isolated_run.summary([ok] * 7 + [bad], 8)["result"] == "fail"
    assert isolated_run.summary([ok] * 3 + [lost], 8)["result"] == "not_run"
    assert isolated_run.summary([], 8)["result"] == "fail"
    counts = isolated_run.summary([ok, bad, lost], 8)
    assert (counts["cases_passed"], counts["cases_failed"], counts["cases_not_run"]) == (1, 1, 6)


def test_the_run_stops_at_the_first_case_that_could_not_be_run_at_all(stage, monkeypatch):
    record, files, manifest = sealed(stage)
    monkeypatch.setattr(
        runner, "execute",
        lambda *a, **k: {"ran": False, "infra_error": "docker went away", "exit_code": None,
                         "killed_reason": None, "oom_killed": False, "stdout": b"", "stderr": b"",
                         "stdout_truncated": False, "out_files": {}, "out_violations": [],
                         "seconds": 0.0, "container_removed": True, "out_peak_bytes": 0},
    )  # fmt: skip
    cases, results = run_all(stage, record, files, manifest)
    assert (
        len(results) == 1
        and results[0]["not_run"]
        and results[0]["failures"][0]["code"] == "not_run"
    )
    assert isolated_run.summary(results, len(cases))["result"] == "not_run"


# --- the candidate must be exactly what was sealed


def test_a_candidate_changed_after_the_check_is_not_run(stage):
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    write(stage.folder, RUN, SOURCE + "\n# changed after the check\n")
    with pytest.raises(isolated_run.CandidateError):
        isolated_run.read_candidate(stage.folder, report)


def test_a_candidate_that_is_not_sealed_is_not_read_for_a_run(stage):
    report = staging.inspect(stage.folder, stage.frozen_record(), [])
    assert not report["sealed"]
    with pytest.raises(isolated_run.CandidateError):
        isolated_run.read_candidate(stage.folder, report)


def test_a_case_file_that_no_longer_matches_the_frozen_plan_stops_the_run(stage):
    record = stage.frozen_record()
    victim = next(stage.cases.glob("csv-01-normal/input.csv"))
    victim.write_text(victim.read_text() + "tampered\n")
    with pytest.raises(isolated_run.CandidateError):
        isolated_run.load_cases(record, stage.cases)


def test_the_request_names_the_copy_inside_the_container(stage):
    record = stage.frozen_record()
    cases = isolated_run.load_cases(record, stage.cases)
    request, _ = casecheck.request_for(record["plan"], cases[0]["input_name"])
    assert request == {"csv_path": "/in/input.csv"} and cases[0]["input_name"] == "input.csv"
