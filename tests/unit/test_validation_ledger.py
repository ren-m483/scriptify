"""AT-0401-07: the ledger of validation results and the limit of two automatic retries."""

import json
import stat
import threading
from datetime import UTC, datetime

import pytest

from scriptfy import declarations
from scriptfy import validation_ledger as ledger

SKILL = "personal:aaaaaaaaaaaa/tool"
PLAN = "sha256:" + "a" * 64
OTHER_PLAN = "sha256:" + "b" * 64
EVAL = "sha256:" + "e" * 64
NOW = datetime(2026, 12, 17, 1, 2, 3, tzinfo=UTC)


def candidate(n: int) -> str:
    return "sha256:" + f"{n:064x}"


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def add(state, n=1, verdict="fail", plan=PLAN, **change):
    fields = {
        "skill_id": SKILL,
        "plan_hash": plan,
        "candidate_hash": candidate(n),
        "verdict": verdict,
        "gates_failed": ["G01"] if verdict == "fail" else [],
        "cases_passed": 5,
        "cases_total": 8,
        "original_hash": None,
        "evaluation_hash": EVAL,
        "now": NOW,
    }
    return ledger.record(state, **(fields | change))


def standing(state, plan=PLAN):
    store = ledger.read(state)
    assert store.status in declarations.TRUSTED
    return ledger.standing(store.records, SKILL, plan)


def test_a_missing_ledger_is_absent_and_nothing_is_created(state):
    assert ledger.read(state).status == "absent"
    assert not state.exists()
    assert ledger.standing([], SKILL, PLAN) == {
        "fails": 0,
        "passed": False,
        "stopped": False,
        "retries_left": 2,
        "last_failed": None,
        "failed": [],
        "validated": [],
    }


def test_a_record_is_chained_private_and_readable(state):
    first = add(state, 1)
    second = add(state, 2)
    assert first["prev"] is None and second["prev"] == first["hash"]
    assert stat.S_IMODE((state / ledger.STORE_FILE).stat().st_mode) == 0o600
    assert stat.S_IMODE(state.stat().st_mode) == 0o700
    assert [r["candidate_hash"] for r in ledger.read(state).records] == [candidate(1), candidate(2)]
    assert first["created_at"] == "2026-12-17T01:02:03Z"


def test_the_first_failure_leaves_two_retries(state):
    add(state, 1)
    s = standing(state)
    assert (s["fails"], s["retries_left"], s["stopped"]) == (1, 2, False)
    assert s["last_failed"] == candidate(1)


def test_two_fixes_are_allowed_and_the_third_failure_stops(state):
    add(state, 1)
    add(state, 2)
    s = standing(state)
    assert (s["fails"], s["retries_left"], s["stopped"]) == (2, 1, False)
    add(state, 3)
    s = standing(state)
    assert (s["fails"], s["retries_left"], s["stopped"]) == (3, 0, True)
    assert ledger.refusal(s, candidate(4)) == "retries_exhausted"


def test_a_stopped_plan_refuses_even_a_new_candidate_and_even_the_one_that_failed(state):
    for n in (1, 2, 3):
        add(state, n)
    s = standing(state)
    assert ledger.refusal(s, candidate(9)) == "retries_exhausted"
    assert ledger.refusal(s, candidate(3)) == "retries_exhausted"


def test_the_same_candidate_may_not_be_run_again_after_it_failed(state):
    add(state, 1)
    s = standing(state)
    assert ledger.refusal(s, candidate(1)) == "same_candidate_failed"
    assert ledger.refusal(s, candidate(2)) is None


def test_an_earlier_failed_candidate_is_also_refused(state):
    add(state, 1)
    add(state, 2)
    s = standing(state)
    assert ledger.refusal(s, candidate(1)) == "same_candidate_failed"


def test_an_incomplete_run_does_not_count_and_may_be_repeated(state):
    add(state, 1, verdict="incomplete", gates_failed=["G09"])
    s = standing(state)
    assert (s["fails"], s["retries_left"], s["stopped"]) == (0, 2, False)
    assert ledger.refusal(s, candidate(1)) is None


def test_a_pass_ends_the_count_and_is_listed(state):
    add(state, 1)
    add(state, 2, verdict="pass", gates_failed=[])
    s = standing(state)
    assert s["passed"] is True and s["validated"] == [candidate(2)] and s["stopped"] is False
    assert ledger.refusal(s, candidate(2)) is None


def test_a_pass_after_three_failures_is_not_possible_but_an_earlier_pass_keeps_it_open(state):
    add(state, 1, verdict="pass", gates_failed=[])
    for n in (2, 3, 4):
        add(state, n)
    s = standing(state)
    assert s["fails"] == 3 and s["passed"] and s["stopped"] is False


def test_another_plan_or_skill_starts_afresh(state):
    for n in (1, 2, 3):
        add(state, n)
    assert standing(state, OTHER_PLAN)["fails"] == 0
    store = ledger.read(state)
    assert ledger.standing(store.records, "personal:bbbbbbbbbbbb/other", PLAN)["fails"] == 0


def test_recording_a_refused_run_is_itself_refused(state):
    for n in (1, 2, 3):
        add(state, n)
    with pytest.raises(ledger.Refused) as caught:
        add(state, 4)
    assert caught.value.reason == "retries_exhausted"
    assert len(ledger.read(state).records) == 3
    with pytest.raises(ledger.Refused) as again:
        add(state, 3, plan=PLAN)
    assert again.value.reason == "retries_exhausted"


def test_recording_the_same_failed_candidate_again_is_refused(state):
    add(state, 1)
    with pytest.raises(ledger.Refused) as caught:
        add(state, 1)
    assert caught.value.reason == "same_candidate_failed"


@pytest.mark.parametrize(
    "change",
    [
        {"verdict": "ready"},
        {"verdict": "pass", "gates_failed": ["G01"]},
        {"verdict": "fail", "gates_failed": []},
        {"gates_failed": ["G99"]},
        {"gates_failed": "G01"},
        {"candidate_hash": "sha256:xyz"},
        {"plan_hash": None},
        {"original_hash": "nope"},
        {"cases_passed": -1},
        {"cases_total": True},
        {"cases_passed": 9, "cases_total": 8},
        {"skill_id": ""},
        {"skill_id": "x" * 2000},
    ],
)
def test_bad_fields_are_refused_and_nothing_is_written(state, change):
    with pytest.raises(ValueError):
        add(state, 1, **change)
    assert ledger.read(state).status == "absent"


@pytest.mark.parametrize(
    "tamper",
    [
        lambda d: d["records"][0].update(verdict="pass"),
        lambda d: d["records"].reverse(),
        lambda d: d["records"][0].update(extra=1),
        lambda d: d["records"].pop(0),
        lambda d: d.update(schema_version=2),
        lambda d: d["records"][0].update(cases_passed=8),
    ],
)
def test_a_tampered_ledger_is_not_trusted_and_is_not_written_to(state, tamper):
    add(state, 1)
    add(state, 2)
    path = state / ledger.STORE_FILE
    data = json.loads(path.read_text())
    tamper(data)
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    assert ledger.read(state).status == "invalid"
    before = path.read_bytes()
    with pytest.raises(declarations.StoreError):
        add(state, 3)
    assert path.read_bytes() == before


def test_a_ledger_open_to_others_is_not_trusted(state):
    add(state, 1)
    (state / ledger.STORE_FILE).chmod(0o644)
    assert ledger.read(state).status == "insecure"
    with pytest.raises(declarations.StoreError):
        add(state, 2)


def test_a_symlinked_ledger_is_rejected(state, tmp_path):
    add(state, 1)
    target = tmp_path / "other.json"
    (state / ledger.STORE_FILE).rename(target)
    (state / ledger.STORE_FILE).symlink_to(target)
    assert ledger.read(state).status == "rejected"


def test_two_writers_at_once_never_lose_a_record(state):
    errors = []

    def worker(n):
        try:
            add(state, n, verdict="incomplete", gates_failed=["G09"])
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(1, 9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    store = ledger.read(state)
    assert store.status == "ok" and len(store.records) == 8
    previous = None
    for r in store.records:
        assert r["prev"] == previous
        previous = r["hash"]


def test_a_record_holds_only_ids_hashes_codes_and_counts(state):
    record = add(state, 1)
    assert set(record) == ledger.RECORD_KEYS
    assert record["gates_failed"] == ["G01"] and record["kind"] == "validation"
