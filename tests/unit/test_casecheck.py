# ruff: noqa: E501
"""AT-0304-04..06, 20: judging one run against the frozen plan (``scriptfy.casecheck``).

Nothing here starts a container: a run is a plain dict, as ``runner.execute`` returns it.
"""

import copy
import json

import pytest

from scriptfy import casecheck, plan
from tests.conftest import REPO_ROOT

PLAN = plan.read_file(REPO_ROOT / "docs" / "examples" / "plan" / "csv-sales-summary.json")
OK = {
    "status": "ok",
    "row_count": 1,
    "total_quantity": 2,
    "total_revenue": "3.00",
    "regions": [{"region": "East", "row_count": 1, "quantity": 2, "revenue": "3.00"}],
}
ERROR = {"status": "error", "error": {"code": "missing_column", "columns": ["region"]}}


def summary(status="ok", **change):
    base = {
        "schema_version": 1,
        "status": status,
        "summary": "Summarized 1 rows into 1 regions",
        "artifacts": ["result.json"],
        "warnings": [],
        "needs_ai": False,
    }
    return base | change


def run_of(expected, **change):
    body = json.dumps(expected).encode()
    stdout = (json.dumps(summary(expected["status"])) + "\n").encode()
    base = {
        "ran": True,
        "infra_error": None,
        "exit_code": 0 if expected["status"] == "ok" else 2,
        "timed_out": False,
        "oom_killed": False,
        "killed_reason": None,
        "stdout": stdout,
        "stderr": b"",
        "stdout_truncated": False,
        "stderr_truncated": False,
        "out_files": {"result.json": body},
        "out_violations": [],
        "out_peak_bytes": len(body),
        "container_removed": True,
        "seconds": 0.5,
    }
    return base | change


def codes(run, expected=OK, document=PLAN):
    return [f["code"] for f in casecheck.judge(document, expected, run)]


def changed(path, value):
    document = copy.deepcopy(PLAN)
    node = document
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return document


# --- the plan this runner can judge


def test_the_example_plan_is_supported():
    assert casecheck.unsupported(PLAN) == []


@pytest.mark.parametrize(
    ("path", "value", "word"),
    [
        (("contract", "dependencies", "packages"), ["requests"], "packages"),
        (("contract", "allowed_domains"), ["example.test"], "network"),
        (("comparison", "normalizations"), ["strip spaces"], "normalizations"),
    ],
)
def test_what_the_runner_cannot_do_is_named_and_stops_it(path, value, word):
    reasons = casecheck.unsupported(changed(path, value))
    assert reasons and word in " ".join(reasons)


@pytest.mark.parametrize(
    "input_schema",
    [
        {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
         "required": ["a", "b"], "additionalProperties": False},
        {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"],
         "additionalProperties": False},
        {"type": "object", "properties": {"a": {"type": "string"}}, "required": [],
         "additionalProperties": False},
        {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]},
        {"type": "string"},
        {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    ],
)  # fmt: skip
def test_an_input_contract_of_any_other_shape_is_unsupported(input_schema):
    document = changed(("contract", "input", "schema"), input_schema)
    assert any("input contract" in r for r in casecheck.unsupported(document))
    with pytest.raises(casecheck.Unsupported):
        casecheck.request_for(document, "input.csv")


@pytest.mark.parametrize("where", ["input", "output", "result"])
def test_a_schema_keyword_the_checker_does_not_know_is_unsupported(where):
    document = copy.deepcopy(PLAN)
    target = {
        "input": document["contract"]["input"]["schema"],
        "output": document["contract"]["output"]["schema"],
        "result": document["contract"]["output"]["result"]["schema"],
    }[where]
    if "oneOf" in target:
        target["oneOf"][0]["format"] = "date"
    else:
        target["format"] = "date"
    assert any(f"the {where} schema" in r for r in casecheck.unsupported(document))


def test_the_request_names_the_file_inside_the_container():
    request, raw = casecheck.request_for(PLAN, "input.csv")
    assert request == {"csv_path": "/in/input.csv"}
    assert json.loads(raw) == request and raw.endswith(b"\n")


@pytest.mark.parametrize(
    "name",
    ["request.json", "a b.csv", "../x.csv", "a/b.csv", ".hidden", "", "x" * 65, "é.csv", "a\nb"],
)
def test_a_case_file_name_that_cannot_be_used_in_the_container_is_refused(name):
    with pytest.raises(casecheck.Unsupported):
        casecheck.request_for(PLAN, name)


# --- parsing what a candidate wrote


@pytest.mark.parametrize(
    "raw",
    [b"NaN", b"Infinity", b"-Infinity", b'{"a":1,"a":2}', b"\xff", b"{", b"", b"[1,]"],
)
def test_a_candidates_json_is_strict(raw):
    with pytest.raises(ValueError):  # noqa: PT011
        casecheck.parse(raw)


def test_ordinary_json_parses():
    assert casecheck.parse(b'{"a": [1, 2.5, "x", null, true]}') == {"a": [1, 2.5, "x", None, True]}


# --- the comparison


COMPARE = {"ordered_arrays": True, "numeric_tolerance": 0}


def test_equal_results_have_no_difference():
    assert casecheck.differences(OK, copy.deepcopy(OK), COMPARE) == []


@pytest.mark.parametrize(
    ("actual", "expected"),
    [
        ({"a": 1}, {"a": 2}),
        ({"a": 1}, {"a": 1, "b": 1}),
        ({"a": 1, "b": 1}, {"a": 1}),
        ({"a": "1"}, {"a": 1}),
        ({"a": True}, {"a": 1}),
        ({"a": [1, 2]}, {"a": [2, 1]}),
        ({"a": [1]}, {"a": [1, 2]}),
        ({"a": None}, {"a": 0}),
        ({"a": 1.0000001}, {"a": 1}),
        ({"a": "x"}, {"a": "X"}),
    ],
)
def test_any_difference_is_found_when_the_plan_allows_none(actual, expected):
    assert casecheck.differences(actual, expected, COMPARE) != []


def test_unordered_arrays_compare_as_a_set_of_items_when_the_plan_says_so():
    loose = COMPARE | {"ordered_arrays": False}
    assert casecheck.differences({"a": [2, 1]}, {"a": [1, 2]}, loose) == []
    assert casecheck.differences({"a": [1, 1]}, {"a": [1, 2]}, loose) != []


def test_a_numeric_tolerance_applies_to_numbers_only():
    loose = COMPARE | {"numeric_tolerance": 0.5}
    assert casecheck.differences({"a": 1.4}, {"a": 1}, loose) == []
    assert casecheck.differences({"a": 1.6}, {"a": 1}, loose) != []
    assert casecheck.differences({"a": "1.4"}, {"a": "1"}, loose) != []
    assert casecheck.differences({"a": True}, {"a": 1}, loose) != []


def test_differences_say_where_and_are_few_and_short():
    actual = {"regions": [{"revenue": "9" * 500, "n": i} for i in range(20)]}
    expected = {"regions": [{"revenue": "1", "n": 99} for _ in range(20)]}
    found = casecheck.differences(actual, expected, COMPARE)
    assert 1 <= len(found) <= 5
    assert all(len(line) < 200 for line in found)
    assert found[0].startswith("$.regions[0]")


# --- AT-0304-04/05: a correct run passes


@pytest.mark.parametrize("expected", [OK, ERROR])
def test_a_correct_run_passes(expected):
    assert casecheck.judge(PLAN, expected, run_of(expected)) == []


def test_standard_error_is_reported_not_judged():
    assert codes(run_of(OK, stderr=b"a warning\n")) == []


# --- AT-0304-06: every way to be wrong is found


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"killed_reason": "timeout", "timed_out": True}, "timeout"),
        ({"killed_reason": "stdout_limit"}, "stdout_limit"),
        ({"killed_reason": "stderr_limit"}, "stderr_limit"),
        ({"killed_reason": "out_limit"}, "out_limit"),
        ({"oom_killed": True}, "oom"),
        ({"stdout_truncated": True}, "stdout_limit"),
        ({"infra_error": "docker was not found"}, "not_run"),
        ({"exit_code": 1}, "exit_code"),
        ({"exit_code": 137}, "exit_code"),
        ({"exit_code": 2}, "exit_code"),
        ({"stdout": b""}, "stdout_format"),
        ({"stdout": b"done\n"}, "stdout_format"),
        ({"stdout": b"\xff\n"}, "stdout_format"),
        ({"stdout": b"[1]\n"}, "stdout_schema"),
        ({"stdout": b'{"schema_version": 1}\n'}, "stdout_schema"),
        ({"stdout": (json.dumps(summary()) + "\n" + json.dumps(summary()) + "\n").encode()}, "stdout_format"),
        ({"stdout": json.dumps(summary()).encode()}, "stdout_format"),
        ({"stdout": (json.dumps(summary()) + "\nmore text").encode()}, "stdout_format"),
        ({"stdout": (json.dumps(summary()) + "\n\n").encode()}, "stdout_format"),
        ({"stdout": (json.dumps(summary(needs_ai=True)) + "\n").encode()}, "stdout_schema"),
        ({"stdout": (json.dumps(summary(summary="")) + "\n").encode()}, "stdout_schema"),
        ({"stdout": (json.dumps(summary(extra=1)) + "\n").encode()}, "stdout_schema"),
        ({"stdout": (json.dumps(summary(schema_version=2)) + "\n").encode()}, "stdout_schema"),
        ({"stdout": (json.dumps(summary("error")) + "\n").encode()}, "status"),
        ({"stdout": (json.dumps(summary(artifacts=[])) + "\n").encode()}, "artifacts"),
        ({"stdout": (json.dumps(summary(artifacts=["other.json"])) + "\n").encode()}, "artifacts"),
        ({"out_files": {}}, "out_files"),
        ({"out_files": {"result.json": json.dumps(OK).encode(), "extra.txt": b"x"}}, "out_files"),
        ({"out_files": {"other.json": json.dumps(OK).encode()}}, "out_files"),
        ({"out_violations": ["x: is a link"]}, "out_violation"),
        ({"out_files": {"result.json": b"not json"}}, "result_format"),
        ({"out_files": {"result.json": b"NaN"}}, "result_format"),
        ({"out_files": {"result.json": b'{"status": "ok"}'}}, "result_schema"),
        ({"out_files": {"result.json": json.dumps(OK | {"total_revenue": "3"}).encode()}}, "result_schema"),
        ({"out_files": {"result.json": json.dumps(OK | {"total_revenue": "4.00"}).encode()}}, "result_differs"),
        ({"out_files": {"result.json": json.dumps(OK | {"row_count": 2}).encode()}}, "result_differs"),
    ],
)  # fmt: skip
def test_a_run_that_is_wrong_in_any_way_fails_with_its_reason(change, code):
    assert code in codes(run_of(OK, **change))


def test_a_run_that_only_has_the_status_wrong_fails_on_the_exit_code_and_result():
    wrong = run_of(OK, exit_code=0, out_files={"result.json": json.dumps(ERROR).encode()})
    assert "result_differs" in codes(wrong, OK) or "result_schema" in codes(wrong, OK)
    assert "exit_code" in codes(run_of(ERROR, exit_code=0), ERROR)


@pytest.mark.parametrize("expected", [None, [], "ok", {}, {"status": "weird"}, {"status": None}])
def test_an_expected_result_with_no_status_cannot_be_judged_so_it_fails(expected):
    assert codes(run_of(OK), expected) == ["unsupported"]


def test_a_run_that_was_stopped_is_not_judged_further():
    only = codes(run_of(OK, killed_reason="timeout", exit_code=137, stdout=b"junk"))
    assert only == ["timeout"]


def test_a_schema_the_checker_does_not_know_makes_the_case_fail():
    document = copy.deepcopy(PLAN)
    document["contract"]["output"]["schema"]["properties"]["summary"]["format"] = "x"
    assert "unsupported" in codes(run_of(OK), OK, document)
    document = copy.deepcopy(PLAN)
    document["contract"]["output"]["result"]["schema"]["oneOf"][0]["format"] = "x"
    assert "unsupported" in codes(run_of(OK), OK, document)


def test_failure_messages_are_short_and_carry_no_candidate_text():
    secret = "ghp_" + "a" * 36
    run = run_of(OK, stdout=(json.dumps(summary(summary=secret * 20)) + "\n").encode())
    for failure in casecheck.judge(PLAN, OK, run):
        assert secret not in json.dumps(failure) and len(failure["message"]) < 300
    bad = run_of(OK, out_files={"result.json": json.dumps(OK | {"row_count": secret}).encode()})
    for failure in casecheck.judge(PLAN, OK, bad):
        assert secret not in json.dumps(failure)


def test_a_value_shaped_like_a_secret_is_hidden_in_a_difference():
    secret = "ghp_" + "a" * 36
    wrong = OK | {"regions": [{"region": secret, "row_count": 1, "quantity": 2, "revenue": "3.00"}]}
    run = run_of(OK, out_files={"result.json": json.dumps(wrong).encode()})
    failures = casecheck.judge(PLAN, OK, run)
    assert [f["code"] for f in failures] == ["result_differs"]
    assert secret not in json.dumps(failures) and "[hidden]" in json.dumps(failures)
