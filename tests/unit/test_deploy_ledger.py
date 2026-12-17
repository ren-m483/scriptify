"""AT-0403-10, AT-0404-01, AT-0404-12: the journal of applications (``deployments.json``)."""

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
SRC = "sha256:" + "5" * 64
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
        "alias": ALIAS, "target_root_id": ROOT, "source_hash": SRC, "now": NOW,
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
                "binding_hash", "approval_id", "generation", "action", "source_hash",
                "work_token"):  # fmt: skip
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


def test_an_application_over_a_committed_one_is_the_next_generation_and_names_its_previous(state):
    # STEP 04-04: the ledger knows which generation is in place. Whether the folder is still
    # there is decided by the file system and the state of the folder, not by the ledger.
    ledger.finish(state, begin(state), "committed", artifact_hash=CAND)
    again = begin(state, candidate_hash="sha256:" + "9" * 64)
    assert again["generation"] == 2 and again["previous_generation"] == 1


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
        {"source_hash": None},
        {"source_hash": "sha256:zz"},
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
        "aborted", "conflict_race", "archive_failed", "quarantine_failed", "state_changed",
        "recovered",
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


# --- STEP 04-04: actions, generations, what is in place (AT-0404-01)

CAND2 = "sha256:" + "2" * 64
CAND3 = "sha256:" + "3" * 64
OTHER_ROOT = "root:0badcaf1"


def apply_done(state, candidate=CAND, **change):
    started = begin(state, candidate_hash=candidate, **change)
    return ledger.finish(state, started, "committed", artifact_hash=candidate, now=NOW)


def undo_begin(state, **change):
    fields = {
        "skill_id": SKILL, "alias": ALIAS, "target_root_id": ROOT, "binding_hash": BIND,
        "approval_id": "6" * 32, "now": NOW,
    }  # fmt: skip
    return ledger.start_rollback(state, **(fields | change))


def undo_done(state, started, restored):
    return ledger.finish(state, started, "committed", artifact_hash=restored, now=NOW)


def live(state, **kw):
    return ledger.live(records(state), kw.get("skill", SKILL), ALIAS, kw.get("root", ROOT))


def test_an_apply_record_has_an_action_a_source_hash_and_a_work_token(state):
    started = begin(state)
    assert started["action"] == "apply" and started["source_hash"] == SRC
    assert ledger.TOKEN.match(started["work_token"])
    assert started["work_token"] != begin(state, skill_id="personal:bbbbbbbbbbbb/o")["work_token"]


def test_the_end_of_an_application_keeps_the_token_and_the_source_hash(state):
    done = apply_done(state)
    first = records(state)[0]
    assert done["work_token"] == first["work_token"] and done["source_hash"] == SRC
    assert done["action"] == "apply"


def test_nothing_is_in_place_until_an_application_is_committed(state):
    assert ledger.live([], SKILL, ALIAS, ROOT) is None
    begin(state)
    assert live(state) is None
    ledger.finish(state, records(state)[0], "failed", reason="copy_failed")
    assert live(state) is None
    state2 = state.parent / "state2"
    done = apply_done(state2)
    assert live(state2)["deployment_id"] == done["deployment_id"]


def test_what_is_in_place_is_decided_per_skill_alias_and_target(state):
    apply_done(state)
    assert live(state) is not None
    assert ledger.live(records(state), SKILL, "other-scriptfy", ROOT) is None
    assert ledger.live(records(state), SKILL, ALIAS, OTHER_ROOT) is None
    assert ledger.live(records(state), "personal:bbbbbbbbbbbb/o", ALIAS, ROOT) is None


def test_generations_count_up_and_each_names_the_one_in_place_before_it(state):
    apply_done(state, CAND)
    second = apply_done(state, CAND2)
    third = apply_done(state, CAND3)
    assert [second["generation"], third["generation"]] == [2, 3]
    assert (second["previous_generation"], third["previous_generation"]) == (1, 2)
    assert live(state)["generation"] == 3


def test_a_failed_application_leaves_the_next_generation_where_it_was(state):
    apply_done(state)
    failed = begin(state, candidate_hash=CAND2)
    assert failed["generation"] == 2
    ledger.finish(state, failed, "failed", reason="verify_failed")
    again = begin(state, candidate_hash=CAND2)
    assert again["generation"] == 2 and again["previous_generation"] == 1
    assert live(state)["generation"] == 1


def test_a_rollback_start_copies_what_it_takes_away_and_names_what_it_brings_back(state):
    apply_done(state, CAND)
    applied = apply_done(state, CAND2, source_hash="sha256:" + "6" * 64)
    started = undo_begin(state)
    assert started["action"] == "rollback" and started["journal_state"] == "started"
    assert started["generation"] == 2 and started["previous_generation"] == 1
    for key in ("plan_hash", "candidate_hash", "benchmark_record_hash", "source_hash", "alias"):
        assert started[key] == applied[key]
    assert started["binding_hash"] == BIND and started["approval_id"] == "6" * 32
    assert started["artifact_hash"] is None and ledger.TOKEN.match(started["work_token"])
    assert live(state)["generation"] == 2  # not undone until it is committed


def test_a_rollback_of_the_second_generation_brings_the_first_back(state):
    apply_done(state, CAND)
    apply_done(state, CAND2)
    undo_done(state, undo_begin(state), CAND)
    assert live(state)["generation"] == 1 and live(state)["candidate_hash"] == CAND


def test_a_rollback_of_the_first_generation_takes_it_away_and_nothing_is_in_place(state):
    apply_done(state)
    done = undo_done(state, undo_begin(state), None)
    assert done["artifact_hash"] is None and done["journal_state"] == "committed"
    assert live(state) is None
    with pytest.raises(ledger.Refused) as caught:
        undo_begin(state)
    assert caught.value.reason == "nothing_to_roll_back"


def test_a_rollback_with_nothing_in_place_is_refused_and_writes_nothing(state):
    with pytest.raises(ledger.Refused) as caught:
        undo_begin(state)
    assert caught.value.reason == "nothing_to_roll_back"
    assert ledger.read(state).status == "absent"


def test_a_failed_rollback_leaves_the_generation_in_place(state):
    apply_done(state)
    ledger.finish(state, undo_begin(state), "failed", reason="switch_failed")
    assert live(state)["generation"] == 1


def test_a_rollback_commit_must_carry_the_hash_of_the_generation_it_brings_back(state):
    apply_done(state, CAND)
    apply_done(state, CAND2)
    started = undo_begin(state)
    for wrong in (None, CAND2, CAND3):
        with pytest.raises(ValueError, match="artifact"):
            undo_done(state, started, wrong)
    assert len(records(state)) == 5


def test_a_rollback_of_the_first_generation_must_commit_with_no_artifact(state):
    apply_done(state)
    started = undo_begin(state)
    with pytest.raises(ValueError, match="artifact"):
        undo_done(state, started, CAND)


def test_after_a_rollback_the_next_generation_counts_on_and_names_what_is_in_place(state):
    apply_done(state, CAND)
    apply_done(state, CAND2)
    undo_done(state, undo_begin(state), CAND)
    third = begin(state, candidate_hash=CAND3)
    assert third["generation"] == 3 and third["previous_generation"] == 1
    ledger.finish(state, third, "committed", artifact_hash=CAND3)
    undo_done(state, undo_begin(state), CAND)
    assert live(state)["generation"] == 1
    undo_done(state, undo_begin(state), None)
    assert live(state) is None


def test_a_start_after_everything_was_taken_away_is_a_first_application_again(state):
    apply_done(state)
    undo_done(state, undo_begin(state), None)
    again = begin(state, candidate_hash=CAND2)
    assert again["generation"] == 2 and again["previous_generation"] is None


def test_an_unfinished_rollback_blocks_a_new_start_and_a_new_rollback(state):
    apply_done(state)
    undo_begin(state)
    with pytest.raises(ledger.Refused) as caught:
        begin(state, candidate_hash=CAND2)
    assert caught.value.reason == "interrupted"
    with pytest.raises(ledger.Refused) as again:
        undo_begin(state)
    assert again.value.reason == "interrupted"
    assert [r["action"] for r in ledger.unfinished(records(state), SKILL)] == ["rollback"]


def test_the_tokens_of_finished_applications_are_told_apart_from_unfinished_ones(state):
    done = apply_done(state)
    open_one = begin(state, candidate_hash=CAND2)
    finished, unfinished = ledger.work_tokens(records(state))
    assert finished == {done["work_token"]} and unfinished == {open_one["work_token"]}


def test_a_rollback_may_be_closed_as_recovered_and_a_second_close_is_refused(state):
    apply_done(state)
    started = undo_begin(state)
    closed = ledger.finish(state, started, "failed", reason="recovered")
    assert closed["reason"] == "recovered" and closed["action"] == "rollback"
    with pytest.raises(ledger.Refused):
        ledger.finish(state, started, "failed", reason="recovered")
    assert live(state)["generation"] == 1


def test_rollback_records_carry_no_path_or_free_text(state):
    apply_done(state)
    undo_done(state, undo_begin(state), None)
    for record in records(state):
        for key, value in record.items():
            if isinstance(value, str) and key not in ("skill_id",):
                assert "/" not in value.replace("sha256:", "") and " " not in value


@pytest.mark.parametrize(
    ("index", "change"),
    [
        (0, {"action": "restore"}),
        (0, {"action": None}),
        (0, {"source_hash": "sha256:zz"}),
        (0, {"work_token": "XYZ"}),
        (0, {"work_token": "a" * 15}),
        (0, {"work_token": None}),
        (1, {"work_token": "b" * 16}),  # an end that is not the start's own
        (1, {"action": "rollback"}),
        (1, {"source_hash": "sha256:" + "7" * 64}),
        (0, {"generation": 2}),  # the first apply must be generation 1
        (0, {"previous_generation": 1}),  # nothing was in place
    ],
)
def test_a_start_that_breaks_the_new_rules_is_not_trusted_even_with_a_mended_chain(
    state, index, change
):
    ledger.finish(state, begin(state), "committed", artifact_hash=CAND)
    forge(state, index, **change)
    assert ledger.read(state).status == "invalid"


def make_history(state):
    apply_done(state, CAND)
    apply_done(state, CAND2)
    undo_done(state, undo_begin(state), CAND)
    return records(state)


@pytest.mark.parametrize(
    ("index", "change"),
    [
        (2, {"generation": 1}),  # the second apply says it is the first
        (2, {"generation": 3}),  # skips a generation
        (2, {"previous_generation": None}),  # does not name what was in place
        (2, {"previous_generation": 5}),
        (4, {"generation": 1}),  # a rollback of the generation that is not in place
        (4, {"previous_generation": None}),  # a rollback that would take away more
        (4, {"candidate_hash": "sha256:" + "8" * 64}),  # a rollback of something else
        (4, {"plan_hash": "sha256:" + "8" * 64}),
        (4, {"source_hash": "sha256:" + "8" * 64}),
        (4, {"benchmark_record_hash": "sha256:" + "8" * 64}),
        (5, {"artifact_hash": CAND2}),  # brings back the wrong thing
        (5, {"artifact_hash": None}),  # brings back nothing though a generation was named
    ],
)
def test_a_history_that_does_not_replay_is_not_trusted_even_with_a_mended_chain(
    state, index, change
):
    make_history(state)
    forge(state, index, **change)
    assert ledger.read(state).status == "invalid"


@pytest.mark.parametrize("claimed", [None, 5])
def test_an_unfinished_start_must_name_the_generation_that_is_in_place(state, claimed):
    # No end record repeats the field here, so only the replay can notice that it is wrong.
    apply_done(state, CAND)
    begin(state)
    forge(state, 2, previous_generation=claimed)
    assert ledger.read(state).status == "invalid"


@pytest.mark.parametrize("change", [{"generation": 1}, {"previous_generation": None}])
def test_an_unfinished_rollback_must_be_of_the_generation_that_is_in_place(state, change):
    apply_done(state, CAND)
    apply_done(state, CAND2)
    undo_begin(state)
    forge(state, 4, **change)
    assert ledger.read(state).status == "invalid"


def test_the_commit_of_a_rollback_of_the_first_generation_carries_no_artifact_even_if_mended(state):
    apply_done(state, CAND)
    undo_done(state, undo_begin(state), None)
    forge(state, 3, artifact_hash=CAND)  # the end alone is changed, the chain mended
    assert ledger.read(state).status == "invalid"


def test_two_unfinished_starts_for_one_skill_are_not_trusted(state):
    begin(state)
    begin(state, skill_id="personal:bbbbbbbbbbbb/o")
    # the second start is rewritten to be of the first skill, with the chain mended
    forge(state, 1, skill_id=SKILL)
    assert ledger.read(state).status == "invalid"


def test_a_ledger_of_the_earlier_shape_is_not_trusted(state):
    begin(state)
    path = state / ledger.STORE_FILE
    data = json.loads(path.read_text())
    for key in ("action", "source_hash", "work_token"):
        data["records"][0].pop(key)
    data["records"][0]["hash"] = declarations.record_hash(data["records"][0])
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    assert ledger.read(state).status == "invalid"


def test_two_rollbacks_at_once_let_exactly_one_through(state):
    apply_done(state)
    outcomes = []

    def worker():
        try:
            undo_begin(state)
            outcomes.append("started")
        except ledger.Refused as exc:
            outcomes.append(exc.reason)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("started") == 1 and outcomes.count("interrupted") == 7


def test_the_record_of_a_generation_is_found_by_its_number_among_the_committed_applications(state):
    first = apply_done(state, CAND)
    second = apply_done(state, CAND2)
    assert ledger.generation_record(records(state), SKILL, ALIAS, ROOT, 1) == first
    assert ledger.generation_record(records(state), SKILL, ALIAS, ROOT, 2) == second
    assert ledger.generation_record(records(state), SKILL, ALIAS, ROOT, 3) is None
    assert ledger.generation_record(records(state), SKILL, ALIAS, OTHER_ROOT, 1) is None
    assert ledger.generation_record(records(state), SKILL, "other-scriptfy", ROOT, 1) is None


def test_a_generation_that_only_started_or_failed_has_no_record(state):
    begin(state)
    assert ledger.generation_record(records(state), SKILL, ALIAS, ROOT, 1) is None
    ledger.finish(state, records(state)[0], "failed", reason="copy_failed")
    assert ledger.generation_record(records(state), SKILL, ALIAS, ROOT, 1) is None
