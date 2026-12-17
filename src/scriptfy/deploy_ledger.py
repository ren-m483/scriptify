"""The journal of applications and rollbacks (STEPs 04-03 and 04-04).

Every application of a candidate under an alias, and every rollback of one, leaves records in
``<state dir>/deployments.json``: a ``started`` record before anything is written to the target
folder, and one ``committed`` or ``failed`` record when it ends. A ``started`` with no end is a
transaction that did not finish (a crash, a power cut): the next one for that skill is refused
until ``scriptfy rollback`` has recovered it.

The ledger knows which generation of an alias is in place: ``live`` replays the records. An
``apply`` is the next generation (one more than the largest committed) and names the generation
that was in place before it (``previous_generation``); a ``rollback`` takes away the generation
in place and brings back its previous one (or nothing). Replaying is also how the file is
checked: a record that does not follow from the ones before it makes the whole ledger untrusted,
even if the hash chain was mended.

The file is kept like the other ledgers (``scriptfy.declarations``): mode 0600 in a 0700
directory, a hash chain, atomic writes under a lock, and nothing used or added if anything about
the file is wrong. A record holds ids, hashes and codes only: never a path.
"""

import re
import uuid
from datetime import UTC, datetime

from scriptfy import declarations
from scriptfy.declarations import HASH, Store, StoreError, record_hash  # noqa: F401

STORE_FILE = "deployments.json"
LOCK_FILE = "deployments.lock"
STATES = ("started", "committed", "failed")
ACTIONS = ("apply", "rollback")
FAIL_REASONS = (
    "copy_failed", "verify_failed", "switch_failed", "post_verify_failed", "record_failed",
    "aborted", "conflict_race", "archive_failed", "quarantine_failed", "state_changed",
    "recovered",
)  # fmt: skip
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
ID = re.compile(r"^[0-9a-f]{32}$")
TOKEN = re.compile(r"^[0-9a-f]{16}$")
ALIAS = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*\Z")
ROOT_ID = re.compile(r"^root:[0-9a-f]{8}\Z")
RECORD_KEYS = frozenset(
    {
        "record_id", "kind", "deployment_id", "journal_state", "skill_id", "plan_hash",
        "candidate_hash", "benchmark_record_hash", "binding_hash", "approval_id", "alias",
        "target_root_id", "generation", "previous_generation", "artifact_hash", "reason",
        "action", "source_hash", "work_token", "created_at", "prev", "hash",
    }
)  # fmt: skip
IDENTITY = (
    "skill_id", "plan_hash", "candidate_hash", "benchmark_record_hash", "binding_hash",
    "approval_id", "alias", "target_root_id", "generation", "previous_generation", "action",
    "source_hash", "work_token",
)  # fmt: skip
MESSAGES = {
    "interrupted": "an earlier application of this skill has a start and no end in the journal",
    "already_finished": "this application already has an end in the journal",
    "no_start": "there is no start of this application in the journal",
    "nothing_to_roll_back": "no generation of this alias is in place",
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
        and record["action"] in ACTIONS
        and _hash(record["source_hash"])
        and isinstance(record["work_token"], str)
        and TOKEN.match(record["work_token"]) is not None
        and _artifact_ok(record, committed)
        and (record["reason"] in FAIL_REASONS if state == "failed" else record["reason"] is None)
    )


def _artifact_ok(record: dict, committed: bool) -> bool:
    if not committed:
        return record["artifact_hash"] is None
    if record["action"] == "apply":
        return record["artifact_hash"] == record["candidate_hash"]
    return record["artifact_hash"] is None or _hash(record["artifact_hash"])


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


def _key(record: dict) -> tuple[str, str, str]:
    return record["skill_id"], record["alias"], record["target_root_id"]


class _Replay:
    """What the records say is in place, replayed from the first record."""

    def __init__(self) -> None:
        self.live: dict[tuple, dict] = {}  # the committed apply in place, per skill/alias/root
        self.top: dict[tuple, int] = {}  # the largest committed apply generation
        self.applies: dict[tuple, dict] = {}  # (key, generation) -> its committed record
        self.open: dict[str, dict] = {}  # skill id -> its unfinished start

    def start_follows(self, record: dict) -> bool:
        key = _key(record)
        in_place = self.live.get(key)
        if record["action"] == "apply":
            before = in_place["generation"] if in_place is not None else None
            return (
                record["generation"] == self.top.get(key, 0) + 1
                and record["previous_generation"] == before
            )
        return (
            in_place is not None
            and record["generation"] == in_place["generation"]
            and record["previous_generation"] == in_place["previous_generation"]
            and all(
                record[k] == in_place[k]
                for k in ("plan_hash", "candidate_hash", "benchmark_record_hash", "source_hash")
            )
        )

    def brought_back(self, begin: dict) -> dict | None:
        """The committed apply a rollback restores (``None`` if it takes everything away)."""
        previous = begin["previous_generation"]
        return None if previous is None else self.applies.get((_key(begin), previous))

    def end_follows(self, begin: dict, record: dict) -> bool:
        if record["journal_state"] != "committed" or record["action"] != "rollback":
            return True
        restored = self.brought_back(begin)
        if begin["previous_generation"] is None:
            return record["artifact_hash"] is None
        return restored is not None and record["artifact_hash"] == restored["candidate_hash"]

    def commit(self, begin: dict, record: dict) -> None:
        key = _key(record)
        if record["action"] == "apply":
            self.live[key] = record
            self.top[key] = record["generation"]
            self.applies[(key, record["generation"])] = record
            return
        restored = self.brought_back(begin)
        if restored is None:
            self.live.pop(key, None)
        else:
            self.live[key] = restored


def _replay(records: list[dict]) -> _Replay | None:
    """Replay the records; ``None`` if one of them does not follow from those before it."""
    state = _Replay()
    for record in records:
        skill = record["skill_id"]
        if record["journal_state"] == "started":
            if skill in state.open or not state.start_follows(record):
                return None
            state.open[skill] = record
            continue
        begin = state.open.get(skill)
        if (
            begin is None
            or begin["deployment_id"] != record["deployment_id"]
            or not state.end_follows(begin, record)
        ):
            return None
        if record["journal_state"] == "committed":
            state.commit(begin, record)
        del state.open[skill]
    return state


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
    if _replay(store.records) is None:
        return Store("invalid", "bad_schema")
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


def live(records: list[dict], skill_id: str, alias: str, target_root_id: str) -> dict | None:
    """The committed ``apply`` record of the generation in place (``None`` if none is).

    Replayed from the records, which must be the records of a trusted ledger. A ``started``
    record is not in place until its ``committed`` record is written.
    """
    state = _replay(records)
    return None if state is None else state.live.get((skill_id, alias, target_root_id))


def generation_record(
    records: list[dict], skill_id: str, alias: str, target_root_id: str, number: int
) -> dict | None:
    """The committed ``apply`` record of generation ``number`` (``None`` if there is none)."""
    state = _replay(records)
    if state is None:
        return None
    return state.applies.get(((skill_id, alias, target_root_id), number))


def work_tokens(records: list[dict]) -> tuple[set[str], set[str]]:
    """The work tokens of the transactions that have ended, and of those that have not."""
    ended = {r["deployment_id"] for r in records if r["journal_state"] != "started"}
    finished = {r["work_token"] for r in records if r["deployment_id"] in ended}
    open_ones = {r["work_token"] for r in records if r["deployment_id"] not in ended}
    return finished, open_ones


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


def _probe(fields: dict) -> bool:
    record = {
        **fields, "kind": "deployment", "record_id": "0" * 32, "created_at": "2026-01-01T00:00:00Z",
        "prev": None, "hash": "sha256:" + "0" * 64,
    }  # fmt: skip
    return _record_ok(record)


def start(
    state_dir, *, skill_id: str, plan_hash: str, candidate_hash: str, benchmark_record_hash: str,
    binding_hash: str, approval_id: str, alias: str, target_root_id: str, source_hash: str,
    now: datetime | None = None,
) -> dict:  # fmt: skip
    """Write the start of an application (an ``apply``): the next generation of the alias, naming
    the generation that is in place before it. Raises ``Refused("interrupted")`` if an earlier
    transaction of this skill has no end, ``ValueError`` for bad fields, ``StoreError`` if the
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
        "action": "apply",
        "source_hash": source_hash,
        "work_token": uuid.uuid4().hex[:16],
    }
    if not _probe(fields):
        raise ValueError("a deployment record needs valid fields")

    def build(store: Store) -> dict:
        if unfinished(store.records, skill_id):
            raise Refused("interrupted")
        state = _replay(store.records)
        key = (skill_id, alias, target_root_id)
        in_place = state.live.get(key) if state is not None else None
        top = state.top.get(key, 0) if state is not None else 0
        return _full(
            store, now,
            fields | {
                "generation": top + 1,
                "previous_generation": in_place["generation"] if in_place is not None else None,
            },
        )  # fmt: skip

    return declarations.mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)


def start_rollback(
    state_dir, *, skill_id: str, alias: str, target_root_id: str, binding_hash: str,
    approval_id: str, now: datetime | None = None,
) -> dict:  # fmt: skip
    """Write the start of a rollback: it takes away the generation in place and brings back its
    previous one (or nothing). Raises ``Refused("interrupted")`` if a transaction of this skill
    has no end, ``Refused("nothing_to_roll_back")`` if no generation is in place."""
    base = {
        "deployment_id": uuid.uuid4().hex,
        "journal_state": "started",
        "skill_id": skill_id,
        "plan_hash": "sha256:" + "0" * 64,
        "candidate_hash": "sha256:" + "0" * 64,
        "benchmark_record_hash": "sha256:" + "0" * 64,
        "binding_hash": binding_hash,
        "approval_id": approval_id,
        "alias": alias,
        "target_root_id": target_root_id,
        "generation": 1,
        "previous_generation": None,
        "artifact_hash": None,
        "reason": None,
        "action": "rollback",
        "source_hash": "sha256:" + "0" * 64,
        "work_token": uuid.uuid4().hex[:16],
    }
    if not _probe(base):
        raise ValueError("a deployment record needs valid fields")

    def build(store: Store) -> dict:
        if unfinished(store.records, skill_id):
            raise Refused("interrupted")
        state = _replay(store.records)
        in_place = state.live.get((skill_id, alias, target_root_id)) if state else None
        if in_place is None:
            raise Refused("nothing_to_roll_back")
        copied = {
            k: in_place[k]
            for k in ("plan_hash", "candidate_hash", "benchmark_record_hash", "source_hash")
        }
        return _full(
            store, now,
            base | copied | {
                "generation": in_place["generation"],
                "previous_generation": in_place["previous_generation"],
            },
        )  # fmt: skip

    return declarations.mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)


def finish(
    state_dir, started: dict, journal_state: str, *, artifact_hash: str | None = None,
    reason: str | None = None, now: datetime | None = None,
) -> dict:  # fmt: skip
    """Write the end of a transaction: ``committed`` or ``failed`` (with a reason).

    An ``apply`` commits with the hash of its candidate; a ``rollback`` commits with the hash of
    the generation it brings back (``None`` if it took everything away). Raises ``Refused`` if
    the start is not in the ledger or already has an end, ``ValueError`` for bad arguments,
    ``StoreError`` if the ledger cannot be trusted or written."""
    if journal_state not in ("committed", "failed"):
        raise ValueError("the journal state of an end must be committed or failed")
    if (
        journal_state == "committed"
        and started["action"] == "apply"
        and artifact_hash != started["candidate_hash"]
    ):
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
        if journal_state == "committed" and begin["action"] == "rollback":
            state = _replay(store.records)
            restored = state.brought_back(begin) if state is not None else None
            wanted = restored["candidate_hash"] if restored is not None else None
            if begin["previous_generation"] is not None and restored is None:
                raise ValueError("the generation a rollback brings back is not in the ledger")
            if artifact_hash != wanted:
                raise ValueError(
                    "the artifact hash of a rollback commit must be the hash of the generation "
                    "it brings back, or none if it took everything away"
                )
        fields = {k: begin[k] for k in ("deployment_id", *IDENTITY)} | {
            "journal_state": journal_state,
            "artifact_hash": artifact_hash if journal_state == "committed" else None,
            "reason": reason if journal_state == "failed" else None,
        }
        return _full(store, now, fields)

    return declarations.mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)
