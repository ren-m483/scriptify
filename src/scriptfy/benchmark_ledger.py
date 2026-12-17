"""The ledger of benchmark verdicts (STEP 04-02).

Each ``scriptfy convert benchmark`` run that reaches a verdict (``pass``, ``hold`` or
``unverified``) adds one record to ``<state dir>/benchmarks.json``. The file is kept like the
approvals and the validation ledger (``scriptfy.declarations``): mode 0600 in a 0700 directory,
a hash chain, atomic writes under a lock, and nothing used or added if anything about the file
is wrong.

A candidate is ``READY`` when the *latest* record for its plan and hash is a ``pass`` that rests
on a ``pass`` record of the validation ledger (the state ``VALIDATED``) for the same candidate.
The state is never kept apart from the results that earned it (design section 16). A record
cannot be written without that validation record, so a benchmark never makes a candidate
``READY`` that was not validated.
"""

import re
import uuid
from datetime import UTC, datetime

from scriptfy import declarations
from scriptfy.benchmark import REASONS, VERDICTS
from scriptfy.declarations import HASH, Store, StoreError, record_hash  # noqa: F401

STORE_FILE = "benchmarks.json"
LOCK_FILE = "benchmarks.lock"
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
ID = re.compile(r"^[0-9a-f]{32}$")
PERCENT = re.compile(r"^-?\d{1,9}\.\d\d$")
RECORD_KEYS = frozenset(
    {
        "record_id", "kind", "skill_id", "plan_hash", "candidate_hash", "validation_record_id",
        "verdict", "reasons", "results_hash", "evaluation_hash", "token_reduction_percent",
        "time_reduction_percent", "created_at", "prev", "hash",
    }
)  # fmt: skip
MESSAGES = {
    "not_validated": (
        "there is no passing validation of this candidate to rest on; run "
        "`scriptfy convert validate` first"
    ),
}


class Refused(Exception):
    """The verdict may not be recorded. ``reason`` is a code of ``MESSAGES``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _hash(value: object) -> bool:
    return isinstance(value, str) and HASH.match(value) is not None


def _percent(value: object) -> bool:
    return value is None or (isinstance(value, str) and PERCENT.match(value) is not None)


def _fields_ok(record: dict) -> bool:
    reasons, verdict = record["reasons"], record["verdict"]
    return (
        isinstance(record["skill_id"], str)
        and 0 < len(record["skill_id"]) <= 1024
        and _hash(record["plan_hash"])
        and _hash(record["candidate_hash"])
        and isinstance(record["validation_record_id"], str)
        and ID.match(record["validation_record_id"]) is not None
        and verdict in VERDICTS
        and isinstance(reasons, list)
        and all(isinstance(r, str) and r in REASONS for r in reasons)
        and len(set(reasons)) == len(reasons)
        and bool(reasons) == (verdict != "pass")
        and _hash(record["results_hash"])
        and _hash(record["evaluation_hash"])
        and _percent(record["token_reduction_percent"])
        and _percent(record["time_reduction_percent"])
    )


def _record_ok(record: object) -> bool:
    if not isinstance(record, dict) or set(record) != RECORD_KEYS:
        return False
    return (
        record["kind"] == "benchmark"
        and isinstance(record["record_id"], str)
        and ID.match(record["record_id"]) is not None
        and isinstance(record["created_at"], str)
        and TIME.match(record["created_at"]) is not None
        and (record["prev"] is None or _hash(record["prev"]))
        and _hash(record["hash"])
        and _fields_ok(record)
    )


def _parse(data: bytes) -> Store:
    return declarations._parse(data, _record_ok)  # noqa: SLF001 - same ledger rules


def read(state_dir) -> Store:
    """Read the ledger. Creates nothing. A missing ledger is ``absent``, which is normal."""
    return declarations.read_file(state_dir, STORE_FILE, _parse)


def _rests_on(validation: dict, skill_id: str, plan_hash: str, candidate_hash: str) -> bool:
    return (
        validation.get("verdict") == "pass"
        and validation.get("skill_id") == skill_id
        and validation.get("plan_hash") == plan_hash
        and validation.get("candidate_hash") == candidate_hash
    )


def latest(records: list[dict], skill_id: str, plan_hash: str, candidate_hash: str) -> dict | None:
    """The newest verdict for this skill, plan and candidate, or ``None``."""
    mine = [
        r
        for r in records
        if r["skill_id"] == skill_id
        and r["plan_hash"] == plan_hash
        and r["candidate_hash"] == candidate_hash
    ]
    return mine[-1] if mine else None


def ready(
    records: list[dict], validations: list[dict], skill_id: str, plan_hash: str, candidate_hash: str
) -> bool:
    """Is this candidate ``READY``: validated, and its latest benchmark verdict is ``pass``?"""
    newest = latest(records, skill_id, plan_hash, candidate_hash)
    if newest is None or newest["verdict"] != "pass":
        return False
    return any(
        v.get("record_id") == newest["validation_record_id"]
        and _rests_on(v, skill_id, plan_hash, candidate_hash)
        for v in validations
    )


def _check(fields: dict) -> None:
    probe = {
        **fields,
        "kind": "benchmark",
        "record_id": "0" * 32,
        "created_at": "2026-01-01T00:00:00Z",
        "prev": None,
        "hash": "sha256:" + "0" * 64,
    }
    if not _record_ok(probe):
        raise ValueError("a benchmark record needs valid fields")


def record(
    state_dir, validations: list[dict], *, skill_id: str, plan_hash: str, candidate_hash: str,
    validation_record_id: str, verdict: str, reasons: list[str], results_hash: str,
    evaluation_hash: str, token_reduction_percent: str | None,
    time_reduction_percent: str | None, now: datetime | None = None,
) -> dict:  # fmt: skip
    """Add one verdict. Raises ``Refused`` if no passing validation of this candidate (the one
    named) is among ``validations``, ``ValueError`` for bad fields, ``StoreError`` if the ledger
    cannot be trusted or written (nothing is changed in any of those cases)."""
    fields = {
        "skill_id": skill_id,
        "plan_hash": plan_hash,
        "candidate_hash": candidate_hash,
        "validation_record_id": validation_record_id,
        "verdict": verdict,
        "reasons": list(reasons),
        "results_hash": results_hash,
        "evaluation_hash": evaluation_hash,
        "token_reduction_percent": token_reduction_percent,
        "time_reduction_percent": time_reduction_percent,
    }
    _check(fields)
    if not any(
        v.get("record_id") == validation_record_id
        and _rests_on(v, skill_id, plan_hash, candidate_hash)
        for v in validations
    ):
        raise Refused("not_validated")
    moment = (now or datetime.now(UTC)).replace(microsecond=0)

    def build(store: Store) -> dict:
        full = {
            "record_id": uuid.uuid4().hex,
            "kind": "benchmark",
            "created_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "prev": store.records[-1]["hash"] if store.records else None,
        } | fields
        full["hash"] = record_hash(full)
        return full

    return declarations.mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)
