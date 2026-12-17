"""The ledger of the user's approvals (STEP 02-02).

An approval is what the user typed at a terminal to let one operation go ahead on one exact
version of one skill (design section 7.3): "analyze this skill once", "plan its conversion
once", or "leave it out". It is bound to the skill, its content hash, the hash of the
judgement it was made under, the plan and candidate hashes (once those exist), the operation,
a scope, an expiry and who gave it. It never lasts more than 24 hours and is used up by one
use (a ``consumption`` record).

The ledger is ``<state dir>/approvals.json``, kept like the declarations
(``scriptfy.declarations``): mode 0600 in a 0700 directory, a hash chain, atomic writes under a
lock, and no record used or added if anything about the file is wrong. That is a check against
slips and clumsy edits, **not** a security boundary against the same user; what keeps a
program from approving for the user is that ``scriptfy approve`` asks at the terminal.
"""

import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scriptfy import declarations
from scriptfy.declarations import HASH, TRUSTED, Store, StoreError, record_hash  # noqa: F401

STORE_FILE = "approvals.json"
LOCK_FILE = "approvals.lock"
METHOD = declarations.METHOD
OPERATIONS = ("analyze", "plan", "convert", "validate", "deploy", "rollback")
# convert: from STEP 03-02 (staging a candidate); validate: from STEP 03-04 (running a sealed
# candidate in the isolated runner, bound to its hash); deploy: from STEP 04-03 (a first
# application under an alias in a test skill root); rollback: from STEP 04-04 (taking an
# application away, bringing the previous generation back, or recovering an unfinished one). A
# deploy approval also holds a binding hash (the benchmark record it rests on, the alias and the
# target root) in ``ref``; a rollback approval holds one too (the generation in place, the state
# the folder was seen in and the target root); no other does.
GRANTABLE = ("analyze", "plan", "convert", "validate", "deploy", "rollback")
BINDING_OPERATIONS = ("deploy", "rollback")
MAX_TTL = timedelta(hours=24)
DEFAULT_TTL = timedelta(minutes=60)
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
RECORD_KEYS = {
    "record_id", "kind", "skill_id", "operation", "source_hash", "plan_hash", "candidate_hash",
    "basis_hash", "scope", "expires_at", "actor", "decision", "created_at", "method", "ref",
    "prev", "hash",
}  # fmt: skip


def format_time(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def actor() -> str:
    return f"terminal_user:{os.getuid()}"


def _hash_or_none(value: object) -> bool:
    return value is None or (isinstance(value, str) and HASH.match(value) is not None)


def _record_ok(record: object) -> bool:
    if not isinstance(record, dict) or set(record) != RECORD_KEYS:
        return False
    strings = ("record_id", "kind", "skill_id", "operation", "scope", "actor", "decision")
    if not all(isinstance(record[key], str) for key in strings):
        return False
    if not (
        re.fullmatch(r"[0-9a-f]{32}", record["record_id"])
        and 0 < len(record["skill_id"]) <= 1024
        and isinstance(record["source_hash"], str)
        and HASH.match(record["source_hash"])
        and isinstance(record["basis_hash"], str)
        and HASH.match(record["basis_hash"])
        and _hash_or_none(record["plan_hash"])
        and _hash_or_none(record["candidate_hash"])
        and re.fullmatch(r"terminal_user:\d+", record["actor"])
        and isinstance(record["created_at"], str)
        and TIME.match(record["created_at"])
        and record["method"] == METHOD
        and _hash_or_none(record["prev"])
        and isinstance(record["hash"], str)
        and HASH.match(record["hash"])
    ):
        return False
    expires = record["expires_at"]
    if expires is not None and not (isinstance(expires, str) and TIME.match(expires)):
        return False
    kind, decision, operation = record["kind"], record["decision"], record["operation"]
    if kind == "consumption":
        return (
            decision == "consumed"
            and operation in OPERATIONS
            and isinstance(record["ref"], str)
            and re.fullmatch(r"[0-9a-f]{32}", record["ref"]) is not None
        )
    if kind != "approval":
        return False
    if decision == "excluded":
        return (
            record["ref"] is None
            and operation == "all"
            and record["scope"] == "until_changed"
            and expires is None
        )
    if decision != "approved" or operation not in OPERATIONS or record["scope"] != "once":
        return False
    if operation in BINDING_OPERATIONS:
        if not (
            isinstance(record["ref"], str)
            and HASH.match(record["ref"])
            and isinstance(record["plan_hash"], str)
            and isinstance(record["candidate_hash"], str)
        ):
            return False
    elif record["ref"] is not None:
        return False
    if expires is None:
        return False
    try:
        lifetime = parse_time(expires) - parse_time(record["created_at"])
    except ValueError:
        return False
    return timedelta(0) < lifetime <= MAX_TTL


def _parse(data: bytes) -> Store:
    store = declarations._parse(data, _record_ok)  # noqa: SLF001 - same ledger rules
    if store.status != "ok":
        return store
    approved: set[str] = set()
    for record in store.records:
        if record["kind"] == "approval":
            approved.add(record["record_id"])
        elif record["ref"] not in approved:  # a use of an approval that was never given
            return Store("invalid", "bad_schema")
    return store


def read(state_dir: Path | str) -> Store:
    """Read the ledger. Creates nothing. A missing ledger is ``absent``, which is normal."""
    return declarations.read_file(state_dir, STORE_FILE, _parse)


def _check_hash(name: str, value: object, *, optional: bool) -> None:
    if value is None and optional:
        return
    if not isinstance(value, str) or not HASH.match(value):
        raise ValueError(f"{name} must be sha256:<64 hex digits>{' or None' if optional else ''}")


def _record(store: Store, now: datetime, fields: dict) -> dict:
    record = {
        "record_id": uuid.uuid4().hex,
        "created_at": format_time(now),
        "actor": actor(),
        "method": METHOD,
        "prev": store.records[-1]["hash"] if store.records else None,
    } | fields
    record["hash"] = record_hash(record)
    return record


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(UTC)).replace(microsecond=0)


def grant(
    state_dir: Path | str,
    *,
    skill_id: str,
    operation: str,
    source_hash: str,
    plan_hash: str | None,
    candidate_hash: str | None,
    basis_hash: str,
    expires_at: datetime,
    now: datetime | None = None,
    binding_hash: str | None = None,
) -> dict:
    """Record that the user approved ``operation`` once, until ``expires_at`` (at most 24 h).

    A ``deploy`` or ``rollback`` approval must also carry the binding hash (and a plan and a
    candidate hash); no other approval may carry one.
    """
    if operation not in GRANTABLE:
        raise ValueError(f"operation must be one of {GRANTABLE}")
    if not isinstance(skill_id, str) or not skill_id:
        raise ValueError("skill_id must be a non-empty string")
    _check_hash("source_hash", source_hash, optional=False)
    _check_hash("basis_hash", basis_hash, optional=False)
    _check_hash("plan_hash", plan_hash, optional=True)
    _check_hash("candidate_hash", candidate_hash, optional=True)
    if operation in BINDING_OPERATIONS:
        if plan_hash is None or candidate_hash is None:
            raise ValueError(f"a {operation} approval needs a plan hash and a candidate hash")
        _check_hash("binding_hash", binding_hash, optional=False)
    elif binding_hash is not None:
        raise ValueError("only a deploy or rollback approval carries a binding hash")
    now = _now(now)
    expires_at = expires_at.replace(microsecond=0)
    if not timedelta(0) < expires_at - now <= MAX_TTL:
        raise ValueError("expires_at must be after now and at most 24 hours away")
    fields = {
        "kind": "approval",
        "skill_id": skill_id,
        "operation": operation,
        "source_hash": source_hash,
        "plan_hash": plan_hash,
        "candidate_hash": candidate_hash,
        "basis_hash": basis_hash,
        "scope": "once",
        "expires_at": format_time(expires_at),
        "decision": "approved",
        "ref": binding_hash,
    }
    return declarations.mutate(
        state_dir, STORE_FILE, LOCK_FILE, _parse, lambda store: _record(store, now, fields)
    )


def exclude(
    state_dir: Path | str, *, skill_id: str, source_hash: str, basis_hash: str, now=None
) -> dict:
    """Record that the user chose to leave this version of the skill out."""
    _check_hash("source_hash", source_hash, optional=False)
    _check_hash("basis_hash", basis_hash, optional=False)
    now = _now(now)
    fields = {
        "kind": "approval",
        "skill_id": skill_id,
        "operation": "all",
        "source_hash": source_hash,
        "plan_hash": None,
        "candidate_hash": None,
        "basis_hash": basis_hash,
        "scope": "until_changed",
        "expires_at": None,
        "decision": "excluded",
        "ref": None,
    }
    return declarations.mutate(
        state_dir, STORE_FILE, LOCK_FILE, _parse, lambda store: _record(store, now, fields)
    )


def consume(state_dir: Path | str, decide, now: datetime | None = None) -> dict | None:
    """Use up one approval, atomically.

    Under the ledger's lock, ``decide(store)`` returns the ``record_id`` of the approval to
    use (or ``None`` to use nothing). A ``consumption`` record is added for it and returned.
    Two callers cannot both use the same approval, because the second reads the first's record.
    """
    now = _now(now)

    def build(store: Store) -> dict | None:
        chosen = decide(store)
        if chosen is None:
            return None
        found = next(
            (r for r in store.records if r["kind"] == "approval" and r["record_id"] == chosen),
            None,
        )
        if found is None:
            raise ValueError("record must be an approval in the ledger")
        copied = {
            key: found[key]
            for key in (
                "skill_id", "operation", "source_hash", "plan_hash", "candidate_hash",
                "basis_hash", "scope", "expires_at",
            )
        }  # fmt: skip
        fields = copied | {"kind": "consumption", "decision": "consumed", "ref": chosen}
        return _record(store, now, fields)

    return declarations.mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)
