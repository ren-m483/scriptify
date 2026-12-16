"""The conversion plan: its shape, its traceability and its freeze (STEP 03-01).

A plan (``plan.json``, design section 8.4) says what a converted skill must do before any code
is made: the requirements, the input and output contract, the cases that will judge the
candidate, how it is compared, the efficiency hypothesis, how the original skill may be run,
and where the result goes. It is written by Claude (or a person); like an analysis document it
is **data**. This module parses it strictly, never runs it, and never believes it about
anything Scriptfy decides (rights, approval, origin).

Freezing fixes the plan, the evaluation criteria and the hash of every case file before a
candidate exists, so the criteria cannot be changed to fit the candidate afterwards. The cases
that were not given to the generator (``held_out``) appear in the plan and in the frozen file
only as a label, a category, the requirements they cover and two hashes; their files are never
copied, and ``generation_inputs`` names what a generator may be given and excludes them.

Nothing here runs a program, opens a connection or looks at the process's surroundings. The
files read are the plan, ``cases.json`` and the case files in the folder the user names; links
and special files are not followed, and sizes are limited.
"""

import errno
import hashlib
import json
import os
import re
import stat
import unicodedata
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 1
MAX_BYTES = 256 * 1024
MAX_CASE_FILE_BYTES = 8 * 1024 * 1024
MAX_FROZEN_BYTES = 1024 * 1024
MIN_CASES = 5
MIN_HELD_OUT = 2
CATEGORIES = ("normal", "abnormal", "boundary")
STAGES = ("static", "isolated_run", "review")
KINDS = ("behavior", "safety")
DATA_CLASSES = ("public", "internal", "personal", "confidential", "synthetic")
APPROVALS = ("plan", "convert", "validate", "benchmark", "deploy", "rollback")
PLANNER_KINDS = ("llm", "human")
FROZEN_DIR = "plans"

TOP_KEYS = (
    "schema_version", "source", "planner", "goal", "requirements", "contract", "spec_gaps",
    "comparison", "cases", "held_out", "checks", "efficiency_hypothesis", "original_execution",
    "deploy", "rollback", "approvals_needed",
)  # fmt: skip
CONTRACT_KEYS = (
    "input", "output", "errors", "side_effects", "data_classification", "allowed_paths",
    "allowed_domains", "dependencies", "remaining_ai_judgment",
)  # fmt: skip
CASE_KEYS = ("id", "category", "requirement_ids", "purpose", "input_sha256", "expected_sha256")
HELD_OUT_KEYS = ("id", "category", "requirement_ids", "input_sha256", "expected_sha256")

_HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
_REQUIREMENT = re.compile(r"^R[0-9]{2}$")
_CASE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_GAP_ID = re.compile(r"^G[0-9]{2}$")
_CHECK_ID = re.compile(r"^K[0-9]{2}$")
_ALIAS = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_BAD_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
_NOT_FINITE = object()


class PlanError(ValueError):
    """The plan (or a file it names) cannot be accepted. The message names the place."""


def _fail(where: str, problem: str):
    raise PlanError(f"{where}: {problem}")


# --- reading


def _pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            raise PlanError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _not_finite(_name):
    raise PlanError("the document holds a number that is not finite (NaN or Infinity)")


def _loads(raw: bytes, limit: int, what: str):
    if len(raw) > limit:
        raise PlanError(f"the {what} is larger than {limit // 1024} KiB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise PlanError(f"the {what} is not UTF-8 text") from None
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_not_finite)
    except PlanError:
        raise
    except (ValueError, RecursionError) as exc:
        raise PlanError(f"the {what} is not valid JSON ({type(exc).__name__})") from None


def read_bytes(path: Path | str, limit: int) -> bytes:
    """The bytes of a plain file of at most ``limit`` bytes; links and special files are refused."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise PlanError("is a symbolic link; name the file itself") from None
        raise PlanError(f"could not be read ({exc.strerror})") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise PlanError("is not a regular file")
        if info.st_size > limit:
            raise PlanError(f"is larger than {limit // 1024} KiB")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            data = handle.read(limit + 1)
    finally:
        os.close(fd)
    if len(data) > limit:
        raise PlanError(f"is larger than {limit // 1024} KiB")
    return data


def file_hash(path: Path | str) -> str:
    """``sha256:<hex>`` of a case file (a regular file of at most 8 MiB)."""
    return "sha256:" + hashlib.sha256(read_bytes(path, MAX_CASE_FILE_BYTES)).hexdigest()


def read_file(path: Path | str) -> dict:
    """Read, parse and check the shape of a plan file."""
    return parse(read_bytes(path, MAX_BYTES))


# --- shape


def _text(value, where: str, low: int = 1, high: int = 2000) -> str:
    if not isinstance(value, str):
        _fail(where, "must be text")
    if not low <= len(value) <= high:
        _fail(where, f"must be {low} to {high} characters")
    return value


def _keys(data, where: str, required: tuple, optional: tuple = ()) -> None:
    if not isinstance(data, dict):
        _fail(where or "the plan", "must be an object")
    for key in data:
        if key not in required and key not in optional:
            _fail(f"{where}.{key}" if where else key, f"unexpected key {key!r}")
    for key in required:
        if key not in data:
            _fail(where or key, f"missing key {key!r}")


def _list(value, where: str, low: int, high: int) -> list:
    if not isinstance(value, list):
        _fail(where, "must be a list")
    if not low <= len(value) <= high:
        _fail(where, f"must hold {low} to {high} items")
    return value


def _texts(value, where: str, low: int = 0, high: int = 20) -> list:
    for index, item in enumerate(_list(value, where, low, high)):
        _text(item, f"{where}[{index}]")
    return value


def _flag(value, where: str, expected: bool | None = None) -> None:
    if not isinstance(value, bool) or (expected is not None and value is not expected):
        _fail(where, "must be " + ("true or false" if expected is None else str(expected).lower()))


def _choice(value, where: str, allowed: tuple) -> None:
    if not isinstance(value, str) or value not in allowed:
        _fail(where, f"must be one of {', '.join(allowed)}")


def _match(value, where: str, pattern: re.Pattern, what: str) -> None:
    if not isinstance(value, str) or not pattern.match(value):
        _fail(where, f"must be {what}")


def _relative(value, where: str) -> str:
    _text(value, where, 1, 200)
    parts = value.split("/")
    if value.startswith("/") or "\\" in value or any(p in ("", ".", "..") for p in parts):
        _fail(where, "must be a relative path inside the skill")
    return value


def _walk(value, where: str = "", depth: int = 0) -> None:
    """Every key and text, anywhere, is free of control and format characters; depth is bounded."""
    if depth > 40:
        _fail(where or "the plan", "is nested too deeply")
    if isinstance(value, str):
        for char in value:
            if unicodedata.category(char) in _BAD_CATEGORIES:
                _fail(
                    where or "the plan",
                    f"contains a control or format character (U+{ord(char):04X})",
                )
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _walk(item, f"{where}[{index}]", depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            _walk(key, f"{where}.{key}" if where else str(key), depth + 1)
            _walk(item, f"{where}.{key}" if where else str(key), depth + 1)


def _schema(value, where: str) -> None:
    if not isinstance(value, dict) or not value:
        _fail(where, "must be a JSON Schema object")
    if not any(key in value for key in ("type", "oneOf", "$ref")):
        _fail(where, "must say a type (type, oneOf or $ref)")


def _source(data) -> None:
    _keys(data, "source", ("skill_id", "source_hash", "spec_files"))
    _text(data["skill_id"], "source.skill_id", 1, 1024)
    _match(data["source_hash"], "source.source_hash", _HASH, "sha256:<64 hex digits>")
    for index, name in enumerate(_list(data["spec_files"], "source.spec_files", 1, 20)):
        _relative(name, f"source.spec_files[{index}]")


def _requirements(items, spec_files: list) -> None:
    seen = set()
    for index, item in enumerate(_list(items, "requirements", 1, 40)):
        where = f"requirements[{index}]"
        _keys(item, where, ("id", "title", "statement", "kind", "critical", "source_ref"))
        _match(item["id"], f"{where}.id", _REQUIREMENT, "R followed by two digits (R01)")
        if item["id"] in seen:
            _fail(f"{where}.id", f"duplicate requirement id {item['id']}")
        seen.add(item["id"])
        _text(item["title"], f"{where}.title", 1, 120)
        _text(item["statement"], f"{where}.statement", 1, 1000)
        _choice(item["kind"], f"{where}.kind", KINDS)
        _flag(item["critical"], f"{where}.critical")
        ref = item["source_ref"]
        _keys(ref, f"{where}.source_ref", ("file", "locator"))
        _relative(ref["file"], f"{where}.source_ref.file")
        if ref["file"] not in spec_files:
            _fail(f"{where}.source_ref.file", "must be one of source.spec_files")
        _text(ref["locator"], f"{where}.source_ref.locator", 1, 200)
    if not any(item["critical"] for item in items):
        _fail("requirements", "there must be at least one critical requirement")


def _contract(data) -> None:
    _keys(data, "contract", CONTRACT_KEYS)
    for name in ("input", "output"):
        part = data[name]
        required = (
            ("description", "schema")
            if name == "input"
            else ("format", "description", "schema", "result")
        )
        _keys(part, f"contract.{name}", required)
        _text(part["description"], f"contract.{name}.description", 1, 1000)
        _schema(part["schema"], f"contract.{name}.schema")
    _choice(data["output"]["format"], "contract.output.format", ("json",))
    result = data["output"]["result"]
    _keys(result, "contract.output.result", ("path", "description", "schema"))
    _match(
        result["path"],
        "contract.output.result.path",
        _FILE_NAME,
        "one plain file name (letters, digits, . _ -; at most 64 characters)",
    )
    _text(result["description"], "contract.output.result.description", 1, 1000)
    _schema(result["schema"], "contract.output.result.schema")
    for index, error in enumerate(_list(data["errors"], "contract.errors", 0, 20)):
        where = f"contract.errors[{index}]"
        _keys(error, where, ("code", "when", "fields", "behavior"))
        _text(error["code"], f"{where}.code", 1, 64)
        _text(error["when"], f"{where}.when", 1, 500)
        _texts(error["fields"], f"{where}.fields", 0, 10)
        _text(error["behavior"], f"{where}.behavior", 1, 500)
    _texts(data["side_effects"], "contract.side_effects")
    _choice(data["data_classification"], "contract.data_classification", DATA_CLASSES)
    _keys(data["allowed_paths"], "contract.allowed_paths", ("read", "write"))
    _texts(data["allowed_paths"]["read"], "contract.allowed_paths.read")
    _texts(data["allowed_paths"]["write"], "contract.allowed_paths.write")
    _texts(data["allowed_domains"], "contract.allowed_domains")
    _keys(data["dependencies"], "contract.dependencies", ("runtime", "packages"))
    _text(data["dependencies"]["runtime"], "contract.dependencies.runtime", 1, 64)
    _texts(data["dependencies"]["packages"], "contract.dependencies.packages")
    _texts(data["remaining_ai_judgment"], "contract.remaining_ai_judgment")


def _spec_gaps(items) -> None:
    seen = set()
    for index, item in enumerate(_list(items, "spec_gaps", 0, 20)):
        where = f"spec_gaps[{index}]"
        _keys(item, where, ("id", "topic", "handling"))
        _match(item["id"], f"{where}.id", _GAP_ID, "G followed by two digits (G01)")
        if item["id"] in seen:
            _fail(f"{where}.id", f"duplicate gap id {item['id']}")
        seen.add(item["id"])
        _text(item["topic"], f"{where}.topic", 1, 200)
        _text(item["handling"], f"{where}.handling", 1, 600)


def _comparison(data) -> None:
    _keys(
        data,
        "comparison",
        ("method", "ordered_arrays", "numeric_tolerance", "normalizations", "rationale"),
    )
    _choice(data["method"], "comparison.method", ("parsed_json_equal",))
    _flag(data["ordered_arrays"], "comparison.ordered_arrays")
    tolerance = data["numeric_tolerance"]
    if isinstance(tolerance, bool) or not isinstance(tolerance, int | float) or tolerance < 0:
        _fail("comparison.numeric_tolerance", "must be a number of 0 or more")
    _texts(data["normalizations"], "comparison.normalizations", 0, 10)
    _text(data["rationale"], "comparison.rationale", 1, 600)


def _case_list(items, name: str, keys: tuple, low: int, high: int) -> None:
    for index, item in enumerate(_list(items, name, low, high)):
        where = f"{name}[{index}]"
        _keys(item, where, keys)
        _match(item["id"], f"{where}.id", _CASE_ID, "a lowercase case label such as csv-01-normal")
        _choice(item["category"], f"{where}.category", CATEGORIES)
        for rid_index, rid in enumerate(
            _list(item["requirement_ids"], f"{where}.requirement_ids", 0, 20)
        ):
            _match(
                rid,
                f"{where}.requirement_ids[{rid_index}]",
                _REQUIREMENT,
                "R followed by two digits",
            )
        if "purpose" in keys:
            _text(item["purpose"], f"{where}.purpose", 1, 300)
        for key in ("input_sha256", "expected_sha256"):
            _match(item[key], f"{where}.{key}", _HASH, "sha256:<64 hex digits>")


def _cases(data) -> None:
    _case_list(data["cases"], "cases", CASE_KEYS, MIN_CASES, 50)
    _case_list(data["held_out"], "held_out", HELD_OUT_KEYS, MIN_HELD_OUT, 50)
    ids = [c["id"] for c in data["cases"]] + [c["id"] for c in data["held_out"]]
    for case_id in ids:
        if ids.count(case_id) > 1:
            _fail("cases", f"duplicate case id {case_id}")
    for category in CATEGORIES:
        if not any(c["category"] == category for c in data["cases"]):
            _fail("cases", f"there is no {category} case")


def _checks(items) -> None:
    seen = set()
    for index, item in enumerate(_list(items, "checks", 0, 40)):
        where = f"checks[{index}]"
        _keys(item, where, ("id", "stage", "requirement_ids", "statement"))
        _match(item["id"], f"{where}.id", _CHECK_ID, "K followed by two digits (K01)")
        if item["id"] in seen:
            _fail(f"{where}.id", f"duplicate check id {item['id']}")
        seen.add(item["id"])
        _choice(item["stage"], f"{where}.stage", STAGES)
        for rid_index, rid in enumerate(
            _list(item["requirement_ids"], f"{where}.requirement_ids", 0, 20)
        ):
            _match(
                rid,
                f"{where}.requirement_ids[{rid_index}]",
                _REQUIREMENT,
                "R followed by two digits",
            )
        _text(item["statement"], f"{where}.statement", 1, 500)


def _hypothesis_and_original(data) -> None:
    hypothesis = data["efficiency_hypothesis"]
    _keys(
        hypothesis,
        "efficiency_hypothesis",
        ("statement", "metric", "threshold", "status", "measured_in"),
    )
    for key in ("statement", "metric", "threshold", "measured_in"):
        _text(hypothesis[key], f"efficiency_hypothesis.{key}", 1, 600)
    _choice(hypothesis["status"], "efficiency_hypothesis.status", ("unverified",))
    original = data["original_execution"]
    _keys(
        original, "original_execution", ("area", "requires_user_approval", "executed", "procedure")
    )
    _choice(original["area"], "original_execution.area", ("test_area_only",))
    _flag(original["requires_user_approval"], "original_execution.requires_user_approval", True)
    _flag(original["executed"], "original_execution.executed", False)
    _texts(original["procedure"], "original_execution.procedure", 1, 20)


def _deploy_and_rollback(data) -> None:
    deploy = data["deploy"]
    _keys(deploy, "deploy", ("alias", "target", "original_changed", "approval"))
    _match(deploy["alias"], "deploy.alias", _ALIAS, "a lowercase skill name")
    if len(deploy["alias"]) > 64:
        _fail("deploy.alias", "must be at most 64 characters")
    _text(deploy["target"], "deploy.target", 1, 300)
    _flag(deploy["original_changed"], "deploy.original_changed", False)
    _choice(deploy["approval"], "deploy.approval", ("required",))
    rollback = data["rollback"]
    _keys(rollback, "rollback", ("method", "approval"))
    _text(rollback["method"], "rollback.method", 1, 600)
    _choice(rollback["approval"], "rollback.approval", ("required",))
    needed = _list(data["approvals_needed"], "approvals_needed", 1, len(APPROVALS))
    for index, item in enumerate(needed):
        _choice(item, f"approvals_needed[{index}]", APPROVALS)
    if len(set(needed)) != len(needed):
        _fail("approvals_needed", "must not repeat an operation")


def validate(data) -> dict:
    """Check the shape and the numbers of a parsed plan; ``PlanError`` at the first problem."""
    _keys(data, "", TOP_KEYS)
    _walk(data)
    if data["schema_version"] != SCHEMA_VERSION or isinstance(data["schema_version"], bool):
        _fail("schema_version", f"must be {SCHEMA_VERSION}")
    _source(data["source"])
    _keys(data["planner"], "planner", ("kind", "label"))
    _choice(data["planner"]["kind"], "planner.kind", PLANNER_KINDS)
    _text(data["planner"]["label"], "planner.label", 1, 64)
    _text(data["goal"], "goal", 1, 1000)
    _requirements(data["requirements"], data["source"]["spec_files"])
    _contract(data["contract"])
    _spec_gaps(data["spec_gaps"])
    _comparison(data["comparison"])
    _cases(data)
    _checks(data["checks"])
    _hypothesis_and_original(data)
    _deploy_and_rollback(data)
    return data


def parse(raw: bytes) -> dict:
    """Parse plan bytes strictly and check the shape. Raises ``PlanError``."""
    return validate(_loads(raw, MAX_BYTES, "document"))


# --- the hash


def canonical(document) -> bytes:
    """The one byte form of a JSON value that is hashed: sorted keys, no spaces, UTF-8."""
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def hash_json(document) -> str:
    return "sha256:" + hashlib.sha256(canonical(document)).hexdigest()


def plan_hash(document: dict) -> str:
    """The identity of a plan: the same content gives the same hash whatever the key order."""
    return hash_json(document)


# --- traceability


def traceability(document: dict) -> tuple[list[dict], list[str]]:
    """(the requirement-to-test table, the gaps). A gap stops the plan (AT-05-09).

    A critical ``behavior`` requirement needs a case in ``cases`` (the ones a generator may
    see); a held-out case alone is not enough. A critical ``safety`` requirement needs a check.
    Every case and check must name known requirements, and at least one.
    """
    requirements = {r["id"]: r for r in document["requirements"]}
    rows, gaps = [], []
    for requirement in document["requirements"]:
        rid = requirement["id"]
        seen = [c["id"] for c in document["cases"] if rid in c["requirement_ids"]]
        held = sum(rid in c["requirement_ids"] for c in document["held_out"])
        checks = [c["id"] for c in document["checks"] if rid in c["requirement_ids"]]
        rows.append(
            {
                "id": rid,
                "title": requirement["title"],
                "kind": requirement["kind"],
                "critical": requirement["critical"],
                "cases": seen,
                "held_out": held,
                "checks": checks,
            }
        )
        if requirement["critical"] and requirement["kind"] == "behavior" and not seen:
            gaps.append(f"{rid}: the critical requirement '{requirement['title']}' has no case")
        if requirement["critical"] and requirement["kind"] == "safety" and not checks:
            gaps.append(f"{rid}: the critical requirement '{requirement['title']}' has no check")
    tests = [("case", c) for c in document["cases"]] + [
        ("held_out case", c) for c in document["held_out"]
    ]
    tests += [("check", c) for c in document["checks"]]
    for kind, test in tests:
        if not test["requirement_ids"]:
            gaps.append(f"{kind} {test['id']}: covers no requirement")
        for rid in test["requirement_ids"]:
            if rid not in requirements:
                gaps.append(f"{kind} {test['id']}: names the unknown requirement {rid}")
    return rows, gaps


def counts(document: dict) -> dict:
    return {
        "requirements": len(document["requirements"]),
        "critical": sum(r["critical"] for r in document["requirements"]),
        "cases": len(document["cases"]),
        "held_out": len(document["held_out"]),
        "checks": len(document["checks"]),
    }


# --- the cases folder


def load_index(cases_root: Path | str) -> dict[str, dict]:
    """``{id: {independent, input, expected}}`` from ``cases.json`` in the folder."""
    try:
        raw = read_bytes(Path(cases_root) / "cases.json", MAX_BYTES)
    except PlanError as exc:
        raise PlanError(f"cases.json {exc}") from None
    data = _loads(raw, MAX_BYTES, "cases.json")
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise PlanError("cases.json must be an object with a list 'cases'")
    index = {}
    for position, entry in enumerate(data["cases"]):
        where = f"cases.json cases[{position}]"
        if not isinstance(entry, dict):
            raise PlanError(f"{where} must be an object")
        for key in ("id", "independent", "input", "expected"):
            if key not in entry:
                raise PlanError(f"{where} has no {key!r}")
        if not isinstance(entry["id"], str) or not isinstance(entry["independent"], bool):
            raise PlanError(f"{where}: id must be text and independent true or false")
        for key in ("input", "expected"):
            _relative(entry[key], f"{where}.{key}")
        if entry["id"] in index:
            raise PlanError(f"cases.json lists {entry['id']} twice")
        index[entry["id"]] = {
            "independent": entry["independent"],
            "input": entry["input"],
            "expected": entry["expected"],
        }
    return index


def _case_file(cases_root: Path, relative: str) -> str:
    """The hash of one case file, which must lie inside ``cases_root`` and be a plain file."""
    path = cases_root / relative
    base = Path(os.path.realpath(cases_root))
    if base not in Path(os.path.realpath(path)).parents:
        raise PlanError("lies outside the cases folder (a link on the way)")
    return file_hash(path)


def check_files(document: dict, cases_root: Path | str) -> list[str]:
    """What is wrong between the plan and the case files. An empty list means all match."""
    root = Path(cases_root)
    try:
        index = load_index(root)
    except PlanError as exc:
        return [str(exc)]
    problems = []
    planned = [("case", c, False) for c in document["cases"]]
    planned += [("held_out case", c, True) for c in document["held_out"]]
    for kind, case, independent in planned:
        entry = index.get(case["id"])
        if entry is None:
            problems.append(f"{kind} {case['id']}: is not in cases.json")
            continue
        if entry["independent"] is not independent:
            problems.append(
                f"{kind} {case['id']}: cases.json says "
                f"independent={str(entry['independent']).lower()}"
            )
        for name, key in (("input", "input_sha256"), ("expected", "expected_sha256")):
            try:
                actual = _case_file(root, entry[name])
            except PlanError as exc:
                problems.append(f"{kind} {case['id']}: the {name} file {exc}")
                continue
            if actual != case[key]:
                problems.append(f"{kind} {case['id']}: the {name} file does not match its hash")
    known = {c["id"] for c in document["cases"]} | {c["id"] for c in document["held_out"]}
    problems += [
        f"cases.json lists {name}, which the plan does not" for name in index if name not in known
    ]
    return problems


def generation_inputs(document: dict, index: dict[str, dict]) -> list[str]:
    """What a generator may be given: the plan and the files of the generation cases only."""
    inputs = ["plan"]
    for case in document["cases"]:
        entry = index.get(case["id"])
        if entry is not None:
            inputs += [entry["input"], entry["expected"]]
    return inputs


# --- freezing


def evaluation(document: dict) -> dict:
    """The hashes of what judges a candidate: how it is compared, its schemas, every case."""
    output = document["contract"]["output"]
    rows = [
        [c["id"], independent, c["category"], c["input_sha256"], c["expected_sha256"]]
        for independent, group in ((False, document["cases"]), (True, document["held_out"]))
        for c in group
    ]
    return {
        "comparison_hash": hash_json(document["comparison"]),
        "output_schema_hash": hash_json(
            {
                "schema": output["schema"],
                "result": {"path": output["result"]["path"], "schema": output["result"]["schema"]},
            }
        ),
        "cases_hash": hash_json(sorted(rows)),
    }


def frozen_cases(document: dict) -> list[dict]:
    return [
        {
            "id": c["id"],
            "independent": independent,
            "category": c["category"],
            "input_sha256": c["input_sha256"],
            "expected_sha256": c["expected_sha256"],
        }
        for independent, group in ((False, document["cases"]), (True, document["held_out"]))
        for c in group
    ]


def _time(now: datetime) -> str:
    return now.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def freeze_record(document: dict, cases_root: Path | str, now: datetime, tool: dict) -> dict:
    """The record to keep. The caller has checked the plan and the files."""
    index = load_index(cases_root)
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": tool,
        "plan_hash": plan_hash(document),
        "plan": document,
        "frozen": {
            "frozen_at": _time(now),
            "evaluation": evaluation(document),
            "cases": frozen_cases(document),
            "generation_inputs": generation_inputs(document, index),
        },
        "approval": {"operation": "plan", "consumed": True},
    }


def frozen_name(digest: str) -> str:
    return f"plan-{digest[7:23]}.json"


def frozen_path(state_dir: Path | str, digest: str) -> Path:
    return Path(state_dir) / FROZEN_DIR / frozen_name(digest)


def prepare(state_dir: Path | str, digest: str) -> Path:
    """Make sure the frozen file can be written, creating nothing but the folder.

    Raises ``PlanError`` if it exists already or the folder cannot be used; done before an
    approval is used up, so a failure here costs nothing.
    """
    folder = Path(state_dir) / FROZEN_DIR
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as exc:
        raise PlanError(f"the folder for frozen plans cannot be used ({exc.strerror})") from None
    if folder.is_symlink() or not folder.is_dir() or not os.access(folder, os.W_OK):
        raise PlanError("the folder for frozen plans cannot be used")
    target = frozen_path(state_dir, digest)
    if os.path.lexists(target):
        raise PlanError(f"this plan is already frozen ({target.name}); nothing was written")
    return target


def write_frozen(target: Path, record: dict) -> None:
    """Create the frozen file (mode 0600). It never replaces a file."""
    data = (json.dumps(record, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(target, flags, 0o600)
    except FileExistsError:
        raise PlanError(
            f"this plan is already frozen ({target.name}); nothing was written"
        ) from None
    except OSError as exc:
        raise PlanError(f"the frozen plan cannot be written ({exc.strerror})") from None
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    except OSError as exc:
        raise PlanError(f"the frozen plan cannot be written ({exc.strerror})") from None


def read_frozen(path: Path | str) -> dict:
    """Read a frozen file and check that it has the form of one. Raises ``PlanError``."""
    data = _loads(read_bytes(path, MAX_FROZEN_BYTES), MAX_FROZEN_BYTES, "frozen file")
    _keys(
        data, "frozen file", ("schema_version", "tool", "plan_hash", "plan", "frozen", "approval")
    )
    if data["schema_version"] != SCHEMA_VERSION:
        _fail("frozen file.schema_version", f"must be {SCHEMA_VERSION}")
    _match(data["plan_hash"], "frozen file.plan_hash", _HASH, "sha256:<64 hex digits>")
    validate(data["plan"])
    frozen = data["frozen"]
    _keys(frozen, "frozen", ("frozen_at", "evaluation", "cases", "generation_inputs"))
    _keys(
        frozen["evaluation"],
        "frozen.evaluation",
        ("comparison_hash", "output_schema_hash", "cases_hash"),
    )
    for key, value in frozen["evaluation"].items():
        _match(value, f"frozen.evaluation.{key}", _HASH, "sha256:<64 hex digits>")
    _list(frozen["cases"], "frozen.cases", 1, 100)
    _texts(frozen["generation_inputs"], "frozen.generation_inputs", 1, 300)
    return data


def verify(record: dict, cases_root: Path | str, file_name: str | None = None) -> list[str]:
    """What differs from the moment of the freeze. An empty list means nothing changed."""
    document = record["plan"]
    changes = []
    digest = plan_hash(document)
    if digest != record["plan_hash"]:
        changes.append("the plan in the file no longer gives the recorded plan_hash")
    if file_name is not None and file_name != frozen_name(record["plan_hash"]):
        changes.append(f"the file name {file_name} does not match the recorded plan_hash")
    frozen = record["frozen"]
    for key, value in evaluation(document).items():
        if frozen["evaluation"][key] != value:
            changes.append(f"evaluation.{key} differs from the plan")
    expected = frozen_cases(document)
    if frozen["cases"] != expected:
        recorded = {c["id"]: c for c in frozen["cases"]}
        planned = {c["id"] for c in expected}
        changes += [
            f"case {c['id']}: differs from the plan" for c in expected if recorded.get(c["id"]) != c
        ]
        changes += [f"case {name}: is not in the plan" for name in recorded if name not in planned]
    changes += check_files(document, cases_root)
    try:
        index = load_index(cases_root)
    except PlanError:
        return changes
    if frozen["generation_inputs"] != generation_inputs(document, index):
        changes.append("generation_inputs differs from what the plan allows")
    return changes


def summary(document: dict) -> dict:
    """What a person is shown before approving a plan."""
    return counts(document) | {
        "skill_id": document["source"]["skill_id"],
        "data_classification": document["contract"]["data_classification"],
        "side_effects": list(document["contract"]["side_effects"]),
        "allowed_read": list(document["contract"]["allowed_paths"]["read"]),
        "allowed_write": list(document["contract"]["allowed_paths"]["write"]),
        "allowed_domains": list(document["contract"]["allowed_domains"]),
        "alias": document["deploy"]["alias"],
    }
