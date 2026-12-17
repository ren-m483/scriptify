"""AT-0402-09: the ledger of benchmark verdicts; a ``pass`` is what makes a candidate READY."""

import json
import stat
import threading
from datetime import UTC, datetime

import pytest

from scriptfy import benchmark_ledger as ledger
from scriptfy import declarations

SKILL = "personal:aaaaaaaaaaaa/tool"
PLAN = "sha256:" + "a" * 64
CAND = "sha256:" + "c" * 64
EVAL = "sha256:" + "e" * 64
RESULTS = "sha256:" + "f" * 64
NOW = datetime(2026, 12, 17, 1, 2, 3, tzinfo=UTC)
VALID_ID = "1" * 32


def validation(verdict="pass", candidate=CAND, plan=PLAN, skill=SKILL, record_id=VALID_ID):
    return {
        "record_id": record_id, "kind": "validation", "skill_id": skill, "plan_hash": plan,
        "candidate_hash": candidate, "verdict": verdict,
    }  # fmt: skip


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def add(state, verdict="pass", validations=None, **change):
    fields = {
        "skill_id": SKILL, "plan_hash": PLAN, "candidate_hash": CAND,
        "validation_record_id": VALID_ID, "verdict": verdict,
        "reasons": [] if verdict == "pass" else ["not_met"], "results_hash": RESULTS,
        "evaluation_hash": EVAL, "token_reduction_percent": "31.25",
        "time_reduction_percent": None, "now": NOW,
    }  # fmt: skip
    got = [validation()] if validations is None else validations
    return ledger.record(state, got, **(fields | change))


def records(state):
    store = ledger.read(state)
    assert store.status in declarations.TRUSTED
    return store.records


def test_a_missing_ledger_is_absent_and_nothing_is_created(state):
    assert ledger.read(state).status == "absent"
    assert not state.exists()
    assert ledger.ready([], [validation()], SKILL, PLAN, CAND) is False


def test_a_record_is_chained_private_and_holds_only_ids_hashes_codes_and_numbers(state):
    first, second = add(state), add(state, "hold")
    assert first["prev"] is None and second["prev"] == first["hash"]
    assert set(first) == ledger.RECORD_KEYS and first["kind"] == "benchmark"
    assert stat.S_IMODE((state / ledger.STORE_FILE).stat().st_mode) == 0o600
    assert stat.S_IMODE(state.stat().st_mode) == 0o700


def test_a_pass_after_a_validation_pass_is_ready(state):
    add(state)
    assert ledger.ready(records(state), [validation()], SKILL, PLAN, CAND) is True


def test_a_hold_or_unverified_is_not_ready(state):
    add(state, "hold")
    assert ledger.ready(records(state), [validation()], SKILL, PLAN, CAND) is False
    add(state, "unverified", reasons=["conditions_not_met"])
    assert ledger.ready(records(state), [validation()], SKILL, PLAN, CAND) is False


def test_only_the_latest_verdict_counts(state):
    add(state)
    add(state, "hold")
    assert ledger.ready(records(state), [validation()], SKILL, PLAN, CAND) is False
    add(state)
    assert ledger.ready(records(state), [validation()], SKILL, PLAN, CAND) is True


def test_ready_needs_the_validation_pass_it_points_to(state):
    add(state)
    for other in (
        validation("fail"),
        validation("incomplete"),
        validation(candidate="sha256:" + "d" * 64),
        validation(plan="sha256:" + "b" * 64),
        validation(record_id="2" * 32),
    ):
        assert ledger.ready(records(state), [other], SKILL, PLAN, CAND) is False
    assert ledger.ready(records(state), [], SKILL, PLAN, CAND) is False


def test_another_candidate_plan_or_skill_is_not_ready(state):
    add(state)
    got = records(state)
    assert not ledger.ready(got, [validation()], SKILL, PLAN, "sha256:" + "d" * 64)
    assert not ledger.ready(got, [validation()], SKILL, "sha256:" + "b" * 64, CAND)
    assert not ledger.ready(got, [validation()], "personal:bbbbbbbbbbbb/x", PLAN, CAND)


@pytest.mark.parametrize(
    "validations",
    [
        [],
        [validation("fail")],
        [validation("incomplete")],
        [validation(candidate="sha256:" + "d" * 64)],
        [validation(plan="sha256:" + "b" * 64)],
        [validation(skill="personal:bbbbbbbbbbbb/x")],
        [validation(record_id="3" * 32)],
    ],
)
def test_a_verdict_is_not_written_without_the_validation_pass_it_rests_on(state, validations):
    with pytest.raises(ledger.Refused) as caught:
        add(state, validations=validations)
    assert caught.value.reason == "not_validated"
    assert ledger.read(state).status == "absent"


@pytest.mark.parametrize(
    "change",
    [
        {"verdict": "ready"},
        {"verdict": "pass", "reasons": ["not_met"]},
        {"verdict": "hold", "reasons": []},
        {"reasons": ["made_up"]},
        {"reasons": "not_met"},
        {"reasons": ["not_met", "not_met"]},
        {"candidate_hash": "sha256:xyz"},
        {"plan_hash": None},
        {"results_hash": "nope"},
        {"evaluation_hash": None},
        {"validation_record_id": "xyz"},
        {"token_reduction_percent": "lots"},
        {"token_reduction_percent": 31.25},
        {"time_reduction_percent": "1e9"},
        {"skill_id": ""},
        {"skill_id": "x" * 2000},
    ],
)
def test_bad_fields_are_refused_and_nothing_is_written(state, change):
    with pytest.raises(ValueError):
        add(state, **change)
    assert ledger.read(state).status == "absent"


@pytest.mark.parametrize(
    "tamper",
    [
        lambda d: d["records"][0].update(verdict="pass"),
        lambda d: d["records"].reverse(),
        lambda d: d["records"][0].update(extra=1),
        lambda d: d["records"].pop(0),
        lambda d: d.update(schema_version=2),
        lambda d: d["records"][0].update(token_reduction_percent="99.00"),  # noqa: S106
    ],
)
def test_a_tampered_ledger_is_not_trusted_and_is_not_written_to(state, tamper):
    add(state, "hold")
    add(state)
    path = state / ledger.STORE_FILE
    data = json.loads(path.read_text())
    tamper(data)
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    assert ledger.read(state).status == "invalid"
    before = path.read_bytes()
    with pytest.raises(declarations.StoreError):
        add(state)
    assert path.read_bytes() == before


def test_a_ledger_open_to_others_or_a_link_is_not_trusted(state, tmp_path):
    add(state)
    path = state / ledger.STORE_FILE
    path.chmod(0o644)
    assert ledger.read(state).status == "insecure"
    path.chmod(0o600)
    target = tmp_path / "other.json"
    path.rename(target)
    path.symlink_to(target)
    assert ledger.read(state).status == "rejected"


def test_two_writers_at_once_never_lose_a_record(state):
    errors = []

    def worker():
        try:
            add(state, "hold")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    got = records(state)
    assert len(got) == 8
    previous = None
    for r in got:
        assert r["prev"] == previous
        previous = r["hash"]


def test_the_ledger_is_separate_from_the_validation_ledger():
    from scriptfy import validation_ledger

    assert ledger.STORE_FILE == "benchmarks.json" != validation_ledger.STORE_FILE
    assert ledger.LOCK_FILE != validation_ledger.LOCK_FILE
