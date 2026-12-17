"""AT-0202-12, 19: the ledger of approvals (acceptance.md). Same rules as the declarations."""

import json
import os
import stat
import threading
from datetime import timedelta

import pytest

from scriptfy import approvals, declarations
from tests.rights_helpers import NOW

H1 = "sha256:" + "1" * 64
H2 = "sha256:" + "2" * 64


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def grant(state, **fields):
    args = {
        "skill_id": "personal:aaaaaaaaaaaa/tool",
        "operation": "analyze",
        "source_hash": H1,
        "plan_hash": None,
        "candidate_hash": None,
        "basis_hash": H2,
        "expires_at": NOW + timedelta(hours=1),
        "now": NOW,
    }
    return approvals.grant(state, **(args | fields))


def read_raw(state) -> dict:
    return json.loads((state / approvals.STORE_FILE).read_text())


def write_raw(state, data) -> None:
    path = state / approvals.STORE_FILE
    path.write_text(json.dumps(data))
    path.chmod(0o600)


def test_a_missing_ledger_is_absent_and_reading_creates_nothing(state):
    assert approvals.read(state).status == "absent"
    assert not state.exists()


def test_files_have_their_own_names_and_do_not_touch_the_declarations(state):
    assert approvals.STORE_FILE == "approvals.json"
    assert approvals.LOCK_FILE == "approvals.lock"
    grant(state)
    assert sorted(p.name for p in state.iterdir()) == sorted(
        [approvals.LOCK_FILE, approvals.STORE_FILE]
    )
    assert declarations.read(state).status == "absent"


def test_a_grant_is_stored_with_everything_it_binds(state):
    record = grant(state)
    assert record["kind"] == "approval" and record["decision"] == "approved"
    assert record["operation"] == "analyze" and record["scope"] == "once"
    assert record["source_hash"] == H1 and record["basis_hash"] == H2
    assert record["plan_hash"] is None and record["candidate_hash"] is None
    assert record["expires_at"] == "2026-12-15T13:00:00Z"
    assert record["created_at"] == "2026-12-15T12:00:00Z"
    assert record["actor"] == f"terminal_user:{os.getuid()}"
    assert record["method"] == "interactive_terminal" and record["ref"] is None
    store = approvals.read(state)
    assert store.status == "ok" and store.records == [record]


def test_files_are_private(state):
    grant(state)
    assert stat.S_IMODE(state.stat().st_mode) == 0o700
    for name in (approvals.STORE_FILE, approvals.LOCK_FILE):
        assert stat.S_IMODE((state / name).stat().st_mode) == 0o600


def test_records_form_a_hash_chain(state):
    first, second = grant(state), grant(state, source_hash=H2)
    assert first["prev"] is None and second["prev"] == first["hash"]
    assert second["hash"] == declarations.record_hash(second)


def test_an_exclusion_has_no_expiry(state):
    record = approvals.exclude(
        state, skill_id="personal:aaaaaaaaaaaa/tool", source_hash=H1, basis_hash=H2, now=NOW
    )
    assert record["decision"] == "excluded" and record["operation"] == "all"
    assert record["expires_at"] is None and record["scope"] == "until_changed"


def test_convert_approvals_can_be_made_from_step_03_02(state):
    # STEP 03-02 (ADR 0003 context): staging a candidate is the first thing convert allows.
    record = grant(state, operation="convert")
    assert record["operation"] == "convert" and record["scope"] == "once"


@pytest.mark.parametrize("operation", ["schedule", "benchmark", "all", ""])
def test_approvals_for_operations_that_do_not_exist_yet_cannot_be_made(state, operation):
    with pytest.raises(ValueError, match="operation"):
        grant(state, operation=operation)
    assert not state.exists()


@pytest.mark.parametrize(
    "ttl", [timedelta(0), timedelta(seconds=-5), timedelta(hours=24, seconds=1), timedelta(days=3)]
)
def test_an_expiry_outside_zero_to_24_hours_is_refused(state, ttl):
    with pytest.raises(ValueError, match="expires_at"):
        grant(state, expires_at=NOW + ttl)
    assert not state.exists()


def test_exactly_24_hours_is_allowed(state):
    assert (
        grant(state, expires_at=NOW + timedelta(hours=24))["expires_at"] == "2026-12-16T12:00:00Z"
    )


def test_a_ledger_with_a_longer_expiry_than_24_hours_is_invalid(state):
    grant(state)
    data = read_raw(state)
    record = data["records"][0]
    record["expires_at"] = "2026-12-17T12:00:00Z"
    record["hash"] = declarations.record_hash(record)
    write_raw(state, data)
    store = approvals.read(state)
    assert (store.status, store.reason) == ("invalid", "bad_schema")


def test_bad_hash_values_are_refused(state):
    with pytest.raises(ValueError, match="source_hash"):
        grant(state, source_hash="nope")
    with pytest.raises(ValueError, match="plan_hash"):
        grant(state, plan_hash="sha256:zz")


# --- consuming


def test_consuming_records_the_use_under_the_lock(state):
    record = grant(state)

    def decide(store):
        return record["record_id"] if store.records else None

    used = approvals.consume(state, decide, now=NOW + timedelta(minutes=5))
    assert used["kind"] == "consumption" and used["decision"] == "consumed"
    assert used["ref"] == record["record_id"]
    assert used["skill_id"] == record["skill_id"] and used["operation"] == "analyze"
    assert used["created_at"] == "2026-12-15T12:05:00Z"
    assert len(approvals.read(state).records) == 2


def test_consume_writes_nothing_when_nothing_is_chosen(state):
    grant(state)
    before = (state / approvals.STORE_FILE).read_bytes()
    assert approvals.consume(state, lambda store: None, now=NOW) is None
    assert (state / approvals.STORE_FILE).read_bytes() == before


def test_two_consumers_cannot_both_use_one_approval(state):
    record = grant(state)

    def decide(store):
        used = {r["ref"] for r in store.records if r["kind"] == "consumption"}
        return None if record["record_id"] in used else record["record_id"]

    results, errors = [], []

    def worker():
        try:
            results.append(approvals.consume(state, decide, now=NOW))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert sum(r is not None for r in results) == 1
    assert [r["kind"] for r in approvals.read(state).records] == ["approval", "consumption"]


def test_consume_refuses_to_name_an_approval_that_is_not_there(state):
    grant(state)
    with pytest.raises(ValueError, match="record"):
        approvals.consume(state, lambda store: "f" * 32, now=NOW)


# --- tampering (AT-0202-19)


def tamper(state, change):
    grant(state)
    grant(state, source_hash=H2)
    data = read_raw(state)
    change(data)
    write_raw(state, data)
    return approvals.read(state)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["records"][0].__setitem__("operation", "plan"),
        lambda d: d["records"][0].__setitem__("expires_at", "2026-12-15T13:30:00Z"),
        lambda d: d["records"][0].__setitem__("decision", "excluded"),
        lambda d: d["records"].reverse(),
        lambda d: d["records"].pop(0),
    ],
    ids=["operation", "expiry", "decision", "reordered", "first removed"],
)
def test_a_rewritten_ledger_is_not_trusted(state, change):
    store = tamper(state, change)
    assert store.status == "invalid" and store.records == []


def test_a_record_with_an_extra_or_missing_field_is_invalid(state):
    assert tamper(state, lambda d: d["records"][0].__setitem__("force", True)).status == "invalid"


def test_broken_json_and_duplicate_keys_are_invalid(state):
    grant(state)
    path = state / approvals.STORE_FILE
    path.write_text("{not json")
    assert approvals.read(state).reason == "bad_json"
    path.write_text('{"schema_version": 1, "schema_version": 1, "records": []}')
    assert approvals.read(state).reason == "duplicate_key"


def test_loose_permissions_and_links_are_not_trusted(state, tmp_path):
    grant(state)
    path = state / approvals.STORE_FILE
    path.chmod(0o644)
    assert approvals.read(state).status == "insecure"
    path.chmod(0o600)
    state.chmod(0o755)
    assert approvals.read(state).status == "insecure"
    state.chmod(0o700)
    real = tmp_path / "real.json"
    real.write_text(path.read_text())
    path.unlink()
    path.symlink_to(real)
    assert approvals.read(state).status == "rejected"


def test_nothing_is_appended_to_an_untrusted_ledger(state):
    grant(state)
    path = state / approvals.STORE_FILE
    path.write_text("{")
    path.chmod(0o600)
    for call in (lambda: grant(state), lambda: approvals.consume(state, lambda s: None, now=NOW)):
        with pytest.raises(approvals.StoreError):
            call()
    assert path.read_text() == "{"


def test_a_declarations_file_is_not_read_as_approvals(state):
    state.mkdir(mode=0o700)
    declarations_path = state / declarations.STORE_FILE
    declarations_path.write_text(json.dumps({"schema_version": 1, "records": []}))
    declarations_path.chmod(0o600)
    assert approvals.read(state).status == "absent"


# --- STEP 04-03: a deploy approval carries a binding hash in ``ref``; no other approval does


def test_a_deploy_approval_holds_the_binding_hash_and_is_valid_in_the_ledger(state):
    record = grant(state, operation="deploy", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    assert record["ref"] == H2 and record["operation"] == "deploy"
    assert approvals.read(state).status == "ok"


def test_a_deploy_approval_needs_a_plan_a_candidate_and_a_binding(state):
    for fields in (
        {"plan_hash": None, "candidate_hash": H2, "binding_hash": H2},
        {"plan_hash": H1, "candidate_hash": None, "binding_hash": H2},
        {"plan_hash": H1, "candidate_hash": H2, "binding_hash": None},
        {"plan_hash": H1, "candidate_hash": H2, "binding_hash": "nope"},
    ):
        with pytest.raises(ValueError, match="deploy|binding|hash"):
            grant(state, operation="deploy", **fields)
    assert not state.exists()


@pytest.mark.parametrize("operation", ["analyze", "plan", "convert", "validate"])
def test_no_other_approval_may_carry_a_binding_hash(state, operation):
    with pytest.raises(ValueError, match="binding"):
        grant(state, operation=operation, plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    assert not state.exists()


def forge(state, index, **change):
    """Change a field of a record and mend the hash chain, so only the field's rule objects."""
    data = read_raw(state)
    previous = data["records"][index - 1]["hash"] if index else None
    for position in range(index, len(data["records"])):
        record = data["records"][position]
        if position == index:
            record.update(change)
        record["prev"] = previous
        record["hash"] = declarations.record_hash(record)
        previous = record["hash"]
    write_raw(state, data)


def test_a_ledger_whose_non_deploy_approval_carries_a_ref_is_not_trusted(state):
    grant(state, operation="plan", plan_hash=H1)
    forge(state, 0, ref=H2)
    assert approvals.read(state).status == "invalid"


@pytest.mark.parametrize("ref", [None, "nope", 7, "sha256:" + "A" * 64])
def test_a_ledger_whose_deploy_approval_has_no_valid_binding_is_not_trusted(state, ref):
    grant(state, operation="deploy", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    forge(state, 0, ref=ref)
    assert approvals.read(state).status == "invalid"


@pytest.mark.parametrize("missing", ["plan_hash", "candidate_hash"])
def test_a_ledger_whose_deploy_approval_lacks_its_plan_or_candidate_is_not_trusted(state, missing):
    grant(state, operation="deploy", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    forge(state, 0, **{missing: None})
    assert approvals.read(state).status == "invalid"


def test_a_ledger_whose_deploy_approval_is_mended_but_whole_is_trusted(state):
    grant(state, operation="deploy", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    forge(state, 0, ref=H1)  # a different but valid binding: the chain is mended, the rules hold
    assert approvals.read(state).status == "ok"


def test_using_up_a_deploy_approval_keeps_the_binding_apart_from_the_reference(state):
    record = grant(state, operation="deploy", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    used = approvals.consume(state, lambda store: record["record_id"], now=NOW)
    assert used["kind"] == "consumption" and used["ref"] == record["record_id"]
    assert approvals.read(state).status == "ok"


# --- STEP 04-04: a rollback approval carries a binding hash too (AT-0404-09)


def test_a_rollback_approval_holds_the_binding_hash_and_is_valid_in_the_ledger(state):
    record = grant(state, operation="rollback", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    assert record["ref"] == H2 and record["operation"] == "rollback" and record["scope"] == "once"
    assert approvals.read(state).status == "ok"
    assert approvals.BINDING_OPERATIONS == ("deploy", "rollback")


def test_a_rollback_approval_needs_a_plan_a_candidate_and_a_binding(state):
    for fields in (
        {"plan_hash": None, "candidate_hash": H2, "binding_hash": H2},
        {"plan_hash": H1, "candidate_hash": None, "binding_hash": H2},
        {"plan_hash": H1, "candidate_hash": H2, "binding_hash": None},
        {"plan_hash": H1, "candidate_hash": H2, "binding_hash": "nope"},
    ):
        with pytest.raises(ValueError, match="rollback|binding|hash"):
            grant(state, operation="rollback", **fields)
    assert not state.exists()


def test_a_rollback_approval_lasts_at_most_24_hours_like_the_others(state):
    with pytest.raises(ValueError, match="expires_at"):
        grant(
            state, operation="rollback", plan_hash=H1, candidate_hash=H2, binding_hash=H2,
            expires_at=NOW + timedelta(hours=24, seconds=1),
        )  # fmt: skip


@pytest.mark.parametrize("ref", [None, "nope", "sha256:zz"])
def test_a_ledger_whose_rollback_approval_has_no_valid_binding_is_not_trusted(state, ref):
    grant(state, operation="rollback", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    forge(state, 0, ref=ref)
    assert approvals.read(state).status == "invalid"


@pytest.mark.parametrize("missing", ["plan_hash", "candidate_hash"])
def test_a_ledger_whose_rollback_approval_lacks_its_plan_or_candidate_is_not_trusted(
    state, missing
):
    grant(state, operation="rollback", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    forge(state, 0, **{missing: None})
    assert approvals.read(state).status == "invalid"


def test_using_up_a_rollback_approval_records_a_consumption_that_names_it(state):
    record = grant(state, operation="rollback", plan_hash=H1, candidate_hash=H2, binding_hash=H2)
    used = approvals.consume(state, lambda store: record["record_id"], now=NOW)
    assert used["kind"] == "consumption" and used["operation"] == "rollback"
    assert used["ref"] == record["record_id"]
    assert approvals.read(state).status == "ok"
