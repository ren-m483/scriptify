"""The regression judgement of a candidate against the frozen plan (STEP 04-01).

``scriptfy.isolated_run`` says, for each frozen case, whether the candidate's run was right.
This module adds what design section 11 asks of a regression check: the original skill's own
recorded output on the same inputs, a line for every case, the coverage of every critical
requirement, and the gates that decide whether the candidate is ``VALIDATED``. It reads no file,
starts nothing and decides nothing about permission: the caller hands it bytes and dicts.

Three rules govern it.

* **The frozen expected result is the authority.** The original skill's output is shown next to
  the candidate's and compared with it, but a candidate is never failed because the original
  was wrong, and never passed because the original agrees with it (design 11.1).
* **The original's output is data.** It is parsed as strict JSON and never run or evaluated; what
  is shown of it is escaped, shortened and stripped of secret-shaped text.
* **Nothing is lowered to pass.** A gate that cannot be judged fails. A missing original result
  makes the verdict ``incomplete``, never ``pass``; there is no ``READY`` here, because a
  performance check (STEP 04-02) still stands between ``VALIDATED`` and ``READY``.
"""

import hashlib
import json
import re

from scriptfy import casecheck, plan, schema, security

SCHEMA_VERSION = 1
MAX_ORIGINAL_BYTES = 1024 * 1024
MAX_RUNS = 64
MAX_OUTPUT_TEXT = 64 * 1024
SHOWN = 160
MIN_INDEPENDENT = 2
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
FENCE = re.compile(r"\A```[A-Za-z0-9_-]*\n(.*?)\n?```\Z", re.DOTALL)
TOP_KEYS = frozenset(
    {"schema_version", "plan_hash", "source_hash", "executed_at", "tool", "model", "runs"}
)
RUN_KEYS = frozenset(
    {"case_id", "input_sha256", "output_text", "is_error", "cost_usd", "duration_ms"}
)
GATES = (
    ("G01", "every frozen case passes"),
    ("G02", "every critical requirement is covered and passes"),
    ("G03", "the independent cases pass"),
    ("G04", "the comparison, schemas and cases did not change"),
    ("G05", "the original skill did not change"),
    ("G06", "the candidate is the one that was sealed and approved"),
    ("G07", "the static check has no finding"),
    ("G08", "no external side effect and no limit stop"),
    ("G09", "the original skill's recorded results are complete"),
)
SIDE_EFFECT_CODES = frozenset({"out_violation", "out_files"})
LIMITS_TEXT = (
    "The frozen expected results decide; the original skill's recorded output is shown beside "
    "the candidate's and never changes a verdict by itself.",
    "The original skill was run once per case, by a model: one run shows what happened, not "
    "how often it happens (STEP 04-02 measures repeated runs).",
    "The independent cases were seen by whoever wrote the candidate; they check the "
    "candidate on inputs the plan author hand-calculated, not on inputs nobody saw.",
    "VALIDATED is not READY: speed and token cost are not checked here.",
)


def _safe(value, limit: int = SHOWN) -> str:
    """One short printable line with nothing secret-shaped, however hostile ``value`` is."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = security.redact(text)
    text = "".join(c if c.isprintable() else "?" for c in text)
    return text if len(text) <= limit else text[:limit] + "..."


def _hash_of(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


# ------------------------------------------------------------------ the original's recorded runs


def no_original(reason: str) -> dict:
    """The answer when there are no usable recorded results of the original skill."""
    return {"usable": False, "problems": [_safe(reason)], "hash": None, "runs": {}, "meta": None}


def _refused(problems: list[str]) -> dict:
    return {
        "usable": False,
        "problems": [_safe(p) for p in problems[:5]],
        "hash": None,
        "runs": {},
        "meta": None,
    }


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _label(value, name: str, problems: list[str]) -> None:
    ok = isinstance(value, str) and 0 < len(value) <= 200 and value.isprintable()
    if not ok:
        problems.append(f"{name} must be a printable text of 1 to 200 characters")


def _run_problems(run, position: int, wanted: dict, seen: set, problems: list[str]) -> None:
    where = f"runs[{position}]"
    if not isinstance(run, dict) or set(run) != RUN_KEYS:
        problems.append(f"{where}: the keys must be exactly {sorted(RUN_KEYS)}")
        return
    name = run["case_id"]
    if not isinstance(name, str) or name not in wanted:
        problems.append(f"{where}: unknown case")
        return
    if name in seen:
        problems.append(f"{where}: case {_safe(name, 60)} appears twice")
    seen.add(name)
    if run["input_sha256"] != wanted[name]["input_sha256"]:
        problems.append(f"{where}: the input is not the frozen input of the case")
    text = run["output_text"]
    if not isinstance(text, str) or len(text) > MAX_OUTPUT_TEXT:
        problems.append(
            f"{where}: output_text must be a text of at most {MAX_OUTPUT_TEXT} characters"
        )
    if not isinstance(run["is_error"], bool):
        problems.append(f"{where}: is_error must be true or false")
    cost = run["cost_usd"]
    if cost is not None and (
        isinstance(cost, bool) or not isinstance(cost, int | float) or not 0 <= cost < 1e6
    ):
        problems.append(f"{where}: cost_usd must be a number of 0 or more, or null")
    duration = run["duration_ms"]
    if duration is not None and not (_is_int(duration) and 0 <= duration < 10**9):
        problems.append(f"{where}: duration_ms must be a whole number of 0 or more, or null")


def read_original(raw: bytes, record: dict, cases: list[dict]) -> dict:
    """The original skill's recorded runs, if ``raw`` is a well-formed file for this plan.

    Anything wrong refuses the whole file, with the reasons. Returns ``usable``, ``problems``,
    ``hash`` (of the bytes), ``runs`` (case id -> run) and ``meta``.
    """
    if len(raw) > MAX_ORIGINAL_BYTES:
        return _refused(["the file is larger than 1 MiB"])
    try:
        body = casecheck.parse(raw)
    except (ValueError, RecursionError):
        return _refused(["the file is not strict JSON (no duplicate keys, no NaN)"])
    if not isinstance(body, dict) or set(body) != TOP_KEYS:
        return _refused([f"the keys must be exactly {sorted(TOP_KEYS)}"])
    problems: list[str] = []
    if not _is_int(body["schema_version"]) or body["schema_version"] != SCHEMA_VERSION:
        problems.append(f"schema_version must be {SCHEMA_VERSION}")
    if body["plan_hash"] != record["plan_hash"]:
        problems.append("the results are for another plan")
    if body["source_hash"] != record["plan"]["source"]["source_hash"]:
        problems.append("the results are for another version of the original skill")
    if not isinstance(body["executed_at"], str) or not TIME.match(body["executed_at"]):
        problems.append("executed_at must be a UTC time like 2026-12-17T01:02:03Z")
    _label(body["tool"], "tool", problems)
    _label(body["model"], "model", problems)
    runs = body["runs"]
    if not isinstance(runs, list) or len(runs) > MAX_RUNS:
        problems.append(f"runs must be a list of at most {MAX_RUNS} items")
        return _refused(problems)
    wanted = {c["id"]: c for c in cases}
    seen: set[str] = set()
    for position, run in enumerate(runs):
        _run_problems(run, position, wanted, seen, problems)
    if problems:
        return _refused(problems)
    cost = [r["cost_usd"] for r in runs if r["cost_usd"] is not None]
    duration = [r["duration_ms"] for r in runs if r["duration_ms"] is not None]
    return {
        "usable": True,
        "problems": [],
        "hash": _hash_of(raw),
        "runs": {r["case_id"]: r for r in runs},
        "meta": {
            "executed_at": body["executed_at"],
            "tool": body["tool"],
            "model": body["model"],
            "cost_usd": sum(cost),
            "duration_ms": sum(duration),
        },
    }


def missing(original: dict, cases: list[dict]) -> list[str]:
    """The ids of the frozen cases the original's recorded results do not cover."""
    return [c["id"] for c in cases if c["id"] not in original["runs"]]


# --------------------------------------------------------- the result in the original's text


def extract_result(text: str):
    """``(value, None)`` if ``text`` is exactly one strict-JSON value, plain or in one code fence.

    Anything else (prose around it, two values, a broken value, nothing) is ``(None, problem)``.
    """
    stripped = text.strip()
    if not stripped:
        return None, "the output is empty"
    found = FENCE.match(stripped)
    inner = stripped
    if found:
        inner = found.group(1)
        if "```" in inner:
            return None, "the output holds more than one code block"
    try:
        return casecheck.parse(inner.encode("utf-8")), None
    except (ValueError, RecursionError):
        return (
            None,
            "the output is not exactly one strict JSON value (prose, two values or a broken value)",
        )


def _failure(code: str, message: str) -> dict:
    return {"code": code, "message": _safe(message)}


def judge_original(document: dict, expected, entry: dict | None) -> dict:
    """How the original skill's recorded run did against the frozen expected result.

    ``state`` is ``pass``, ``fail`` or ``missing`` (no recorded run); ``value`` is the result
    that could be read from its output, if any.
    """
    if entry is None:
        return {"state": "missing", "failures": [], "value": None}
    if entry["is_error"]:
        return {
            "state": "fail",
            "failures": [_failure("run_error", "the run of the original skill itself failed")],
            "value": None,
        }
    value, problem = extract_result(entry["output_text"])
    if problem:
        return {"state": "fail", "failures": [_failure("format", problem)], "value": None}
    result_schema = document["contract"]["output"]["result"]["schema"]
    try:
        problems = schema.check(value, result_schema)
    except schema.SchemaUnsupported as exc:
        failure = _failure("unsupported", f"the result schema cannot be judged ({exc})")
        return {"state": "fail", "failures": [failure], "value": value}
    if problems:
        failure = _failure("result_schema", f"the result: {problems[0]}")
        return {"state": "fail", "failures": [failure], "value": value}
    found = casecheck.differences(value, expected, document["comparison"])
    if found:
        failure = _failure("result_differs", f"the result differs: {found[0]}")
        return {"state": "fail", "failures": [failure], "value": value}
    return {"state": "pass", "failures": [], "value": value}


# --------------------------------------------------------- the rows, the coverage, the gates


def _case_state(run: dict | None) -> str:
    if run is None or run["not_run"]:
        return "not_run"
    return "pass" if run["passed"] else "fail"


def _requirement_links(document: dict) -> dict[str, list[str]]:
    links: dict[str, list[str]] = {}
    for group in (document["cases"], document["held_out"]):
        for item in group:
            links[item["id"]] = list(item["requirement_ids"])
    return links


def _rows(document: dict, cases: list[dict], results: list[dict], original: dict) -> list[dict]:
    links = _requirement_links(document)
    by_id = {r["id"]: r for r in results}
    rows = []
    for case in cases:
        run = by_id.get(case["id"])
        state = _case_state(run)
        judged = judge_original(document, case["expected"], original["runs"].get(case["id"]))
        equivalent = None
        candidate = run.get("result_value") if run else None
        if state == "pass" and candidate is not None and judged["state"] != "missing":
            if judged["value"] is None:
                equivalent = False
            else:
                equivalent = not casecheck.differences(
                    candidate, judged["value"], document["comparison"]
                )
        rows.append(
            {
                "id": case["id"],
                "independent": case["independent"],
                "category": case["category"],
                "requirement_ids": links.get(case["id"], []),
                "candidate": state,
                "original": judged["state"],
                "equivalent": equivalent,
                "failures": [
                    {"code": f["code"], "message": _safe(f["message"])}
                    for f in (run["failures"][:2] if run else [])
                ],
                "original_failures": judged["failures"][:2],
            }
        )
    return rows


def _requirements(document: dict, rows: list[dict], static_problems: int) -> list[dict]:
    state = {r["id"]: r["candidate"] for r in rows}
    all_pass = bool(rows) and all(r["candidate"] == "pass" for r in rows)
    checks = {"K01": static_problems == 0, "K02": all_pass}
    out = []
    for requirement in document["requirements"]:
        rid = requirement["id"]
        linked = [
            c["id"] for c in document["cases"] + document["held_out"] if rid in c["requirement_ids"]
        ]
        held = sum(rid in c["requirement_ids"] for c in document["held_out"])
        linked_checks = [
            {"id": c["id"], "result": "pass" if checks.get(c["id"], False) else "fail"}
            for c in document["checks"]
            if rid in c["requirement_ids"]
        ]
        failing = [name for name in linked if state.get(name) != "pass"]
        if not linked and not linked_checks:
            result = "uncovered"
        elif failing or any(c["result"] != "pass" for c in linked_checks):
            result = "fail"
        else:
            result = "pass"
        out.append(
            {
                "id": rid,
                "title": _safe(requirement["title"], 80),
                "critical": requirement["critical"],
                "cases": linked,
                "held_out": held,
                "checks": linked_checks,
                "failing": failing,
                "result": result,
            }
        )
    return out


def _same(values: list, expected) -> bool:
    return bool(values) and all(v is not None and v == expected for v in values)


def _evaluation_detail(document: dict, values: list) -> str:
    wanted = plan.evaluation(document)
    moved = sorted(
        key
        for key in wanted
        for v in values
        if not isinstance(v, dict) or v.get(key) != wanted[key]
    )
    return "changed: " + ", ".join(dict.fromkeys(moved)) if moved else "unchanged"


def _side_effects(cases: list[dict], results: list[dict]) -> list[str]:
    result_name = "result.json"
    by_id = {r["id"]: r for r in results}
    bad = []
    for case in cases:
        run = by_id.get(case["id"])
        if run is None or run["not_run"]:
            continue
        codes = {f["code"] for f in run["failures"]}
        if (
            run["out_files"] != [result_name]
            or run["killed_reason"]
            or run["oom_killed"]
            or not run["container_removed"]
            or codes & SIDE_EFFECT_CODES
        ):
            bad.append(case["id"])
    return bad


def _gate(name: str, passed: bool, detail: str) -> dict:
    title = dict(GATES)[name]
    return {"id": name, "title": title, "passed": passed, "detail": _safe(detail, 240)}


def evaluate(
    document: dict, cases: list[dict], results: list[dict], original: dict, identity: dict,
    static_problems: int,
) -> dict:  # fmt: skip
    """The judgement: a row per case, the requirements, the gates and the verdict.

    ``results`` are the ``run_one`` results (each with ``result_value``, the candidate's result
    if it wrote a readable one). ``identity`` lists what must not have moved: ``evaluation``
    (the hashes that judge a candidate, before and after the run), ``source`` (the original
    skill's content hash, as planned/before/after) and ``candidate`` (sealed, approved, after).
    """
    rows = _rows(document, cases, results, original)
    requirements = _requirements(document, rows, static_problems)
    total = len(rows)
    passed = sum(r["candidate"] == "pass" for r in rows)
    independent = [r for r in rows if r["independent"]]
    critical = [r for r in requirements if r["critical"]]
    critical_ok = sum(r["result"] == "pass" for r in critical)
    gone = missing(original, cases)
    bad_effects = _side_effects(cases, results)
    wanted_evaluation = plan.evaluation(document)
    gates = [
        _gate("G01", total > 0 and passed == total, f"{passed} of {total} cases passed"),
        _gate(
            "G02",
            bool(critical) and critical_ok == len(critical),
            f"{critical_ok} of {len(critical)} critical requirements pass"
            + "".join(f"; {r['id']} {r['result']}" for r in critical if r["result"] != "pass")[
                :120
            ],
        ),
        _gate(
            "G03",
            len(independent) >= MIN_INDEPENDENT
            and all(r["candidate"] == "pass" for r in independent),
            f"{sum(r['candidate'] == 'pass' for r in independent)} of {len(independent)} "
            f"independent cases passed (at least {MIN_INDEPENDENT} are required)",
        ),
        _gate(
            "G04",
            _same(identity["evaluation"], wanted_evaluation),
            _evaluation_detail(document, identity["evaluation"]),
        ),
        _gate(
            "G05",
            _same(identity["source"], document["source"]["source_hash"]),
            "the original skill's content hash is the planned one, before and after"
            if _same(identity["source"], document["source"]["source_hash"])
            else "the original skill's content hash is not the planned one, or it moved",
        ),
        _gate(
            "G06",
            bool(identity["candidate"])
            and identity["candidate"][0] is not None
            and all(v == identity["candidate"][0] for v in identity["candidate"]),
            "sealed, approved and run candidate hashes are equal"
            if len(set(identity["candidate"])) == 1
            else "the candidate hashes differ",
        ),
        _gate("G07", static_problems == 0, f"{static_problems} static finding(s)"),
        _gate(
            "G08",
            not bad_effects,
            "no case wrote anything but the result file or hit a limit"
            if not bad_effects
            else "side effect or limit stop in: "
            + ", ".join(_safe(n, 40) for n in bad_effects[:3]),
        ),
        _gate(
            "G09",
            original["usable"] and not gone,
            "the original skill's recorded results cover every case"
            if original["usable"] and not gone
            else (
                "; ".join(original["problems"][:2])
                if not original["usable"]
                else "no recorded result of the original for: " + ", ".join(gone[:4])
            ),
        ),
    ]
    failed = {g["id"] for g in gates if not g["passed"]}
    if failed & {f"G0{n}" for n in range(1, 9)}:
        verdict = "fail"
    elif failed:
        verdict = "incomplete"
    else:
        verdict = "pass"
    original_states = [r["original"] for r in rows]
    return {
        "verdict": verdict,
        "state": "VALIDATED" if verdict == "pass" else None,
        "changed": bool(failed & {"G04", "G05", "G06"}),
        "rows": rows,
        "requirements": requirements,
        "gates": gates,
        "summary": {
            "cases_total": total,
            "cases_passed": passed,
            "independent_total": len(independent),
            "independent_passed": sum(r["candidate"] == "pass" for r in independent),
            "critical_total": len(critical),
            "critical_passed": critical_ok,
            "original_cases_passed": original_states.count("pass"),
            "original_cases_failed": original_states.count("fail"),
            "original_cases_missing": original_states.count("missing"),
            "equivalent_cases": sum(r["equivalent"] is True for r in rows),
            "evaluation_hashes": wanted_evaluation,
        },
    }
