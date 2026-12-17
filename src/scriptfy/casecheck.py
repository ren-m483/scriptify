"""Judge one isolated run against the frozen plan (STEP 03-04).

Nothing here runs anything or touches a file: it takes what ``scriptfy.runner.execute`` saw
and the plan's contract and expected result, and says whether the candidate did what the plan
requires (check K02, requirement R10). A candidate's output is data: it is parsed with no
non-finite numbers, checked against the plan's Schemas (``scriptfy.schema``) and compared with
the frozen expected result by the plan's own ``comparison`` rules. Anything that cannot be
judged is a failure, never a pass.

What is judged, in this order, for every case: the run was not stopped by a limit; the exit
code (0 for an ``ok`` result, 2 for an ``error`` result); standard output (one line of JSON that
matches the output Schema, whose status and artifacts match); ``/out`` (the result file and
nothing else); the result file (matches the result Schema and equals the expected result).
Standard error is reported, not judged.
"""

import json
import re
from typing import Any

from scriptfy import schema, security

OK_EXIT, ERROR_EXIT = 0, 2
INPUT_NAME = "request.json"
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
MAX_DIFFERENCES = 5
SHOWN_VALUE = 60


class Unsupported(ValueError):
    """The plan asks for something this runner does not do (exit code 8, never a pass)."""


def _pairs(items):
    keys = [k for k, _ in items]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(items)


def _not_finite(_name):
    raise ValueError("not a finite number")


def parse(raw: bytes):
    """The JSON value of ``raw`` (strict UTF-8, no duplicate keys, no NaN/Infinity)."""
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_not_finite)


def _show(value: Any) -> str:
    text = security.redact(json.dumps(value, ensure_ascii=False, default=str))
    text = "".join(c if c.isprintable() else "?" for c in text)
    return text if len(text) <= SHOWN_VALUE else text[:SHOWN_VALUE] + "..."


# ------------------------------------------------------------------ what this runner supports


def unsupported(document: dict) -> list[str]:
    """Why this runner cannot judge this plan (empty: it can). Each reason stops with exit 8."""
    reasons = []
    contract = document["contract"]
    if contract["dependencies"]["packages"]:
        reasons.append("the plan lists external packages; the isolated image has none")
    if contract["allowed_domains"]:
        reasons.append("the plan allows network access; runs here have none")
    comparison = document["comparison"]
    if comparison["method"] != "parsed_json_equal":
        reasons.append(f"the comparison method {comparison['method']!r} is not supported")
    if comparison["normalizations"]:
        reasons.append("the comparison has normalizations; none are supported")
    if input_property(contract["input"]["schema"]) is None:
        reasons.append(
            "the input contract must be one object with exactly one required string property"
        )
    for name, sub in (
        ("input", contract["input"]["schema"]),
        ("output", contract["output"]["schema"]),
        ("result", contract["output"]["result"]["schema"]),
    ):
        problem = schema.unsupported(sub)
        if problem is not None:
            reasons.append(f"the {name} schema: {problem}")
    return reasons


def input_property(input_schema: dict) -> str | None:
    """The name of the one string property that names the input file, or None if the contract
    is any other shape (then the request cannot be built)."""
    if not isinstance(input_schema, dict) or input_schema.get("type") != "object":
        return None
    properties = input_schema.get("properties")
    required = input_schema.get("required")
    if (
        not isinstance(properties, dict)
        or len(properties) != 1
        or required != list(properties)
        or input_schema.get("additionalProperties") is not False
    ):
        return None
    (name,) = properties
    sub = properties[name]
    if not isinstance(sub, dict) or sub.get("type") != "string":
        return None
    return name


def request_for(document: dict, input_file: str) -> tuple[dict, bytes]:
    """(the request object, its JSON) naming ``/in/<input_file>``; it must satisfy the input
    Schema or ``Unsupported`` is raised."""
    if not _NAME.match(input_file) or input_file == INPUT_NAME:
        raise Unsupported("the case's input file name cannot be used inside the container")
    contract = document["contract"]["input"]["schema"]
    name = input_property(contract)
    if name is None:
        raise Unsupported("the input contract is not one string property")
    request = {name: f"/in/{input_file}"}
    try:
        problems = schema.check(request, contract)
    except schema.SchemaUnsupported as exc:
        raise Unsupported(str(exc)) from None
    if problems:
        raise Unsupported(f"the request does not satisfy the input schema ({problems[0]})")
    return request, (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")


# ------------------------------------------------------------------ comparing results


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def differences(actual, expected, comparison: dict, where: str = "$") -> list[str]:
    """How ``actual`` differs from ``expected`` under the plan's comparison rules (up to 5)."""
    found: list[str] = []
    _diff(actual, expected, comparison, where, found)
    return found[:MAX_DIFFERENCES]


def _diff(actual, expected, comparison: dict, where: str, found: list[str]) -> None:
    if len(found) >= MAX_DIFFERENCES:
        return
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) - set(actual)):
            found.append(f"{where}: lacks {key!r}")
        for key in sorted(set(actual) - set(expected)):
            found.append(f"{where}: has the unexpected key {_show(key)}")
        for key in sorted(set(expected) & set(actual)):
            _diff(actual[key], expected[key], comparison, f"{where}.{key}", found)
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(actual) != len(expected):
            found.append(f"{where}: has {len(actual)} items, expected {len(expected)}")
            return
        if comparison["ordered_arrays"]:
            for position, (a, e) in enumerate(zip(actual, expected, strict=True)):
                _diff(a, e, comparison, f"{where}[{position}]", found)
        elif sorted(map(_canonical, actual)) != sorted(map(_canonical, expected)):
            found.append(f"{where}: the items differ (compared without order)")
    elif (
        isinstance(expected, int | float)
        and isinstance(actual, int | float)
        and not isinstance(expected, bool)
        and not isinstance(actual, bool)
    ):
        if abs(actual - expected) > comparison["numeric_tolerance"]:
            found.append(f"{where}: expected {_show(expected)}, got {_show(actual)}")
    elif not schema.same(actual, expected):
        found.append(f"{where}: expected {_show(expected)}, got {_show(actual)}")


# ------------------------------------------------------------------ one case


def _failure(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def judge(document: dict, expected, run: dict) -> list[dict]:
    """The failures of one run against the case's expected result (empty: the case passes)."""
    contract = document["contract"]
    output = contract["output"]
    result_name = output["result"]["path"]
    failures: list[dict] = []
    if run.get("infra_error"):
        return [_failure("not_run", "the candidate could not be run")]
    if run["killed_reason"]:
        text = {
            "timeout": "it ran past its time limit and was stopped",
            "stdout_limit": "its standard output went past the limit and it was stopped",
            "stderr_limit": "its standard error went past the limit and it was stopped",
            "out_limit": "its output folder went past a limit and it was stopped",
        }[run["killed_reason"]]
        failures.append(_failure(run["killed_reason"], text))
    if run["oom_killed"]:
        failures.append(_failure("oom", "it used more memory than allowed"))
    if run["stdout_truncated"] and not run["killed_reason"]:
        failures.append(_failure("stdout_limit", "its standard output is over the limit"))
    if failures:
        return failures
    if not isinstance(expected, dict) or expected.get("status") not in ("ok", "error"):
        return [_failure("unsupported", "the expected result has no ok/error status to judge by")]
    want_exit = OK_EXIT if expected["status"] == "ok" else ERROR_EXIT
    if run["exit_code"] != want_exit:
        failures.append(
            _failure("exit_code", f"exit code {run['exit_code']}, expected {want_exit}")
        )
    summary = _judge_stdout(run["stdout"], output["schema"], failures)
    if summary is not None:
        if summary.get("status") != expected["status"]:
            failures.append(_failure("status", "the summary's status is not the result's"))
        if summary.get("artifacts") != [result_name]:
            failures.append(_failure("artifacts", f"artifacts must be exactly [{result_name!r}]"))
    if run["out_violations"]:
        failures.append(_failure("out_violation", f"output folder: {run['out_violations'][0]}"))
    if set(run["out_files"]) != {result_name}:
        names = ", ".join(sorted(map(_show, run["out_files"]))) or "nothing"
        failures.append(
            _failure(
                "out_files", f"the output folder must hold only {result_name}; it holds {names}"
            )
        )
    if result_name in run["out_files"]:
        _judge_result(
            run["out_files"][result_name], output["result"]["schema"], expected,
            document["comparison"], failures,
        )  # fmt: skip
    return failures


def _judge_stdout(raw: bytes, output_schema: dict, failures: list[dict]) -> dict | None:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        failures.append(_failure("stdout_format", "standard output is not UTF-8"))
        return None
    lines = text.split("\n")
    if len(lines) != 2 or lines[1] != "" or not lines[0]:
        failures.append(_failure("stdout_format", "standard output must be exactly one line"))
        return None
    try:
        summary = parse(lines[0].encode("utf-8"))
    except ValueError:
        failures.append(_failure("stdout_format", "standard output is not strict JSON"))
        return None
    try:
        problems = schema.check(summary, output_schema)
    except schema.SchemaUnsupported as exc:
        failures.append(_failure("unsupported", f"the output schema cannot be judged ({exc})"))
        return None
    if problems:
        failures.append(_failure("stdout_schema", f"standard output: {problems[0]}"))
    return summary if isinstance(summary, dict) else None


def _judge_result(
    raw: bytes, result_schema: dict, expected, comparison: dict, failures: list[dict]
) -> None:
    try:
        actual = parse(raw)
    except ValueError:
        failures.append(_failure("result_format", "the result file is not strict JSON"))
        return
    try:
        problems = schema.check(actual, result_schema)
    except schema.SchemaUnsupported as exc:
        failures.append(_failure("unsupported", f"the result schema cannot be judged ({exc})"))
        return
    if problems:
        failures.append(_failure("result_schema", f"the result file: {problems[0]}"))
        return
    found = differences(actual, expected, comparison)
    if found:
        failures.append(_failure("result_differs", f"the result differs: {found[0]}"))
