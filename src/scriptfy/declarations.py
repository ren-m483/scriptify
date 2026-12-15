"""The store of the user's declarations about where skills came from (STEP 02-01).

A declaration is what the user typed at a terminal about one exact version of one skill
(docs/specs/provenance.md §4). The store is one JSON file in the state directory
(design section 16): ``<state dir>/provenance.json``, mode 0600, in a directory of mode 0700.

Every record carries the hash of the one before it, and its own hash. The store is read
back only if the whole chain and every field are right; otherwise no declaration is used
and nothing is appended (design section 16: "if the user or the AI rewrites the JSON,
re-verification is required"). This is a check against slips and clumsy edits, **not** a
security boundary against the same user: someone who understands the format can rewrite
the file. What stops a program from declaring on the user's behalf is that ``declare`` asks
at the terminal (``scriptfy.declare``).

Reading never creates or changes anything. Writing takes a lock, writes a temporary file
in the same folder and replaces the store with it.
"""

import errno
import fcntl
import hashlib
import json
import os
import re
import stat
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 1
STORE_FILE = "provenance.json"
LOCK_FILE = "provenance.lock"
MAX_BYTES = 1024 * 1024
ORIGINS = ("self_authored", "third_party", "unknown")
METHOD = "interactive_terminal"
HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
RECORD_KEYS = {
    "declaration_id", "skill_id", "source_hash", "origin", "name", "scope",
    "evidence_overridden", "declared_at", "method", "prev", "hash",
}  # fmt: skip
INPUT_KEYS = {
    "skill_id", "source_hash", "origin", "name", "scope", "evidence_overridden", "method",
}  # fmt: skip
TRUSTED = ("ok", "absent")


@dataclass
class Store:
    """What was read. ``status``: absent, ok, invalid, insecure, rejected or unreadable."""

    status: str
    reason: str | None
    records: list[dict] = field(default_factory=list)


class StoreError(Exception):
    """The store cannot be written. ``reason`` is a short code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def default_state_dir() -> Path:
    """``$XDG_STATE_HOME/scriptfy`` if it is an absolute path, else ``~/.local/state/scriptfy``."""
    xdg = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local" / "state"
    return base / "scriptfy"


def record_hash(record: dict) -> str:
    body = {key: value for key, value in record.items() if key != "hash"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "sha256:" + hashlib.sha256(text.encode("ascii")).hexdigest()


# ------------------------------------------------------------------ reading


def _no_duplicates(pairs: list) -> dict:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate_key")
    return dict(pairs)


def _reject_constant(name: str):
    raise ValueError(f"bad_json: {name}")


def _record_ok(record: object) -> bool:
    if not isinstance(record, dict) or set(record) != RECORD_KEYS:
        return False
    overridden = record["evidence_overridden"]
    return (
        isinstance(record["declaration_id"], str)
        and re.fullmatch(r"[0-9a-f]{32}", record["declaration_id"]) is not None
        and isinstance(record["skill_id"], str)
        and 0 < len(record["skill_id"]) <= 1024
        and (record["source_hash"] is None or HASH.match(str(record["source_hash"])) is not None)
        and record["origin"] in ORIGINS
        and isinstance(record["name"], str)
        and isinstance(record["scope"], str)
        and isinstance(overridden, list)
        and all(isinstance(kind, str) for kind in overridden)
        and isinstance(record["declared_at"], str)
        and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", record["declared_at"]) is not None
        and record["method"] == METHOD
        and (record["prev"] is None or HASH.match(str(record["prev"])) is not None)
        and isinstance(record["hash"], str)
        and HASH.match(record["hash"]) is not None
    )


def _parse(data: bytes, record_ok=_record_ok) -> Store:
    """Parse and verify a ledger. ``record_ok`` checks one record's fields (see approvals)."""
    try:
        value = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_no_duplicates,
            parse_constant=_reject_constant,
        )
    except UnicodeDecodeError:
        return Store("invalid", "bad_json")
    except ValueError as exc:  # includes JSONDecodeError
        return Store("invalid", "duplicate_key" if "duplicate_key" in str(exc) else "bad_json")
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "records"}
        or value["schema_version"] != SCHEMA_VERSION
        or isinstance(value["schema_version"], bool)
        or not isinstance(value["records"], list)
        or not all(record_ok(r) for r in value["records"])
    ):
        return Store("invalid", "bad_schema")
    previous = None
    for record in value["records"]:
        if record["prev"] != previous or record["hash"] != record_hash(record):
            return Store("invalid", "chain_broken")
        previous = record["hash"]
    return Store("ok", None, value["records"])


def _own_private(st: os.stat_result, what: str) -> tuple[str, str] | None:
    if st.st_uid != os.getuid():
        return "insecure", "owner"
    if st.st_mode & 0o077:
        return "insecure", f"{what}_permissions"
    return None


def _check_directory(state_dir: Path) -> tuple[str, str | None]:
    """(status, reason) of the state directory: absent, ok, or why it cannot be used."""
    try:
        st = os.lstat(state_dir)
    except FileNotFoundError:
        return "absent", None
    except OSError:
        return "unreadable", "directory_unreadable"
    if stat.S_ISLNK(st.st_mode):
        return "rejected", "symlink"
    if not stat.S_ISDIR(st.st_mode):
        return "rejected", "not_a_directory"
    return _own_private(st, "directory") or ("ok", None)


def read(state_dir: Path | str) -> Store:
    """Read the store. Creates nothing. A missing store is ``absent``, which is normal."""
    return read_file(state_dir, STORE_FILE, _parse)


def read_file(state_dir: Path | str, store_file: str, parse) -> Store:
    """Read ``store_file`` of the state directory with the same safety checks, via ``parse``.

    The approvals ledger (``scriptfy.approvals``) is read the same way.
    """
    state_dir = Path(state_dir)
    status, reason = _check_directory(state_dir)
    if status == "absent":
        return Store("absent", None)
    if status != "ok":
        return Store(status, reason)
    path = state_dir / store_file
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return Store("absent", None)
    except OSError:
        return Store("unreadable", "file_unreadable")
    if stat.S_ISLNK(st.st_mode):
        return Store("rejected", "symlink")
    if not stat.S_ISREG(st.st_mode):
        return Store("rejected", "not_regular_file")
    problem = _own_private(st, "file")
    if problem is not None:
        return Store(*problem)
    if st.st_size > MAX_BYTES:
        return Store("invalid", "too_large")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return Store("rejected", "symlink")
        return Store("unreadable", "file_unreadable")
    try:
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (st.st_dev, st.st_ino) or not stat.S_ISREG(
            opened.st_mode
        ):
            return Store("rejected", "changed_while_reading")
        data = os.read(fd, MAX_BYTES + 1)
    except OSError:
        return Store("unreadable", "file_unreadable")
    finally:
        os.close(fd)
    if len(data) > MAX_BYTES:
        return Store("invalid", "too_large")
    return parse(data)


def current(records: list[dict]) -> dict[str, dict]:
    """The declaration in force for each skill: its latest record, unless that withdraws it."""
    latest: dict[str, dict] = {}
    for record in records:
        latest[record["skill_id"]] = record
    return {key: record for key, record in latest.items() if record["origin"] != "unknown"}


# ------------------------------------------------------------------ writing


def _check_fields(fields: dict) -> None:
    if set(fields) != INPUT_KEYS:
        raise ValueError(f"fields must be exactly {sorted(INPUT_KEYS)}")
    if not isinstance(fields["skill_id"], str) or not fields["skill_id"]:
        raise ValueError("skill_id must be a non-empty string")
    if fields["origin"] not in ORIGINS:
        raise ValueError(f"origin must be one of {ORIGINS}")
    if fields["source_hash"] is not None and not HASH.match(str(fields["source_hash"])):
        raise ValueError("source_hash must be sha256:<64 hex digits> or None")
    if fields["method"] != METHOD:
        raise ValueError(f"method must be {METHOD}")


def _ensure_directory(state_dir: Path) -> None:
    status, reason = _check_directory(state_dir)
    if status == "absent":
        try:
            state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            state_dir.chmod(0o700)
        except OSError as exc:
            raise StoreError("directory_unwritable") from exc
        status, reason = _check_directory(state_dir)
    if status != "ok":
        raise StoreError(reason or status)


def _write(state_dir: Path, records: list[dict], store_file: str = STORE_FILE) -> None:
    data = (
        json.dumps({"schema_version": SCHEMA_VERSION, "records": records}, indent=1) + "\n"
    ).encode()
    if len(data) > MAX_BYTES:
        raise StoreError("too_large")
    temporary = state_dir / f".{store_file}.{uuid.uuid4().hex}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(temporary, flags, 0o600)
        try:
            os.fchmod(fd, 0o600)
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view) :]
            os.fsync(fd)
        finally:
            os.close(fd)
        temporary.replace(state_dir / store_file)
    except OSError as exc:
        raise StoreError("write_failed") from exc
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        except OSError:  # nothing more can be done; the store itself is intact
            pass
    try:
        dir_fd = os.open(state_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:  # the replace happened; syncing the folder is best effort
        pass


def mutate(state_dir: Path | str, store_file: str, lock_file: str, parse, build) -> dict | None:
    """Add the record ``build(store)`` returns to a ledger, under its lock.

    ``build`` gets the store as read inside the lock and returns the full record to add (with
    ``prev`` and ``hash``), or ``None`` to add nothing. Raises ``StoreError`` if the state
    directory or the ledger cannot be trusted or written; nothing is changed in that case.
    """
    state_dir = Path(state_dir)
    _ensure_directory(state_dir)
    lock_flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        lock = os.open(state_dir / lock_file, lock_flags, 0o600)
    except OSError as exc:
        raise StoreError("lock_failed") from exc
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        store = read_file(state_dir, store_file, parse)
        if store.status not in TRUSTED:
            raise StoreError(store.reason or store.status)
        record = build(store)
        if record is None:
            return None
        _write(state_dir, [*store.records, record], store_file)
        return record
    finally:
        os.close(lock)  # closing releases the lock


def append(state_dir: Path | str, fields: dict) -> dict:
    """Add one declaration to the store and return the full record.

    ``fields``: skill_id, source_hash, origin, name, scope, evidence_overridden, method.
    Raises ``ValueError`` for bad fields and ``StoreError`` if the state directory or the
    store cannot be trusted or written. Nothing is changed in that case.
    """
    _check_fields(fields)

    def build(store: Store) -> dict:
        previous = store.records[-1]["hash"] if store.records else None
        record = dict(fields) | {
            "declaration_id": uuid.uuid4().hex,
            "declared_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "prev": previous,
        }
        record["evidence_overridden"] = list(record["evidence_overridden"])
        record["hash"] = record_hash(record)
        return record

    return mutate(state_dir, STORE_FILE, LOCK_FILE, _parse, build)
