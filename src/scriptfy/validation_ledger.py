"""The ledger of validation results, and the limit on automatic retries (STEP 04-01).

Each ``scriptfy convert validate`` run that reaches a verdict adds one record: ``pass``, ``fail``
or ``incomplete``. The ledger is ``<state dir>/validations.json``, kept like the approvals
(``scriptfy.declarations``): mode 0600 in a 0700 directory, a hash chain, atomic writes under a
lock, and nothing used or added if anything about the file is wrong. A ``pass`` record for a
plan and a candidate hash *is* the state ``VALIDATED``: the state is never kept apart from the
result that earned it (design section 16).

Design 11.2: after a first failure the candidate may be fixed and run again at most twice, then
the work stops and goes back to the user. So the third ``fail`` of one plan stops that plan
(only a new plan starts afresh). A run that could not reach a verdict (``incomplete``) is not a
failure of the candidate and is not counted. The same candidate that failed is never run again:
a retry is a *fixed* candidate. The check is made again under the lock when a record is added.
"""

import re
import uuid
from datetime import UTC, datetime

from scriptfy import declarations
from scriptfy.declarations import HASH, Store, StoreError, record_hash  # noqa: F401

STORE_FILE = "validations.json"
LOCK_FILE = "validations.lock"
VERDICTS = ("pass", "fail", "incomplete")
MAX_FAILS = 3  # the first failure, and two fixes that fail as well
GATE = re.compile(r"^G0[1-9]$")
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
RECORD_KEYS = frozenset(
    {
        "record_id", "kind", "skill_id", "plan_hash", "candidate_hash", "verdict", "gates_failed",
        "cases_passed", "cases_total", "original_hash", "evaluation_hash", "created_at", "prev",
        "hash",
    }
)  # fmt: skip
MESSAGES = {
    "retries_exhausted": (
        "this plan has failed validation 3 times (the first run and two fixes); the work "
        "stops here and goes back to you"
    ),
    "same_candidate_failed": (
        "this candidate has already failed validation; fix it (its hash must change) before "
        "running it again"
    ),
}


class Refused(Exception):
    """The run may not be recorded or made. ``reason`` is a code of ``MESSAGES``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _hash_or_none(value: object) -> bool:
    return value is None or (isinstance(value, str) and HASH.match(value) is not None)


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 10_000


def _fields_ok(record: dict) -> bool:
    gates = record["gates_failed"]
    verdict = record["verdict"]
    return (
        isinstance(record["skill_id"], str)
        and 0 < len(record["skill_id"]) <= 1024
        and isinstance(record["plan_hash"], str)
        and HASH.match(record["plan_hash"]) is not None
        and isinstance(record["candidate_hash"], str)
        and HASH.match(record["candidate_hash"]) is not None
        and verdict in VERDICTS
        and isinstance(gates, list)
        and all(isinstance(g, str) and GATE.match(g) for g in gates)
        and len(set(gates)) == len(gates)
        and _count(record["cases_passed"])
        and _count(record["cases_total"])
        and record["cases_passed"] <= record["cases_total"]
        and _hash_or_none(record["original_hash"])
        and isinstance(record["evaluation_hash"], str)
        and HASH.match(record["evaluation_hash"]) is not None
        and (verdict != "pass" or not gates)
        and (verdict != "fail" or any(g != "G09" for g in gates))
    )


def _record_ok(record: object) -> bool:
    if not isinstance(record, dict) or set(record) != RECORD_KEYS:
        return False
    return (
        record["kind"] == "validation"
        and isinstance(record["record_id"], str)
        and re.fullmatch(r"[0-9a-f]{32}", record["record_id"]) is not None
        and isinstance(record["created_at"], str)
        and TIME.match(record["created_at"]) is not None
        and _hash_or_none(record["prev"])
        and isinstance(record["hash"], str)
        and HASH.match(record["hash"]) is not None
        and _fields_ok(record)
    )


def _parse(data: bytes) -> Store:
    return declarations._parse(data, _record_ok)  # noqa: SLF001 - same ledger rules


def read(state_dir) -> Store:
    """Read the ledger. Creates nothing. A missing ledger is ``absent``, which is normal."""
    return declarations.read_file(state_dir, STORE_FILE, _parse)


def standing(records: list[dict], skill_id: str, plan_hash: str) -> dict:
    """Where this skill's plan stands: failures so far, retries left, whether it has stopped."""
    mine = [r for r in records if r["skill_id"] == skill_id and r["plan_hash"] == plan_hash]
    failed = [r["candidate_hash"] for r in mine if r["verdict"] == "fail"]
    validated = [r["candidate_hash"] for r in mine if r["verdict"] == "pass"]
    return {
        "fails": len(failed),
        "passed": bool(validated),
        "stopped": len(failed) >= MAX_FAILS and not validated,
        "retries_left": max(0, MAX_FAILS - len(failed)) if failed else MAX_FAILS - 1,
        "last_failed": failed[-1] if failed else None,
        "failed": failed,
        "validated": list(dict.fromkeys(validated)),
    }


def refusal(state: dict, candidate_hash: str) -> str | None:
    """Why a run of this candidate may not be made (a code of ``MESSAGES``), or ``None``."""
    if state["stopped"]:
        return "retries_exhausted"
    if candidate_hash in state["failed"]:
        return "same_candidate_failed"
    return None


def _check(fields: dict) -> None:
    probe = {
        **fields,
        "kind": "validation",
        "record_id": "0" * 32,
        "created_at": "2026-01-01T00:00:00Z",
        "prev": None,
        "hash": "sha256:" + "0" * 64,
    }
    if not _record_ok(probe):
        raise ValueError("a validation record needs valid fields")


def record(
    state_dir, *, skill_id: str, plan_hash: str, candidate_hash: str, verdict: str,
    gates_failed: list[str], cases_passed: int, cases_total: int, original_hash: str | None,
    evaluation_hash: str, now: datetime | None = None,
) -> dict:  # fmt: skip
    """Add one result. Raises ``Refused`` if the plan has stopped or the candidate already
    failed, ``ValueError`` for bad fields, ``StoreError`` if the ledger cannot be trusted or
    written (nothing is changed in any of those cases)."""
    fields = {
        "skill_id": skill_id,
        "plan_hash": plan_hash,
        "candidate_hash": candidate_hash,
        "verdict": verdict,
        "gates_failed": list(gates_failed),
        "cases_passed": cases_passed,
        "cases_total": cases_total,
        "original_hash": original_hash,
        "evaluation_hash": evaluation_hash,
    }
    _check(fields)
    moment = (now or datetime.now(UTC)).replace(microsecond=0)

    def build(store: Store) -> dict:
        reason = refusal(standing(store.records, skill_id, plan_hash), candidate_hash)
        if reason is not None:
            raise Refused(reason)
        full = {
            "record_id": uuid.uuid4().hex,
            "kind": "validation",
            "created_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "prev": store.records[-1]["hash"] if store.records else None,
        } | fields
        full["hash"] = record_hash(full)
        return full

    return declarations.mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)
