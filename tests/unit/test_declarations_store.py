"""STEP 02-01 / AT-0201-12: the declaration store in the state directory.

See docs/evidence/STEP-02-01/acceptance.md ("申告の台帳"). Everything happens under tmp_path.
"""

import json
import os
import re
import stat
import threading
from pathlib import Path

import pytest

from scriptfy import declarations
from tests.inventory_helpers import snapshot

FIELDS = {
    "skill_id": "personal:aaaaaaaaaaaa/my-skill",
    "source_hash": "sha256:" + "a" * 64,
    "origin": "self_authored",
    "name": "my-skill",
    "scope": "personal",
    "evidence_overridden": [],
    "method": "interactive_terminal",
}


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "state"


def add(state: Path, **changes) -> dict:
    return declarations.append(state, FIELDS | changes)


def file_of(state: Path) -> Path:
    return state / declarations.STORE_FILE


def rewrite(state: Path, change) -> None:
    path = file_of(state)
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))
    path.chmod(0o600)


# --- where the store lives


def test_default_state_dir_follows_xdg_state_home(isolated_home, monkeypatch):
    assert declarations.default_state_dir() == isolated_home / ".local" / "state" / "scriptfy"
    monkeypatch.setenv("XDG_STATE_HOME", str(isolated_home / "elsewhere"))
    assert declarations.default_state_dir() == isolated_home / "elsewhere" / "scriptfy"


@pytest.mark.parametrize("value", [None, "", "relative/state"])
def test_default_state_dir_ignores_a_missing_or_relative_xdg_state_home(
    isolated_home, monkeypatch, value
):
    if value is None:
        monkeypatch.delenv("XDG_STATE_HOME")
    else:
        monkeypatch.setenv("XDG_STATE_HOME", value)
    assert declarations.default_state_dir() == isolated_home / ".local" / "state" / "scriptfy"


# --- reading nothing, writing the first record


def test_a_missing_store_is_absent_and_reading_creates_nothing(tmp_path, state):
    before = snapshot(tmp_path)
    assert declarations.read(state) == declarations.Store("absent", None, [])
    state.mkdir(mode=0o700)
    assert declarations.read(state).status == "absent"
    assert snapshot(tmp_path) == before | {"state": (stat.S_IFDIR, 0o40700, None)}


def test_the_first_record_creates_the_store_with_private_permissions(state):
    record = add(state)
    assert stat.S_IMODE(state.stat().st_mode) == 0o700
    assert stat.S_IMODE(file_of(state).stat().st_mode) == 0o600
    assert re.fullmatch(r"[0-9a-f]{32}", record["declaration_id"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", record["declared_at"])
    assert record["prev"] is None
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", record["hash"])
    assert {k: record[k] for k in FIELDS} == FIELDS
    store = declarations.read(state)
    assert store.status == "ok"
    assert store.records == [record]
    assert sorted(p.name for p in state.iterdir()) == sorted(
        [declarations.LOCK_FILE, declarations.STORE_FILE]
    )  # no temporary file is left


def test_records_are_chained(state):
    first, second, third = (
        add(state),
        add(state, origin="third_party"),
        add(state, origin="unknown"),
    )
    assert second["prev"] == first["hash"] and third["prev"] == second["hash"]
    assert len({first["declaration_id"], second["declaration_id"], third["declaration_id"]}) == 3
    assert declarations.read(state).records == [first, second, third]


def test_record_fields_are_checked_before_writing(state):
    with pytest.raises(ValueError, match="origin"):
        add(state, origin="official")
    with pytest.raises(ValueError, match="skill_id"):
        declarations.append(state, {k: v for k, v in FIELDS.items() if k != "skill_id"})
    assert not state.exists()


def test_an_existing_state_dir_with_loose_permissions_is_refused(state):
    state.mkdir(mode=0o755)
    state.chmod(0o755)
    with pytest.raises(declarations.StoreError) as raised:
        add(state)
    assert raised.value.reason == "directory_permissions"
    assert not file_of(state).exists()


def test_a_symlinked_state_dir_is_refused(tmp_path, state):
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    state.symlink_to(real, target_is_directory=True)
    with pytest.raises(declarations.StoreError) as raised:
        add(state)
    assert raised.value.reason == "symlink"
    assert list(real.iterdir()) == []
    assert declarations.read(state).status == "rejected"


# --- AT-0201-12: a store that cannot be trusted


def test_changing_a_value_breaks_the_chain(state):
    add(state)
    rewrite(state, lambda d: d["records"][0].update(origin="third_party"))
    store = declarations.read(state)
    assert (store.status, store.reason) == ("invalid", "chain_broken")
    assert store.records == []


def test_forging_a_record_and_its_hash_still_breaks_the_next_one(state):
    first, _ = add(state), add(state, origin="third_party")

    def forge(data):
        data["records"][0]["origin"] = "unknown"
        data["records"][0]["hash"] = declarations.record_hash(data["records"][0])

    rewrite(state, forge)
    assert declarations.read(state).status == "invalid"  # the second record's prev no longer fits
    assert first["origin"] == "self_authored"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["records"].pop(0),  # drop the first of three
        lambda d: d["records"].reverse(),
        lambda d: d["records"].append(dict(d["records"][0])),
        lambda d: d["records"][1].update(skill_id="personal:aaaaaaaaaaaa/other"),
        lambda d: d["records"][2].update(prev=None),
    ],
)
def test_editing_the_list_breaks_the_chain(state, change):
    add(state), add(state, origin="third_party"), add(state, origin="unknown")
    rewrite(state, change)
    assert declarations.read(state).status == "invalid"


def test_the_last_record_can_be_cut_without_a_trace_but_never_forged(state):
    # A chain cannot show that a newer record was removed: the store is not a security
    # boundary against its own user (design section 16). It does reject anything inconsistent.
    add(state), add(state, origin="third_party")
    rewrite(state, lambda d: d["records"].pop())
    assert declarations.read(state).status == "ok"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(schema_version=2),
        lambda d: d.update(records="none"),
        lambda d: d.update(extra=1),
        lambda d: d["records"][0].update(extra=1),
        lambda d: d["records"][0].pop("evidence_overridden"),
        lambda d: d["records"][0].update(origin="official"),
        lambda d: d["records"][0].update(source_hash="not-a-hash"),
        lambda d: d["records"][0].update(declared_at="yesterday"),
        lambda d: d["records"][0].update(method="a script"),
        lambda d: d["records"][0].update(evidence_overridden="license_file"),
    ],
)
def test_a_store_that_does_not_match_the_schema_is_invalid(state, change):
    add(state)

    def apply(data):
        change(data)
        if data.get("records") and isinstance(data["records"], list):
            for record in data["records"]:  # keep the hashes right: only the schema is wrong
                if isinstance(record, dict) and "hash" in record:
                    record["hash"] = declarations.record_hash(record)

    rewrite(state, apply)
    store = declarations.read(state)
    assert store.status == "invalid"
    assert store.records == []


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"{not json",
        b"[]",
        b"\xff\xfe",
        b'{"schema_version": 1, "records": [], "records": []}',
        b'{"schema_version": NaN, "records": []}',
    ],
)
def test_broken_json_is_invalid(state, content):
    state.mkdir(mode=0o700)
    file_of(state).write_bytes(content)
    file_of(state).chmod(0o600)
    assert declarations.read(state).status == "invalid"


def test_an_oversized_store_is_invalid_without_being_read(state):
    state.mkdir(mode=0o700)
    with file_of(state).open("wb") as handle:
        handle.truncate(declarations.MAX_BYTES + 1)
    file_of(state).chmod(0o600)
    store = declarations.read(state)
    assert (store.status, store.reason) == ("invalid", "too_large")


def test_loose_file_permissions_are_insecure(state):
    add(state)
    file_of(state).chmod(0o644)
    store = declarations.read(state)
    assert (store.status, store.reason) == ("insecure", "file_permissions")
    assert store.records == []


def test_loose_directory_permissions_are_insecure(state):
    add(state)
    state.chmod(0o755)
    store = declarations.read(state)
    assert (store.status, store.reason) == ("insecure", "directory_permissions")


def test_a_symlinked_store_file_is_rejected(tmp_path, state):
    add(state)
    real = tmp_path / "real.json"
    real.write_bytes(file_of(state).read_bytes())
    real.chmod(0o600)
    file_of(state).unlink()
    file_of(state).symlink_to(real)
    assert declarations.read(state).status == "rejected"
    with pytest.raises(declarations.StoreError):
        add(state)


def test_a_store_that_is_not_a_regular_file_is_rejected(state):
    state.mkdir(mode=0o700)
    file_of(state).mkdir()
    assert declarations.read(state).status == "rejected"
    fifo_state = state.parent / "fifo-state"
    fifo_state.mkdir(mode=0o700)
    os.mkfifo(fifo_state / declarations.STORE_FILE)
    assert declarations.read(fifo_state).status == "rejected"  # and reading did not block


def test_an_unreadable_store_file(state):
    add(state)
    file_of(state).chmod(0o000)
    try:
        assert declarations.read(state).status == "unreadable"
    finally:
        file_of(state).chmod(0o600)


@pytest.mark.parametrize("breakage", ["invalid", "insecure"])
def test_nothing_is_appended_to_a_store_that_cannot_be_trusted(state, breakage):
    add(state)
    if breakage == "invalid":
        rewrite(state, lambda d: d["records"][0].update(origin="third_party"))
    else:
        file_of(state).chmod(0o644)
    before = file_of(state).read_bytes()
    with pytest.raises(declarations.StoreError) as raised:
        add(state, origin="unknown")
    assert raised.value.reason in {"chain_broken", "file_permissions"}
    assert file_of(state).read_bytes() == before


# --- writing safely


def test_a_failed_write_leaves_the_old_store_and_no_temporary_file(state, monkeypatch):
    add(state)
    before = file_of(state).read_bytes()

    def broken_replace(src, dst):
        raise OSError("disk full")

    with monkeypatch.context() as patched:  # never monkeypatch.undo(): it would undo HOME too
        patched.setattr(declarations.os, "replace", broken_replace)
        with pytest.raises(declarations.StoreError):
            add(state, origin="third_party")
    assert file_of(state).read_bytes() == before
    assert sorted(p.name for p in state.iterdir()) == sorted(
        [declarations.LOCK_FILE, declarations.STORE_FILE]
    )


def test_concurrent_appends_keep_one_valid_chain(state):
    add(state)  # create the store first: only the appending races
    errors: list[Exception] = []

    def worker(n: int) -> None:
        try:
            for _ in range(5):
                add(state, name=f"worker-{n}")
        except Exception as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    store = declarations.read(state)
    assert store.status == "ok"
    assert len(store.records) == 21


# --- which declaration is current


def test_current_is_the_latest_record_per_skill_and_unknown_withdraws():
    def rec(skill_id: str, origin: str, n: int) -> dict:
        return {"skill_id": skill_id, "origin": origin, "declaration_id": str(n)}

    records = [
        rec("a", "self_authored", 1),
        rec("b", "third_party", 2),
        rec("a", "third_party", 3),
        rec("b", "unknown", 4),
    ]
    current = declarations.current(records)
    assert list(current) == ["a"]
    assert current["a"]["declaration_id"] == "3"
