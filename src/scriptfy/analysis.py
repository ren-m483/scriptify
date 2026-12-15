"""The analysis document: what Claude (or a person) says about one skill (STEP 02-03).

Scriptfy does not read a skill's text to understand it and does not call an AI. The analysis is
done elsewhere, by Claude, which hands Scriptfy a structured document. That document is data
from an AI that has read the skill's text, so it is treated like that text: validated strictly,
never run, never believed about anything Scriptfy decides itself.

An analysis can say what the skill's steps are (``units``), which of them are deterministic, how
each could be implemented (``techniques``), three judgments with reasons (``scores``) and what
blocks the conversion (``blockers``). It cannot state a right, a frequency, a type, an
eligibility or a rank: those keys are refused, and a ``rights`` blocker is refused too
(``scriptfy.classification`` derives them). See docs/specs/classification.md.

Every defect raises ``AnalysisError`` with the place of the defect. Text fields hold no control
or format characters, so they can be shown on a terminal as they are.
"""

import errno
import json
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path

MAX_BYTES = 64 * 1024
MAX_UNITS = 40
MAX_BLOCKERS = 10
SCHEMA_VERSION = 1

DETERMINISM = ("deterministic", "judgment", "unclear")
TECHNIQUES = ("python", "posix_sh", "playwright", "reuse_existing", "claude")
BLOCKER_CATEGORIES = ("safety", "environment", "spec_unclear")
SCORED = ("effect", "verifiability", "maintainability")
TYPES = ("A", "B", "C")
ANALYST_KINDS = ("llm", "human")

_UNIT_ID = re.compile(r"^u[1-9][0-9]?$")
_HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
_BAD_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
_NOT_FINITE = object()  # what NaN / Infinity parse to; refused where they are found

TOP_KEYS = (
    "schema_version", "skill_id", "source_hash", "analyst", "claimed_type", "units",
    "techniques", "scores", "blockers",
)  # fmt: skip
UNIT_KEYS = (
    "unit_id", "title", "purpose", "inputs", "outputs", "conditions", "exceptions",
    "external_dependencies", "side_effects", "determinism", "judgment_note", "source_refs",
    "verification",
)  # fmt: skip
UNIT_LISTS = (
    "inputs", "outputs", "conditions", "exceptions", "external_dependencies", "side_effects",
)  # fmt: skip
USER_STATES = {
    "frequency": "the user states the frequency (--frequency); the analysis cannot",
}


class AnalysisError(ValueError):
    """The analysis document cannot be accepted. The message names the place."""


def _fail(where: str, problem: str):
    raise AnalysisError(f"{where}: {problem}")


# --- strict JSON


def _pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            raise AnalysisError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _load(raw: bytes):
    if len(raw) > MAX_BYTES:
        raise AnalysisError("the document is larger than 64 KiB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise AnalysisError("the document is not UTF-8 text") from None
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=lambda _name: _NOT_FINITE)
    except AnalysisError:
        raise
    except (ValueError, RecursionError) as exc:
        raise AnalysisError(f"the document is not valid JSON ({type(exc).__name__})") from None


# --- shape checks


def _text(value, where: str, low: int = 1, high: int = 300) -> str:
    if not isinstance(value, str):
        _fail(where, "must be text")
    if not low <= len(value) <= high:
        _fail(where, f"must be {low} to {high} characters")
    for char in value:
        if unicodedata.category(char) in _BAD_CATEGORIES:
            _fail(where, f"contains a control or format character (U+{ord(char):04X})")
    return value


def _keys(data, where: str, required: tuple, optional: tuple = ()) -> None:
    if not isinstance(data, dict):
        _fail(where, "must be an object")
    for key in data:
        if key not in required and key not in optional:
            note = USER_STATES.get(key)
            _fail(f"{where}.{key}" if where else key, note or f"unexpected key {key!r}")
    for key in required:
        if key not in data:
            _fail(where or key, f"missing key {key!r}")


def _list(value, where: str, low: int, high: int) -> list:
    if not isinstance(value, list):
        _fail(where, "must be a list")
    if not low <= len(value) <= high:
        _fail(where, f"must hold {low} to {high} items")
    return value


def _relative(file, where: str) -> str:
    _text(file, where, 1, 200)
    parts = file.split("/")
    if file.startswith("/") or "\\" in file or any(p in ("", ".", "..") for p in parts):
        _fail(where, "must be a relative path inside the skill")
    return file


def _refs(value, where: str) -> None:
    for i, item in enumerate(_list(value, where, 1, 5)):
        _keys(item, f"{where}[{i}]", ("file", "locator"))
        _relative(item["file"], f"{where}[{i}].file")
        _text(item["locator"], f"{where}[{i}].locator", 1, 80)


def _unit(unit, where: str) -> None:
    _keys(unit, where, UNIT_KEYS)
    if not isinstance(unit["unit_id"], str) or not _UNIT_ID.match(unit["unit_id"]):
        _fail(f"{where}.unit_id", "must be u1 to u99")
    _text(unit["title"], f"{where}.title", 1, 80)
    _text(unit["purpose"], f"{where}.purpose", 1, 300)
    _text(unit["verification"], f"{where}.verification", 1, 200)
    for key in UNIT_LISTS:
        for i, item in enumerate(_list(unit[key], f"{where}.{key}", 0, 10)):
            _text(item, f"{where}.{key}[{i}]", 1, 200)
    if not isinstance(unit["determinism"], str) or unit["determinism"] not in DETERMINISM:
        _fail(f"{where}.determinism", "must be deterministic, judgment or unclear")
    note = unit["judgment_note"]
    if unit["determinism"] == "judgment":
        _text(note, f"{where}.judgment_note", 1, 300)
    elif note is not None:
        _fail(f"{where}.judgment_note", "is only for a judgment unit; use null")
    _refs(unit["source_refs"], f"{where}.source_refs")


def _techniques(items, units: list) -> None:
    kinds = {u["unit_id"]: u["determinism"] for u in units}
    seen: set[str] = set()
    for i, item in enumerate(_list(items, "techniques", 1, MAX_UNITS)):
        where = f"techniques[{i}]"
        _keys(item, where, ("unit_ids", "technique", "rationale"))
        if not isinstance(item["technique"], str) or item["technique"] not in TECHNIQUES:
            _fail(f"{where}.technique", f"must be one of {', '.join(TECHNIQUES)}")
        _text(item["rationale"], f"{where}.rationale", 1, 300)
        for uid in _list(item["unit_ids"], f"{where}.unit_ids", 1, MAX_UNITS):
            if uid not in kinds:
                _fail(f"{where}.unit_ids", f"{uid!r} is not a unit of this analysis")
            if uid in seen:
                _fail(f"{where}.unit_ids", f"{uid!r} appears in more than one technique")
            seen.add(uid)
            if kinds[uid] != "deterministic" and item["technique"] != "claude":
                _fail(
                    f"{where}.technique",
                    f"{uid} needs judgment or is unclear: it stays with claude, not code",
                )
    missing = sorted(set(kinds) - seen)
    if missing:
        _fail("techniques", f"{missing[0]!r} has no technique")


def _scores(scores) -> None:
    _keys(scores, "scores", SCORED)
    for name in SCORED:
        _keys(scores[name], f"scores.{name}", ("value", "rationale"))
        value = scores[name]["value"]
        if type(value) is not int or not 0 <= value <= 5:
            _fail(f"scores.{name}.value", "must be a whole number from 0 to 5")
        _text(scores[name]["rationale"], f"scores.{name}.rationale", 1, 300)


def _blockers(items) -> None:
    for i, item in enumerate(_list(items, "blockers", 0, MAX_BLOCKERS)):
        where = f"blockers[{i}]"
        _keys(item, where, ("category", "detail"), ("source_refs",))
        if not isinstance(item["category"], str) or item["category"] not in BLOCKER_CATEGORIES:
            _fail(
                f"{where}.category",
                "must be safety, environment or spec_unclear (rights come from the policy)",
            )
        _text(item["detail"], f"{where}.detail", 1, 300)
        if "source_refs" in item:
            _refs(item["source_refs"], f"{where}.source_refs")


def parse(raw: bytes) -> dict:
    """The analysis document in ``raw``, if it is acceptable; ``AnalysisError`` otherwise."""
    data = _load(raw)
    if not isinstance(data, dict):
        _fail("document", "must be a JSON object")
    _keys(data, "", TOP_KEYS)
    if type(data["schema_version"]) is not int or data["schema_version"] != SCHEMA_VERSION:
        _fail("schema_version", "must be 1")
    _text(data["skill_id"], "skill_id", 1, 300)
    if not isinstance(data["source_hash"], str) or not _HASH.match(data["source_hash"]):
        _fail("source_hash", "must be sha256: and 64 lower-case hex digits")
    _keys(data["analyst"], "analyst", ("kind", "label"))
    kind = data["analyst"]["kind"]
    if not isinstance(kind, str) or kind not in ANALYST_KINDS:
        _fail("analyst.kind", "must be llm or human")
    _text(data["analyst"]["label"], "analyst.label", 1, 64)
    if not isinstance(data["claimed_type"], str) or data["claimed_type"] not in TYPES:
        _fail("claimed_type", "must be A, B or C")
    units = _list(data["units"], "units", 1, MAX_UNITS)
    ids: set[str] = set()
    for i, unit in enumerate(units):
        _unit(unit, f"units[{i}]")
        if unit["unit_id"] in ids:
            _fail(f"units[{i}].unit_id", f"{unit['unit_id']!r} is used twice")
        ids.add(unit["unit_id"])
    _techniques(data["techniques"], units)
    _scores(data["scores"])
    _blockers(data["blockers"])
    return data


def check_files(document: dict, files) -> None:
    """Every referenced file is one of the skill's own files (the scan's file list)."""
    known = set(files)
    refs = [r for u in document["units"] for r in u["source_refs"]]
    refs += [r for b in document["blockers"] for r in b.get("source_refs", [])]
    for item in refs:
        if item["file"] not in known:
            _fail("source_refs", f"{item['file']!r} is not a file of this skill")


def read_file(path: Path) -> dict:
    """Read and parse an analysis file. Links, special files and big files are refused."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise AnalysisError("is a symbolic link; name the file itself") from None
        raise AnalysisError(f"could not be read ({exc.strerror})") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise AnalysisError("is not a regular file")
        if info.st_size > MAX_BYTES:
            raise AnalysisError("is larger than 64 KiB")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            raw = handle.read(MAX_BYTES + 1)
    finally:
        os.close(fd)
    return parse(raw)


def read_stdin() -> dict:
    """Read and parse an analysis document from standard input (``--analysis -``).

    A terminal is refused at once: nothing waits for a person to type a document. No more than
    64 KiB (plus one byte, to see that there is more) is read, so a huge or endless input is
    cut off. The document is checked exactly like one read from a file.
    """
    stream = sys.stdin
    if stream is None or getattr(stream, "buffer", None) is None:
        raise AnalysisError("there is no standard input to read")
    if stream.isatty():
        raise AnalysisError("standard input is a terminal; pipe the document in")
    raw = stream.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise AnalysisError("is larger than 64 KiB")
    return parse(raw)
