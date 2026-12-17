"""The journal of applications (STEP 04-03).

Every application of a candidate under an alias leaves records in ``<state dir>/deployments.json``:
a ``started`` record before anything is written to the target folder, and one ``committed`` or
``failed`` record when it ends. A ``started`` with no end is an application that did not finish
(a crash, a power cut): the next application of that skill is refused until STEP 04-04's
recovery looks at it. The file is kept like the other ledgers (``scriptfy.declarations``): mode
0600 in a 0700 directory, a hash chain, atomic writes under a lock, and nothing used or added
if anything about the file is wrong. A record holds ids, hashes and codes only: never a path.
"""

import re
import uuid
from datetime import UTC, datetime

from scriptfy import declarations
from scriptfy.declarations import HASH, Store, StoreError, record_hash  # noqa: F401

STORE_FILE = "deployments.json"
LOCK_FILE = "deployments.lock"
STATES = ("started", "committed", "failed")
FAIL_REASONS = (
    "copy_failed", "verify_failed", "switch_failed", "post_verify_failed", "record_failed",
    "aborted", "conflict_race",
)  # fmt: skip
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
ID = re.compile(r"^[0-9a-f]{32}$")
ALIAS = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*\Z")
ROOT_ID = re.compile(r"^root:[0-9a-f]{8}\Z")
RECORD_KEYS = frozenset(
    {
        "record_id", "kind", "deployment_id", "journal_state", "skill_id", "plan_hash",
        "candidate_hash", "benchmark_record_hash", "binding_hash", "approval_id", "alias",
        "target_root_id", "generation", "previous_generation", "artifact_hash", "reason",
        "created_at", "prev", "hash",
    }
)  # fmt: skip
IDENTITY = (
    "skill_id", "plan_hash", "candidate_hash", "benchmark_record_hash", "binding_hash",
    "approval_id", "alias", "target_root_id", "generation", "previous_generation",
)  # fmt: skip
MESSAGES = {
    "interrupted": "an earlier application of this skill has a start and no end in the journal",
    "already_finished": "this application already has an end in the journal",
    "no_start": "there is no start of this application in the journal",
}


class Refused(Exception):
    """The record may not be written. ``reason`` is a code of ``MESSAGES``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _hash(value: object) -> bool:
    return isinstance(value, str) and HASH.match(value) is not None


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 10**6


def _fields_ok(record: dict) -> bool:
    state = record["journal_state"]
    committed = state == "committed"
    return (
        isinstance(record["deployment_id"], str)
        and ID.match(record["deployment_id"]) is not None
        and state in STATES
        and isinstance(record["skill_id"], str)
        and 0 < len(record["skill_id"]) <= 1024
        and _hash(record["plan_hash"])
        and _hash(record["candidate_hash"])
        and _hash(record["benchmark_record_hash"])
        and _hash(record["binding_hash"])
        and isinstance(record["approval_id"], str)
        and ID.match(record["approval_id"]) is not None
        and isinstance(record["alias"], str)
        and len(record["alias"]) <= 64
        and ALIAS.match(record["alias"]) is not None
        and isinstance(record["target_root_id"], str)
        and ROOT_ID.match(record["target_root_id"]) is not None
        and _count(record["generation"])
        and (record["previous_generation"] is None or _count(record["previous_generation"]))
        and (record["artifact_hash"] == record["candidate_hash"] if committed else
             record["artifact_hash"] is None)
        and (record["reason"] in FAIL_REASONS if state == "failed" else record["reason"] is None)
    )  # fmt: skip


def _record_ok(record: object) -> bool:
    if not isinstance(record, dict) or set(record) != RECORD_KEYS:
        return False
    return (
        record["kind"] == "deployment"
        and isinstance(record["record_id"], str)
        and ID.match(record["record_id"]) is not None
        and isinstance(record["created_at"], str)
        and TIME.match(record["created_at"]) is not None
        and (record["prev"] is None or _hash(record["prev"]))
        and _hash(record["hash"])
        and _fields_ok(record)
    )


def _parse(data: bytes) -> Store:
    store = declarations._parse(data, _record_ok)  # noqa: SLF001 - same ledger rules
    if store.status != "ok":
        return store
    started: dict[str, dict] = {}
    ended: set[str] = set()
    for record in store.records:
        key = record["deployment_id"]
        if record["journal_state"] == "started":
            if key in started:
                return Store("invalid", "bad_schema")
            started[key] = record
        else:
            begin = started.get(key)
            if begin is None or key in ended or any(begin[k] != record[k] for k in IDENTITY):
                return Store("invalid", "bad_schema")
            ended.add(key)
    return store


def read(state_dir) -> Store:
    """Read the ledger. Creates nothing. A missing ledger is ``absent``, which is normal."""
    return declarations.read_file(state_dir, STORE_FILE, _parse)


def unfinished(records: list[dict], skill_id: str | None = None) -> list[dict]:
    """The ``started`` records that have no end, optionally of one skill."""
    ended = {r["deployment_id"] for r in records if r["journal_state"] != "started"}
    return [
        r
        for r in records
        if r["journal_state"] == "started"
        and r["deployment_id"] not in ended
        and (skill_id is None or r["skill_id"] == skill_id)
    ]


def applied(records: list[dict], skill_id: str, alias: str, target_root_id: str) -> list[dict]:
    """The ``committed`` records of this skill, alias and target."""
    return [
        r
        for r in records
        if r["journal_state"] == "committed"
        and r["skill_id"] == skill_id
        and r["alias"] == alias
        and r["target_root_id"] == target_root_id
    ]


def _full(store: Store, now: datetime | None, fields: dict) -> dict:
    moment = (now or datetime.now(UTC)).replace(microsecond=0)
    full = {
        "record_id": uuid.uuid4().hex,
        "kind": "deployment",
        "created_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prev": store.records[-1]["hash"] if store.records else None,
    } | fields
    full["hash"] = record_hash(full)
    return full


def start(
    state_dir, *, skill_id: str, plan_hash: str, candidate_hash: str, benchmark_record_hash: str,
    binding_hash: str, approval_id: str, alias: str, target_root_id: str,
    now: datetime | None = None,
) -> dict:  # fmt: skip
    """Write the start of an application. Raises ``Refused("interrupted")`` if an earlier
    application of this skill has no end, ``ValueError`` for bad fields, ``StoreError`` if the
    ledger cannot be trusted or written (nothing is changed in any of those cases)."""
    fields = {
        "deployment_id": uuid.uuid4().hex,
        "journal_state": "started",
        "skill_id": skill_id,
        "plan_hash": plan_hash,
        "candidate_hash": candidate_hash,
        "benchmark_record_hash": benchmark_record_hash,
        "binding_hash": binding_hash,
        "approval_id": approval_id,
        "alias": alias,
        "target_root_id": target_root_id,
        "generation": 1,
        "previous_generation": None,
        "artifact_hash": None,
        "reason": None,
    }
    probe = {
        **fields, "kind": "deployment", "record_id": "0" * 32, "created_at": "2026-01-01T00:00:00Z",
        "prev": None, "hash": "sha256:" + "0" * 64,
    }  # fmt: skip
    if not _record_ok(probe):
        raise ValueError("a deployment record needs valid fields")

    def build(store: Store) -> dict:
        if unfinished(store.records, skill_id):
            raise Refused("interrupted")
        earlier = applied(store.records, skill_id, alias, target_root_id)
        return _full(store, now, fields | {"generation": len(earlier) + 1})

    return declarations.mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)


def finish(
    state_dir, started: dict, journal_state: str, *, artifact_hash: str | None = None,
    reason: str | None = None, now: datetime | None = None,
) -> dict:  # fmt: skip
    """Write the end of an application: ``committed`` (with the artifact hash, which must be the
    candidate's) or ``failed`` (with a reason). Raises ``Refused`` if the start is not in the
    ledger or already has an end, ``ValueError`` for bad arguments, ``StoreError`` if the ledger
    cannot be trusted or written."""
    if journal_state not in ("committed", "failed"):
        raise ValueError("the journal state of an end must be committed or failed")
    if journal_state == "committed" and artifact_hash != started["candidate_hash"]:
        raise ValueError("the artifact hash of a commit must be the hash of the candidate started")
    if journal_state == "failed" and reason not in FAIL_REASONS:
        raise ValueError(f"the reason of a failure must be one of {FAIL_REASONS}")

    def build(store: Store) -> dict:
        begin = next(
            (
                r
                for r in store.records
                if r["journal_state"] == "started"
                and r["deployment_id"] == started["deployment_id"]
            ),
            None,
        )
        if begin is None:
            raise Refused("no_start")
        if any(
            r["deployment_id"] == begin["deployment_id"] and r["journal_state"] != "started"
            for r in store.records
        ):
            raise Refused("already_finished")
        fields = {k: begin[k] for k in ("deployment_id", *IDENTITY)} | {
            "journal_state": journal_state,
            "artifact_hash": artifact_hash if journal_state == "committed" else None,
            "reason": reason if journal_state == "failed" else None,
        }
        return _full(store, now, fields)

    return declarations.mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)
