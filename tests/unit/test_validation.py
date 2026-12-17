# ruff: noqa: E501
"""AT-0401-01..07: the regression judgement of a candidate (``scriptfy.validation``).

Nothing here starts a container or reads the state directory: a case run is a plain dict, as
``scriptfy.isolated_run.run_one`` returns it, and the original skill's recorded outputs are
bytes. The cases are the frozen cases of the csv-sales-summary example.
"""

import copy
import hashlib
import json

import pytest

from scriptfy import isolated_run, plan, validation
from tests.conftest import REPO_ROOT

PLAN = plan.read_file(REPO_ROOT / "docs" / "examples" / "plan" / "csv-sales-summary.json")
RECORD = {"plan": PLAN, "plan_hash": plan.plan_hash(PLAN)}
CASES = isolated_run.load_cases(
    RECORD, REPO_ROOT / "tests" / "fixtures" / "cases" / "csv-sales-summary"
)
IDS = [c["id"] for c in CASES]
SOURCE = PLAN["source"]["source_hash"]
CANDIDATE = "sha256:" + "c" * 64
EVALUATION = plan.evaluation(PLAN)


def digest(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def original_file(output=None, **top) -> bytes:
    """A good ``original-results.json``: the original skill's output for each case is the
    frozen expected result, unless ``output(case)`` says otherwise."""
    runs = []
    for case in CASES:
        text = json.dumps(case["expected"]) if output is None else output(case)
        runs.append(
            {
                "case_id": case["id"],
                "input_sha256": case["input_sha256"],
                "output_text": text,
                "is_error": False,
                "cost_usd": 0.1,
                "duration_ms": 9000,
            }
        )
    body = {
        "schema_version": 1,
        "plan_hash": RECORD["plan_hash"],
        "source_hash": SOURCE,
        "executed_at": "2026-12-17T01:02:03Z",
        "tool": "claude-code 2.1.333",
        "model": "sonnet",
        "runs": runs,
    } | top
    return json.dumps(body).encode()


def read(raw: bytes) -> dict:
    return validation.read_original(raw, RECORD, CASES)


def mutated(change) -> bytes:
    body = json.loads(original_file())
    change(body)
    return json.dumps(body).encode()


def good_run(case: dict, **change) -> dict:
    row = {
        "id": case["id"],
        "independent": case["independent"],
        "category": case["category"],
        "passed": True,
        "not_run": False,
        "failures": [],
        "exit_code": 0 if case["expected"]["status"] == "ok" else 2,
        "seconds": 0.5,
        "stdout_bytes": 100,
        "stderr_bytes": 0,
        "stderr": "",
        "out_files": ["result.json"],
        "killed_reason": None,
        "oom_killed": False,
        "container_removed": True,
        "out_peak_bytes": 100,
        "infra_error": None,
        "result_value": case["expected"],
    }
    return row | change


def failing_run(case: dict, code="result_differs", **change) -> dict:
    return good_run(
        case,
        **{
            "passed": False,
            "failures": [
                {"code": code, "message": "the result differs: $.row_count: expected 1, got 2"}
            ],
            "result_value": None,
        }
        | change,
    )


def runs(**by_id) -> list[dict]:
    return [by_id.get(c["id"].replace("-", "_"), good_run(c)) for c in CASES]


def identity(**change) -> dict:
    base = {
        "evaluation": [EVALUATION, EVALUATION],
        "source": [SOURCE, SOURCE, SOURCE],
        "candidate": [CANDIDATE, CANDIDATE, CANDIDATE],
    }
    return base | change


def judge(results=None, original=None, ident=None, static_problems=0):
    return validation.evaluate(
        PLAN,
        CASES,
        runs() if results is None else results,
        read(original_file()) if original is None else original,
        identity() if ident is None else ident,
        static_problems,
    )


def gate(result: dict, name: str) -> dict:
    return next(g for g in result["gates"] if g["id"] == name)


# --- AT-0401-01: the original's recorded results


def test_a_good_original_results_file_is_read():
    found = read(original_file())
    assert found["usable"] and found["problems"] == []
    assert sorted(found["runs"]) == sorted(IDS)
    assert found["hash"] == digest(original_file())
    assert found["meta"] == {
        "executed_at": "2026-12-17T01:02:03Z",
        "tool": "claude-code 2.1.333",
        "model": "sonnet",
        "cost_usd": pytest.approx(0.8),
        "duration_ms": 72000,
    }


@pytest.mark.parametrize(
    "change, word",
    [
        (lambda b: b.update(plan_hash="sha256:" + "0" * 64), "plan"),
        (lambda b: b.update(source_hash="sha256:" + "0" * 64), "original skill"),
        (lambda b: b["runs"][0].update(input_sha256="sha256:" + "0" * 64), "input"),
        (lambda b: b["runs"][0].update(case_id="csv-99-unknown"), "unknown case"),
        (lambda b: b["runs"][1].update(case_id=b["runs"][0]["case_id"]), "twice"),
        (lambda b: b.update(extra=1), "keys"),
        (lambda b: b["runs"][0].update(extra=1), "keys"),
        (lambda b: b.update(schema_version=2), "schema_version"),
        (lambda b: b.update(schema_version=True), "schema_version"),
        (lambda b: b["runs"][0].update(output_text=5), "output_text"),
        (lambda b: b["runs"][0].update(output_text="x" * 70000), "output_text"),
        (lambda b: b["runs"][0].update(is_error="no"), "is_error"),
        (lambda b: b["runs"][0].update(cost_usd=-1), "cost_usd"),
        (lambda b: b["runs"][0].update(cost_usd=True), "cost_usd"),
        (lambda b: b["runs"][0].update(duration_ms=1.5), "duration_ms"),
        (lambda b: b.update(executed_at="yesterday"), "executed_at"),
        (lambda b: b.update(runs="none"), "runs"),
        (lambda b: b.update(runs=b["runs"] * 9), "at most 64"),
        (lambda b: b.update(tool="x\nY"), "tool"),
    ],
)
def test_a_bad_original_results_file_is_refused_with_a_reason(change, word):
    found = read(mutated(change))
    assert not found["usable"] and found["runs"] == {} and found["hash"] is None
    assert any(word in p for p in found["problems"]), found["problems"]


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"[]",
        b"not json",
        b'{"schema_version": 1, "schema_version": 1}',
        b'{"schema_version": NaN}',
        b"\xff\xfe",
        b"x" * (validation.MAX_ORIGINAL_BYTES + 1),
    ],
)
def test_an_unreadable_original_results_file_is_refused(raw):
    found = read(raw)
    assert not found["usable"] and found["problems"]


def test_a_valid_but_oversized_original_results_file_is_refused_for_its_size():
    raw = original_file() + b" " * validation.MAX_ORIGINAL_BYTES
    found = read(raw)
    assert not found["usable"] and "larger than 1 MiB" in found["problems"][0]


def test_a_missing_original_results_file_is_not_usable_and_says_so():
    found = validation.no_original("no file was given")
    assert (
        not found["usable"] and found["runs"] == {} and found["problems"] == ["no file was given"]
    )


def test_an_original_file_with_only_some_cases_is_usable_but_incomplete():
    found = read(mutated(lambda b: b.update(runs=b["runs"][:5])))
    assert found["usable"] and len(found["runs"]) == 5
    assert validation.missing(found, CASES) == IDS[5:]


# --- AT-0401-02: the result in the original's output


@pytest.mark.parametrize(
    "text",
    [
        '{"a": 1}',
        '  {"a": 1}\n',
        '```json\n{"a": 1}\n```',
        '\n```\n{"a": 1}\n```\n',
    ],
)
def test_a_result_is_taken_from_plain_json_or_one_fence(text):
    assert validation.extract_result(text) == ({"a": 1}, None)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        'Here is the result: {"a": 1}',
        '{"a": 1}\nHope this helps.',
        '```json\n{"a": 1}\n```\n```json\n{"b": 2}\n```',
        '{"a": 1}{"b": 2}',
        '{"a": 1,}',
        '{"a": 1, "a": 2}',
        '{"a": NaN}',
        "```json\n```",
        '```json\n{"a": 1}',
    ],
)
def test_text_that_is_not_exactly_one_json_value_is_a_format_failure(text):
    value, problem = validation.extract_result(text)
    assert value is None and problem


def case(name: str) -> dict:
    return next(c for c in CASES if c["id"] == name)


def judged(c: dict, text: str, **entry) -> dict:
    run = {"case_id": c["id"], "output_text": text, "is_error": False} | entry
    return validation.judge_original(PLAN, c["expected"], run)


def test_an_original_output_equal_to_the_expected_result_passes():
    c = case("csv-01-normal")
    result = judged(c, json.dumps(c["expected"]))
    assert result["state"] == "pass" and result["failures"] == []
    assert result["value"] == c["expected"]


def test_an_original_output_in_a_fence_passes():
    c = case("csv-01-normal")
    assert judged(c, "```json\n" + json.dumps(c["expected"]) + "\n```")["state"] == "pass"


def test_an_original_output_that_differs_in_one_place_fails_and_names_the_place():
    c = case("csv-01-normal")
    wrong = copy.deepcopy(c["expected"])
    wrong["row_count"] += 1
    result = judged(c, json.dumps(wrong))
    assert result["state"] == "fail"
    assert [f["code"] for f in result["failures"]] == ["result_differs"]
    assert "row_count" in result["failures"][0]["message"]


def test_an_original_output_in_another_order_fails_because_order_is_part_of_the_result():
    c = case("csv-01-normal")
    swapped = copy.deepcopy(c["expected"])
    swapped["regions"].reverse()
    assert judged(c, json.dumps(swapped))["state"] == "fail"


def test_an_original_output_that_breaks_the_result_schema_fails_on_the_schema():
    c = case("csv-01-normal")
    broken = copy.deepcopy(c["expected"])
    broken["total_revenue"] = 12.5
    result = judged(c, json.dumps(broken))
    assert result["state"] == "fail"
    assert result["failures"][0]["code"] == "result_schema"


def test_an_original_output_with_prose_is_a_format_failure():
    c = case("csv-01-normal")
    result = judged(c, "Sure! " + json.dumps(c["expected"]))
    assert result["state"] == "fail" and result["failures"][0]["code"] == "format"


def test_an_original_run_that_itself_failed_is_a_failure_whatever_it_printed():
    c = case("csv-01-normal")
    result = judged(c, json.dumps(c["expected"]), is_error=True)
    assert result["state"] == "fail" and result["failures"][0]["code"] == "run_error"


def test_an_original_run_that_is_absent_is_missing_not_failed():
    c = case("csv-01-normal")
    result = validation.judge_original(PLAN, c["expected"], None)
    assert result["state"] == "missing" and result["failures"] == []


def test_an_error_result_is_judged_like_any_other():
    c = case("csv-04-missing-column")
    assert judged(c, json.dumps(c["expected"]))["state"] == "pass"
    other = copy.deepcopy(c["expected"])
    other["error"]["columns"] = ["date"]
    assert judged(c, json.dumps(other))["state"] == "fail"


# --- AT-0401-03: one row per case


def test_every_case_has_a_row_with_candidate_original_and_equivalence():
    result = judge()
    rows = result["rows"]
    assert [r["id"] for r in rows] == IDS
    first = rows[0]
    assert first["candidate"] == "pass" and first["original"] == "pass"
    assert first["equivalent"] is True
    assert {r["id"] for r in rows if r["independent"]} == {
        "csv-06-independent-normal",
        "csv-07-independent-negative",
        "csv-08-independent-three-decimals",
    }
    assert all(r["requirement_ids"] for r in rows)


def test_when_the_original_is_wrong_the_candidate_still_passes_and_the_row_says_who_differs():
    def output(c):
        if c["id"] != "csv-03-quoted-unicode-ties":
            return json.dumps(c["expected"])
        wrong = copy.deepcopy(c["expected"])
        wrong["regions"].reverse()
        return json.dumps(wrong)

    result = judge(original=read(original_file(output)))
    row = next(r for r in result["rows"] if r["id"] == "csv-03-quoted-unicode-ties")
    assert (row["candidate"], row["original"], row["equivalent"]) == ("pass", "fail", False)
    assert result["verdict"] == "pass"  # the frozen expected result decides, not the original
    assert result["summary"]["original_cases_failed"] == 1
    assert result["summary"]["equivalent_cases"] == len(IDS) - 1


def test_a_failing_candidate_has_no_equivalence_to_state():
    result = judge(runs(csv_01_normal=failing_run(case("csv-01-normal"))))
    row = result["rows"][0]
    assert (row["candidate"], row["equivalent"]) == ("fail", None)


def test_equivalence_compares_the_two_results_directly_not_through_the_expected_one():
    """With a tolerance both can be within it of the expectation and still differ."""
    document = copy.deepcopy(PLAN)
    document["comparison"]["numeric_tolerance"] = 1
    c = case("csv-01-normal")
    candidate = copy.deepcopy(c["expected"])
    candidate["row_count"] += 1
    original = copy.deepcopy(c["expected"])
    original["row_count"] -= 1
    row_runs = [good_run(x) for x in CASES]
    row_runs[0] = good_run(c, result_value=candidate)
    found = read(
        original_file(lambda x: json.dumps(original if x["id"] == c["id"] else x["expected"]))
    )
    result = validation.evaluate(document, CASES, row_runs, found, identity(), 0)
    assert result["rows"][0]["candidate"] == "pass" and result["rows"][0]["original"] == "pass"
    assert result["rows"][0]["equivalent"] is False


def test_a_failed_candidate_has_no_equivalence_even_if_it_wrote_a_result():
    c = case("csv-01-normal")
    wrong = copy.deepcopy(c["expected"])
    wrong["row_count"] += 1
    result = judge(runs(csv_01_normal=failing_run(c, result_value=wrong)))
    assert result["rows"][0]["candidate"] == "fail" and result["rows"][0]["equivalent"] is None


def test_a_case_that_could_not_be_run_is_a_failed_row():
    c = CASES[2]
    run = failing_run(c, code="not_run", not_run=True, infra_error="x")
    result = judge(runs(csv_03_quoted_unicode_ties=run))
    assert result["rows"][2]["candidate"] == "not_run"
    assert result["verdict"] == "fail"


# --- AT-0401-04: the requirements


def test_every_critical_requirement_is_covered_and_passes():
    result = judge()
    ids = [r["id"] for r in result["requirements"]]
    assert ids == [f"R{n:02d}" for n in range(1, 11)]
    assert all(r["result"] == "pass" for r in result["requirements"])
    assert result["summary"]["critical_total"] == 10 and result["summary"]["critical_passed"] == 10
    r04 = next(r for r in result["requirements"] if r["id"] == "R04")
    assert "csv-06-independent-normal" in r04["cases"] and r04["held_out"] >= 1
    r10 = next(r for r in result["requirements"] if r["id"] == "R10")
    assert r10["checks"] == [{"id": "K01", "result": "pass"}, {"id": "K02", "result": "pass"}]


def test_a_failing_case_fails_every_requirement_it_is_linked_to_and_no_other():
    result = judge(runs(csv_04_missing_column=failing_run(case("csv-04-missing-column"))))
    failed = {r["id"] for r in result["requirements"] if r["result"] == "fail"}
    linked = set(case_requirements("csv-04-missing-column"))
    assert failed >= linked and "R01" in failed
    assert all(r["result"] == "fail" for r in result["requirements"] if r["id"] in linked)
    assert result["requirements"][0]["failing"] == ["csv-04-missing-column"]
    assert gate(result, "G02")["passed"] is False


def case_requirements(name: str) -> list[str]:
    both = PLAN["cases"] + PLAN["held_out"]
    return next(c["requirement_ids"] for c in both if c["id"] == name)


def test_a_case_that_could_not_run_fails_its_requirements_and_the_run_check():
    c = case("csv-02-header-only")
    run = failing_run(c, code="not_run", not_run=True, infra_error="x")
    result = judge(runs(csv_02_header_only=run))
    linked = case_requirements("csv-02-header-only")
    assert linked and all(
        r["result"] == "fail" for r in result["requirements"] if r["id"] in linked
    )
    first = next(r for r in result["requirements"] if r["id"] == linked[0])
    assert first["failing"] == ["csv-02-header-only"]


def test_a_failing_case_fails_the_check_that_every_case_passes_and_so_r10():
    result = judge(runs(csv_01_normal=failing_run(case("csv-01-normal"))))
    r10 = next(r for r in result["requirements"] if r["id"] == "R10")
    assert r10["result"] == "fail" and {"id": "K02", "result": "fail"} in r10["checks"]
    assert {"id": "K01", "result": "pass"} in r10["checks"]


def test_a_check_that_the_judgement_does_not_know_is_a_failure_not_a_pass():
    document = copy.deepcopy(PLAN)
    document["checks"].append(
        {"id": "K99", "stage": "static", "requirement_ids": ["R08"], "statement": "x"}
    )
    result = validation.evaluate(document, CASES, runs(), read(original_file()), identity(), 0)
    r08 = next(r for r in result["requirements"] if r["id"] == "R08")
    assert {"id": "K99", "result": "fail"} in r08["checks"] and r08["result"] == "fail"


def test_a_failing_static_check_fails_the_requirement_that_names_it():
    result = judge(static_problems=1)
    r10 = next(r for r in result["requirements"] if r["id"] == "R10")
    assert r10["result"] == "fail"
    assert {"id": "K01", "result": "fail"} in r10["checks"]
    assert gate(result, "G07")["passed"] is False


def test_a_critical_requirement_with_nothing_testing_it_is_a_failure_not_a_pass():
    document = copy.deepcopy(PLAN)
    document["cases"] = [c for c in document["cases"] if "R09" not in c["requirement_ids"]]
    document["held_out"] = [c for c in document["held_out"] if "R09" not in c["requirement_ids"]]
    document["checks"] = [c for c in document["checks"] if "R09" not in c["requirement_ids"]]
    result = validation.evaluate(document, CASES, runs(), read(original_file()), identity(), 0)
    r09 = next(r for r in result["requirements"] if r["id"] == "R09")
    assert r09["result"] == "uncovered"
    assert gate(result, "G02")["passed"] is False


def test_a_requirement_that_is_not_critical_does_not_decide_the_gate():
    document = copy.deepcopy(PLAN)
    for r in document["requirements"]:
        if r["id"] == "R08":
            r["critical"] = False
    result = validation.evaluate(
        document, CASES,
        runs(csv_03_quoted_unicode_ties=failing_run(case("csv-03-quoted-unicode-ties"))),
        read(original_file()), identity(), 0,
    )  # fmt: skip
    r08 = next(r for r in result["requirements"] if r["id"] == "R08")
    assert r08["result"] == "fail" and r08["critical"] is False
    assert result["summary"]["critical_total"] == 9
    assert gate(result, "G01")["passed"] is False  # but the case itself still fails G01


# --- AT-0401-05: the gates, each alone


def test_every_gate_passes_on_a_clean_run():
    result = judge()
    assert [g["id"] for g in result["gates"]] == [f"G{n:02d}" for n in range(1, 10)]
    assert all(g["passed"] for g in result["gates"]), result["gates"]
    assert all(g["title"] and g["detail"] for g in result["gates"])


def only(result: dict, name: str) -> None:
    failed = [g["id"] for g in result["gates"] if not g["passed"]]
    assert failed == [name], failed


def test_g01_fails_when_a_case_fails():
    result = judge(runs(csv_05_bad_quantity=failing_run(case("csv-05-bad-quantity"))))
    assert not gate(result, "G01")["passed"]
    assert not gate(result, "G02")["passed"]
    assert gate(result, "G03")["passed"]  # an independent case did not fail


def test_g03_fails_when_an_independent_case_fails():
    c = case("csv-07-independent-negative")
    result = judge(runs(csv_07_independent_negative=failing_run(c)))
    assert not gate(result, "G03")["passed"] and not gate(result, "G01")["passed"]


def test_g03_fails_when_there_are_fewer_than_two_independent_cases():
    chosen = [c for c in CASES if not c["independent"]] + [c for c in CASES if c["independent"]][:1]
    result = validation.evaluate(
        PLAN, chosen, [good_run(c) for c in chosen], read(original_file()), identity(), 0
    )
    assert not gate(result, "G03")["passed"]


def test_g04_fails_when_the_evaluation_changed_during_the_run():
    other = dict(EVALUATION, comparison_hash="sha256:" + "1" * 64)
    result = judge(ident=identity(evaluation=[EVALUATION, other]))
    only(result, "G04")
    assert result["verdict"] == "fail" and result["changed"] is True


def test_g05_fails_when_the_original_skill_changed():
    other = "sha256:" + "2" * 64
    result = judge(ident=identity(source=[SOURCE, SOURCE, other]))
    only(result, "G05")
    assert result["changed"] is True


def test_g05_fails_when_the_original_is_not_the_one_the_plan_names():
    other = "sha256:" + "2" * 64
    result = judge(ident=identity(source=[other, other, other]))
    only(result, "G05")
    assert gate(judge(ident=identity(source=[SOURCE, None, SOURCE])), "G05")["passed"] is False


def test_g06_fails_when_the_candidate_changed():
    other = "sha256:" + "3" * 64
    result = judge(ident=identity(candidate=[CANDIDATE, CANDIDATE, other]))
    only(result, "G06")
    assert result["changed"] is True


def test_g06_fails_when_no_candidate_hash_is_known():
    result = judge(ident=identity(candidate=[None, None, None]))
    only(result, "G06")
    assert gate(judge(ident=identity(candidate=[])), "G06")["passed"] is False


def test_g06_fails_when_the_approval_names_another_candidate():
    other = "sha256:" + "3" * 64
    result = judge(ident=identity(candidate=[CANDIDATE, other, CANDIDATE]))
    only(result, "G06")


def test_g07_fails_on_a_static_finding():
    result = judge(static_problems=2)
    assert not gate(result, "G07")["passed"]
    assert "2" in gate(result, "G07")["detail"]


@pytest.mark.parametrize(
    "change",
    [
        {"out_files": ["result.json", "extra.txt"]},
        {"out_files": []},
        {"killed_reason": "timeout"},
        {"oom_killed": True},
        {"container_removed": False},
    ],
)
def test_g08_fails_on_an_external_side_effect_or_a_limit_stop(change):
    c = case("csv-01-normal")
    result = judge(runs(csv_01_normal=good_run(c, **change)))
    assert not gate(result, "G08")["passed"]
    assert result["verdict"] == "fail"


def test_g08_fails_on_an_output_violation_even_when_the_case_row_says_pass():
    c = case("csv-01-normal")
    bad = good_run(c, passed=False, failures=[{"code": "out_violation", "message": "x"}])
    assert not gate(judge(runs(csv_01_normal=bad)), "G08")["passed"]


def test_g09_fails_when_there_is_no_original_result():
    result = judge(original=validation.no_original("no file was given"))
    only(result, "G09")
    assert "no file" in gate(result, "G09")["detail"]


def test_g09_fails_when_the_original_results_are_partial():
    found = read(mutated(lambda b: b.update(runs=b["runs"][:7])))
    result = judge(original=found)
    only(result, "G09")
    assert IDS[7] in gate(result, "G09")["detail"]


def test_g09_does_not_require_the_original_to_be_right():
    def output(c):
        return "I could not do it."

    result = judge(original=read(original_file(output)))
    assert gate(result, "G09")["passed"]
    assert result["summary"]["original_cases_failed"] == len(IDS)


# --- AT-0401-06: the verdict


def test_everything_passing_is_a_pass_and_never_ready():
    result = judge()
    assert result["verdict"] == "pass" and result["state"] == "VALIDATED"
    assert result["changed"] is False
    assert "READY" not in json.dumps(result)


def test_only_the_original_results_missing_is_incomplete_not_pass_and_not_fail():
    result = judge(original=validation.no_original("none"))
    assert result["verdict"] == "incomplete" and result["state"] is None


def test_a_failure_with_the_original_also_missing_is_a_fail():
    result = judge(
        runs(csv_01_normal=failing_run(case("csv-01-normal"))),
        validation.no_original("none"),
    )
    assert result["verdict"] == "fail"


def test_the_summary_counts():
    result = judge()
    s = result["summary"]
    assert (
        s["cases_total"],
        s["cases_passed"],
        s["independent_total"],
        s["independent_passed"],
    ) == (8, 8, 3, 3)
    assert s["original_cases_passed"] == 8 and s["equivalent_cases"] == 8


def test_a_partly_run_candidate_is_never_a_pass():
    result = judge(results=runs()[:3])
    assert result["verdict"] == "fail"
    assert not gate(result, "G01")["passed"]
    assert [r["candidate"] for r in result["rows"]][3:] == ["not_run"] * 5


def test_the_judgement_does_not_change_its_inputs():
    results, found = runs(), read(original_file())
    before = (copy.deepcopy(results), copy.deepcopy(found), copy.deepcopy(CASES))
    judge(results=results, original=found)
    assert (results, found, CASES) == before


# --- AT-0401-12: what is shown of the original's output


def test_hostile_output_of_the_original_is_shown_only_escaped_and_short():
    c = case("csv-01-normal")
    text = "\x1b[31mred\x1b[0m " + "A" * 5000 + " sk-ant-api03-" + "x" * 40
    result = judged(c, text)
    shown = json.dumps(result["failures"])
    assert "\x1b" not in shown and len(shown) < 1500 and "sk-ant" not in shown


def test_a_hostile_value_inside_the_result_is_shown_short_and_redacted():
    c = case("csv-01-normal")
    wrong = copy.deepcopy(c["expected"])
    wrong["regions"][0]["region"] = "\x1b]0;x\x07" + "B" * 500
    result = judged(c, json.dumps(wrong))
    shown = json.dumps(result["failures"])
    assert "\x1b" not in shown and len(shown) < 1500


# --- the report of a judgement stays small enough to print


def test_the_judgement_is_small_json():
    assert len(json.dumps(judge())) < 12000
