"""Run a sealed candidate on the frozen cases in the isolated runner (STEP 03-04).

This joins the pieces and decides nothing about permission: the caller (``scriptfy convert
run``) has already checked the frozen plan, the rights, the seal, the static check, the
environment and the user's ``validate`` approval. Here the candidate's files are read once
from the staging folder, verified against the sealed hash, and copied into one container run
per case. A case's expected result stays on the host: it is never given to the candidate.

The first candidate of a plan is judged on every frozen case, including the independent
(held-out) ones, which no generator saw. Passing all of them is check K02.
"""

import hashlib
import json
from pathlib import Path

from scriptfy import casecheck, plan, runner, security, staging

CASE_FILE_LIMIT = 1024 * 1024
STDERR_SHOWN = 300


class CandidateError(Exception):
    """The candidate is not what was sealed, or cannot be read; nothing was run."""


def read_candidate(folder: Path | str, report: dict) -> tuple[dict[str, bytes], dict]:
    """(files, manifest): the candidate's bytes, checked against ``report`` of ``staging.inspect``.

    Every file is read again here and its hash must equal the one the inspection saw, and the
    hash of the whole must equal the sealed ``candidate_hash``: what is run is what was sealed.
    """
    folder = Path(folder)
    if report["problems_total"] or not report["sealed"]:
        raise CandidateError("the candidate is not sealed, or has problems")
    files: dict[str, bytes] = {}
    hashes: dict[str, str] = {}
    for entry in report["files"]:
        relative = entry["path"]
        try:
            raw = plan.read_bytes(folder / relative, staging.MAX_FILE)
        except plan.PlanError as exc:
            raise CandidateError(f"{relative}: {exc}") from None
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        if digest != entry["sha256"]:
            raise CandidateError(f"{relative}: changed while it was being read")
        files[relative] = raw
        hashes[relative] = digest
    if len(files) != report["files_total"]:
        raise CandidateError("the candidate has more files than were inspected")
    try:
        manifest = json.loads(files[staging.MANIFEST].decode("utf-8"))
    except (KeyError, ValueError):
        raise CandidateError("the manifest cannot be read") from None
    body = {k: v for k, v in hashes.items() if k != staging.MANIFEST}
    if staging.candidate_hash(body, manifest) != report["candidate_hash"]:
        raise CandidateError("the candidate does not hash to the sealed value")
    return files, manifest


def _case_bytes(cases_root: Path, relative: str, expected_hash: str) -> bytes:
    try:
        raw = plan.read_bytes(cases_root / relative, CASE_FILE_LIMIT)
    except plan.PlanError as exc:
        raise CandidateError(f"a case file {exc}") from None
    if "sha256:" + hashlib.sha256(raw).hexdigest() != expected_hash:
        raise CandidateError("a case file no longer matches the frozen plan")
    return raw


def load_cases(record: dict, cases_root: Path | str) -> list[dict]:
    """The frozen cases with their input and expected bytes read and verified, in plan order."""
    root = Path(cases_root)
    try:
        index = plan.load_index(root)
    except plan.PlanError as exc:
        raise CandidateError(str(exc)) from None
    loaded = []
    for case in plan.frozen_cases(record["plan"]):
        entry = index.get(case["id"])
        if entry is None:
            raise CandidateError(f"case {case['id']} is not in cases.json")
        raw_input = _case_bytes(root, entry["input"], case["input_sha256"])
        raw_expected = _case_bytes(root, entry["expected"], case["expected_sha256"])
        try:
            expected = casecheck.parse(raw_expected)
        except ValueError:
            raise CandidateError(
                f"the expected result of {case['id']} is not strict JSON"
            ) from None
        loaded.append(
            case
            | {"input_name": Path(entry["input"]).name, "input": raw_input, "expected": expected}
        )
    return loaded


def _stderr_text(raw: bytes) -> str:
    text = security.redact(raw.decode("utf-8", "replace"))
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= STDERR_SHOWN else text[:STDERR_SHOWN] + "..."


def _result_value(document: dict, run: dict):
    """The candidate's result file as strict JSON, or ``None`` if it wrote none or a bad one."""
    raw = run["out_files"].get(document["contract"]["output"]["result"]["path"])
    if raw is None:
        return None
    try:
        return casecheck.parse(raw)
    except (ValueError, RecursionError):
        return None


def run_one(
    document: dict, case: dict, files: dict[str, bytes], command: list[str], *,
    base_dir, env, limits: runner.Limits, keep_result: bool = False,
) -> dict:  # fmt: skip
    """One case: run it in a container and judge it. The result is small and safe to print.

    With ``keep_result`` the parsed result file is kept as ``result_value`` (for the regression
    comparison of STEP 04-01); it is never printed as it is.
    """
    _, request = casecheck.request_for(document, case["input_name"])
    inputs = {case["input_name"]: case["input"]}
    if f"/in/{case['input_name']}" not in command:  # the program is given a request file
        inputs[casecheck.INPUT_NAME] = request
    run = runner.execute(files, command, inputs, base_dir=base_dir, limits=limits, env=env)
    failures = casecheck.judge(document, case["expected"], run)
    result = {
        "id": case["id"],
        "independent": case["independent"],
        "category": case["category"],
        "passed": not failures,
        "not_run": bool(run["infra_error"]),
        "failures": failures,
        "exit_code": run["exit_code"],
        "seconds": run["seconds"],
        "stdout_bytes": len(run["stdout"]),
        "stderr_bytes": len(run["stderr"]),
        "stderr": _stderr_text(run["stderr"]),
        "out_files": sorted(runner.shown(name) for name in run["out_files"]),
        "killed_reason": run["killed_reason"],
        "oom_killed": run["oom_killed"],
        "container_removed": run["container_removed"],
        "out_peak_bytes": run["out_peak_bytes"],
        "infra_error": run["infra_error"],
    }
    if keep_result:
        result["result_value"] = _result_value(document, run)
    return result


def run_all(
    record: dict, cases: list[dict], files: dict[str, bytes], manifest: dict, *,
    base_dir, env, limits: runner.Limits | None = None, keep_result: bool = False,
) -> list[dict]:  # fmt: skip
    """Every case, in order. The run stops at the first one that could not be run at all."""
    document = record["plan"]
    runtime = manifest["runtime"]
    direct = "{input_path}" in runtime["command"]
    command = None if direct else runner.container_command(runtime["command"], runtime["entry"])
    limits = limits or runner.Limits(
        timeout_seconds=runtime["timeout_seconds"], stdout_bytes=runtime["stdout_max_bytes"]
    )
    results = []
    for case in cases:
        if direct:  # the file's name is in the arguments, so each case has its own
            command = runner.container_command(
                runtime["command"], runtime["entry"], case["input_name"]
            )
        result = run_one(
            document, case, files, command, base_dir=base_dir, env=env, limits=limits,
            keep_result=keep_result,
        )  # fmt: skip
        results.append(result)
        if result["not_run"]:
            break
    return results


def summary(results: list[dict], expected_total: int) -> dict:
    """K02: pass only if every frozen case was run and passed."""
    passed = sum(1 for r in results if r["passed"])
    not_run = expected_total - len(results) + sum(1 for r in results if r["not_run"])
    if len(results) == expected_total and passed == expected_total:
        verdict = "pass"
    elif any(r["not_run"] for r in results):
        verdict = "not_run"
    else:
        verdict = "fail"
    return {
        "id": "K02",
        "stage": "isolated_run",
        "result": verdict,
        "cases_total": expected_total,
        "cases_passed": passed,
        "cases_failed": sum(1 for r in results if not r["passed"] and not r["not_run"]),
        "cases_not_run": not_run,
    }
