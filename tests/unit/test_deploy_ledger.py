"""AT-0403-10: the journal of applications (``deployments.json``)."""

import json
import stat
import threading
from datetime import UTC, datetime

import pytest

from scriptfy import declarations
from scriptfy import deploy_ledger as ledger

SKILL = "personal:aaaaaaaaaaaa/tool"
PLAN = "sha256:" + "a" * 64
CAND = "sha256:" + "c" * 64
BENCH = "sha256:" + "b" * 64
BIND = "sha256:" + "d" * 64
APPROVAL = "7" * 32
ROOT = "root:0badcafe"
ALIAS = "tool-scriptfy"
NOW = datetime(2026, 12, 17, 1, 2, 3, tzinfo=UTC)


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def begin(state, **change):
    fields = {
        "skill_id": SKILL, "plan_hash": PLAN, "candidate_hash": CAND,
        "benchmark_record_hash": BENCH, "binding_hash": BIND, "approval_id": APPROVAL,
        "alias": ALIAS, "target_root_id": ROOT, "now": NOW,
    }  # fmt: skip
    return ledger.start(state, **(fields | change))


def records(state):
    store = ledger.read(state)
    assert store.status in declarations.TRUSTED
    return store.records


def test_a_missing_ledger_is_absent_and_nothing_is_created(state):
    assert ledger.read(state).status == "absent"
    assert not state.exists()


def test_a_start_is_a_chained_private_record_of_ids_hashes_and_codes(state):
    started = begin(state)
    assert set(started) == ledger.RECORD_KEYS and started["kind"] == "deployment"
    assert started["journal_state"] == "started" and started["generation"] == 1
    assert started["previous_generation"] is None and started["artifact_hash"] is None
    assert started["reason"] is None and started["prev"] is None
    assert stat.S_IMODE((state / ledger.STORE_FILE).stat().st_mode) == 0o600
    assert stat.S_IMODE(state.stat().st_mode) == 0o700


def test_a_commit_ties_to_its_start_and_carries_the_artifact_hash(state):
    started = begin(state)
    done = ledger.finish(state, started, "committed", artifact_hash=CAND, now=NOW)
    assert done["deployment_id"] == started["deployment_id"] and done["prev"] == started["hash"]
    assert done["journal_state"] == "committed" and done["artifact_hash"] == CAND
    for key in ("skill_id", "plan_hash", "candidate_hash", "alias", "target_root_id",
                "binding_hash", "approval_id", "generation"):  # fmt: skip
        assert done[key] == started[key]
    assert ledger.unfinished(records(state)) == []


def test_a_failure_is_recorded_with_its_reason(state):
    started = begin(state)
    done = ledger.finish(state, started, "failed", reason="switch_failed", now=NOW)
    assert done["journal_state"] == "failed" and done["reason"] == "switch_failed"
    assert done["artifact_hash"] is None
    assert ledger.unfinished(records(state)) == []


def test_a_start_without_an_end_is_unfinished(state):
    started = begin(state)
    assert [r["record_id"] for r in ledger.unfinished(records(state))] == [started["record_id"]]
    assert ledger.unfinished(records(state), SKILL) != []
    assert ledger.unfinished(records(state), "personal:bbbbbbbbbbbb/other") == []


def test_a_second_start_is_refused_while_one_is_unfinished_even_for_another_alias(state):
    begin(state)
    with pytest.raises(ledger.Refused) as caught:
        begin(state, alias="other-scriptfy", target_root_id="root:00000001")
    assert caught.value.reason == "interrupted"
    assert len(records(state)) == 1


def test_a_start_for_another_skill_is_not_blocked_by_an_unfinished_one(state):
    begin(state)
    begin(state, skill_id="personal:bbbbbbbbbbbb/other")
    assert len(records(state)) == 2


def test_an_alias_applied_before_and_taken_away_by_hand_gets_the_next_generation(state):
    # Whether the folder is still there is decided by the file system (a conflict), not by the
    # ledger: after the user removed it by hand, a new first application is a new generation.
    ledger.finish(state, begin(state), "committed", artifact_hash=CAND)
    again = begin(state)
    assert again["generation"] == 2 and again["previous_generation"] is None


def test_a_failed_application_may_be_tried_again(state):
    ledger.finish(state, begin(state), "failed", reason="copy_failed")
    again = begin(state)
    assert again["generation"] == 1 and len(records(state)) == 3


def test_applied_lists_the_committed_applications(state):
    ledger.finish(state, begin(state), "committed", artifact_hash=CAND)
    found = ledger.applied(records(state), SKILL, ALIAS, ROOT)
    assert len(found) == 1 and found[0]["journal_state"] == "committed"
    assert ledger.applied(records(state), SKILL, "x-scriptfy", ROOT) == []


@pytest.mark.parametrize(
    "change",
    [
        {"skill_id": ""},
        {"skill_id": "x" * 2000},
        {"plan_hash": "nope"},
        {"candidate_hash": None},
        {"benchmark_record_hash": "sha256:zz"},
        {"binding_hash": None},
        {"approval_id": "xyz"},
        {"alias": "Bad Alias"},
        {"alias": "a--b"},
        {"alias": "x" * 65},
        {"target_root_id": "/abs/path"},
        {"target_root_id": "root:XYZ"},
    ],
)
def test_bad_fields_are_refused_and_nothing_is_written(state, change):
    with pytest.raises(ValueError):
        begin(state, **change)
    assert ledger.read(state).status == "absent"


def test_a_commit_must_carry_the_hash_of_the_candidate_that_was_started(state):
    started = begin(state)
    with pytest.raises(ValueError, match="artifact"):
        ledger.finish(state, started, "committed", artifact_hash="sha256:" + "e" * 64)
    with pytest.raises(ValueError, match="artifact"):
        ledger.finish(state, started, "committed")
    assert len(records(state)) == 1


@pytest.mark.parametrize("reason", [None, "", "made_up", 5])
def test_a_failure_must_name_a_known_reason(state, reason):
    started = begin(state)
    with pytest.raises(ValueError, match="reason"):
        ledger.finish(state, started, "failed", reason=reason)
    assert len(records(state)) == 1


def test_the_known_reasons_are_the_ways_an_application_can_fail():
    assert set(ledger.FAIL_REASONS) == {
        "copy_failed", "verify_failed", "switch_failed", "post_verify_failed", "record_failed",
        "aborted", "conflict_race",
    }  # fmt: skip


def test_a_start_is_not_a_finish_and_an_unknown_state_is_refused(state):
    started = begin(state)
    for state_name in ("started", "done", "", None):
        with pytest.raises(ValueError, match="state"):
            ledger.finish(state, started, state_name, artifact_hash=CAND)


def test_an_application_can_be_finished_only_once(state):
    started = begin(state)
    ledger.finish(state, started, "failed", reason="copy_failed")
    with pytest.raises(ledger.Refused) as caught:
        ledger.finish(state, started, "committed", artifact_hash=CAND)
    assert caught.value.reason == "already_finished"
    assert len(records(state)) == 2


def test_a_finish_for_a_start_that_is_not_in_the_ledger_is_refused(state):
    started = begin(state)
    other = dict(started, deployment_id="9" * 32)
    with pytest.raises(ledger.Refused) as caught:
        ledger.finish(state, other, "failed", reason="copy_failed")
    assert caught.value.reason == "no_start"


@pytest.mark.parametrize(
    "tamper",
    [
        lambda d: d["records"][0].update(alias="evil-scriptfy"),
        lambda d: d["records"].reverse(),
        lambda d: d["records"][0].update(extra=1),
        lambda d: d["records"].pop(0),
        lambda d: d.update(schema_version=2),
        lambda d: d["records"][1].update(journal_state="started"),
        lambda d: d["records"][1].update(deployment_id="8" * 32),
    ],
)
def test_a_tampered_ledger_is_not_trusted_and_is_not_written_to(state, tamper):
    first = begin(state)
    ledger.finish(state, first, "committed", artifact_hash=CAND)
    path = state / ledger.STORE_FILE
    data = json.loads(path.read_text())
    tamper(data)
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    assert ledger.read(state).status == "invalid"
    before = path.read_bytes()
    with pytest.raises(declarations.StoreError):
        begin(state, skill_id="personal:bbbbbbbbbbbb/other")
    assert path.read_bytes() == before


def test_a_ledger_open_to_others_or_a_link_is_not_trusted(state, tmp_path):
    begin(state)
    path = state / ledger.STORE_FILE
    path.chmod(0o644)
    assert ledger.read(state).status == "insecure"
    path.chmod(0o600)
    target = tmp_path / "other.json"
    path.rename(target)
    path.symlink_to(target)
    assert ledger.read(state).status == "rejected"


def test_two_starts_at_once_for_the_same_skill_let_exactly_one_through(state):
    outcomes = []

    def worker():
        try:
            begin(state)
            outcomes.append("started")
        except ledger.Refused as exc:
            outcomes.append(exc.reason)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("started") == 1 and outcomes.count("interrupted") == 7
    assert len(records(state)) == 1


def test_nothing_in_a_record_is_a_path_or_free_text(state):
    started = begin(state)
    ledger.finish(state, started, "failed", reason="switch_failed")
    text = (state / ledger.STORE_FILE).read_text()
    assert str(state) not in text and "/" not in "".join(
        v for r in records(state) for k, v in r.items() if isinstance(v, str) and k != "skill_id"
    ).replace("sha256:", "")


def forge(state, index, **change):
    """Change a field of a record and mend the hash chain, so only the field's rule objects."""
    path = state / ledger.STORE_FILE
    data = json.loads(path.read_text())
    previous = data["records"][index - 1]["hash"] if index else None
    for position in range(index, len(data["records"])):
        record = data["records"][position]
        if position == index:
            record.update(change)
        record["prev"] = previous
        record["hash"] = declarations.record_hash(record)
        previous = record["hash"]
    path.write_text(json.dumps(data))
    path.chmod(0o600)


@pytest.mark.parametrize(
    ("index", "change"),
    [
        (1, {"artifact_hash": "sha256:" + "5" * 64}),  # a commit of something else
        (1, {"artifact_hash": None}),  # a commit of nothing
        (1, {"reason": "copy_failed"}),  # a commit with a failure's reason
        (0, {"artifact_hash": CAND}),  # a start that already has an artifact
        (0, {"reason": "aborted"}),  # a start that already failed
        (1, {"journal_state": "failed", "artifact_hash": None, "reason": "nonsense"}),
        (1, {"journal_state": "failed", "artifact_hash": CAND, "reason": "aborted"}),
        (1, {"generation": 7}),  # an end that is not the start's own
    ],
)
def test_a_record_whose_fields_contradict_its_state_is_not_trusted_even_with_a_mended_chain(
    state, index, change
):
    first = begin(state)
    ledger.finish(state, first, "committed", artifact_hash=CAND)
    forge(state, index, **change)
    assert ledger.read(state).status == "invalid"
