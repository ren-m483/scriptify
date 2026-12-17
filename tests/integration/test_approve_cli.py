"""AT-0202-16..19: approvals are given at a terminal, and only there (acceptance.md "CLI").

The terminal is a real pseudo-terminal (tests/provenance_helpers.run_in_terminal), so the same
rules apply as for a person typing. The skill used is the third-party MIT fixture
``project/vendor-formatter`` unless a test says otherwise.
"""

import json
import os
import stat
import subprocess
import sys
from datetime import datetime

import pytest

from scriptfy import approvals, declarations, policy, rights
from tests.inventory_helpers import make_skill, snapshot
from tests.provenance_helpers import PROMPT_END, Layout, run_in_terminal, run_json
from tests.rights_helpers import (
    MIT_TEXT,
    approve_args,
    authorize_args,
    declare_own,
    rights_args,
)


@pytest.fixture
def layout(tmp_path) -> Layout:
    return Layout(tmp_path)


@pytest.fixture
def vendor(layout) -> str:
    return layout.skill_id("project", "vendor-formatter")


def ledger(layout: Layout) -> list[dict]:
    return approvals.read(layout.state).records


def authorize(capsys, layout, skill_id, operation, *extra):
    code, data, err = run_json(capsys, *authorize_args(layout, skill_id, operation, *extra))
    return code, data, err


# --- AT-0202-16: the message and what it shows


def test_the_warning_and_every_item_are_shown_on_the_terminal_not_on_stdout(layout, vendor):
    code, terminal, out, err = run_in_terminal(approve_args(layout, vendor, "analyze"), ["analyze"])
    assert code == 0, err
    assert policy.WARNING in terminal
    for needle in (
        vendor,  # the target
        "third_party", "license_file", "Example Vendor",  # origin and its evidence
        "MIT", rights.CONDITIONS["MIT"],  # license and conditions
        policy.PRODUCT["analyze"],  # what is created
        "analyze",  # the operation
        policy.DATA_HANDLING["analyze"],  # what happens to the data
        "60 minutes",  # how long it lasts
    ):  # fmt: skip
        assert needle in terminal, needle
    assert policy.WARNING not in out and "MIT" not in out
    assert PROMPT_END not in out


def test_the_plan_message_names_what_planning_creates(layout, vendor):
    _, terminal, _, _ = run_in_terminal(approve_args(layout, vendor, "plan"), ["plan"])
    assert policy.PRODUCT["plan"] in terminal and policy.DATA_HANDLING["plan"] in terminal
    assert policy.PRODUCT["analyze"] not in terminal


@pytest.mark.parametrize(
    ("scope", "rel"),
    [("synced", "mock-example-skill"), ("project", "vendor-formatter")],
)
def test_the_warning_is_shown_for_official_and_third_party_skills(layout, scope, rel):
    skill_id = layout.skill_id(scope, rel)
    _, terminal, _, _ = run_in_terminal(approve_args(layout, skill_id, "analyze"), [""])
    assert policy.WARNING in terminal


def test_a_skill_the_user_declared_their_own_gets_no_warning_but_a_plan_still_needs_approval(
    layout, capsys
):
    mine = declare_own(layout, "personal", "csv-sales-summary")
    code, data, _ = authorize(capsys, layout, mine, "analyze")
    assert code == 0 and data["allowed"] and not data["needs_approval"]
    assert authorize(capsys, layout, mine, "plan")[1]["reason"] == "no_approval"
    code, terminal, _, err = run_in_terminal(approve_args(layout, mine, "plan"), ["plan"])
    assert code == 0, err
    assert policy.WARNING not in terminal and policy.PRODUCT["plan"] in terminal
    assert authorize(capsys, layout, mine, "plan")[0] == 0


def test_text_from_the_files_is_escaped_on_the_terminal(layout):
    evil = make_skill(layout.personal, "evil-skill")
    (evil / "LICENSE").write_text(MIT_TEXT.replace("Example Vendor", "Evil\x1b[2J Corp‮"))
    skill_id = layout.skill_id("personal", "evil-skill")
    code, terminal, _, err = run_in_terminal(approve_args(layout, skill_id, "analyze"), [""])
    assert code == 3, err
    assert "\x1b[2J" not in terminal and "‮" not in terminal
    assert "Evil\\x1b[2J Corp\\u202e" in terminal


# --- AT-0202-17: only the word itself approves


def test_typing_the_operation_records_one_approval_bound_to_this_content(layout, vendor, capsys):
    code, terminal, out, err = run_in_terminal(
        approve_args(layout, vendor, "analyze", "--format", "json"), ["analyze"]
    )
    assert code == 0, err
    saved = json.loads(out)
    (record,) = ledger(layout)
    assert saved == record
    skill = next(s for s in layout.scan()["skills"] if s["skill_id"] == vendor)
    assert record["skill_id"] == vendor and record["source_hash"] == skill["content_hash"]
    assert record["operation"] == "analyze" and record["decision"] == "approved"
    assert record["scope"] == "once" and record["kind"] == "approval"
    assert record["plan_hash"] is None and record["candidate_hash"] is None
    assert record["actor"] == f"terminal_user:{os.getuid()}"
    assert record["basis_hash"].startswith("sha256:")
    created = approvals.parse_time(record["created_at"])
    assert (approvals.parse_time(record["expires_at"]) - created).total_seconds() == 3600
    assert stat.S_IMODE(layout.state.stat().st_mode) == 0o700
    assert stat.S_IMODE((layout.state / approvals.STORE_FILE).stat().st_mode) == 0o600
    assert abs((datetime.now(approvals.UTC) - created).total_seconds()) < 120
    assert authorize(capsys, layout, vendor, "analyze")[1]["approval_id"] == record["record_id"]


@pytest.mark.parametrize(
    "answer", ["", "yes", "y", "YES", "ANALYZE", "analyse", " analyze", "analyze please", "plan"]
)
def test_any_other_answer_records_nothing(layout, vendor, answer):
    code, terminal, out, err = run_in_terminal(approve_args(layout, vendor, "analyze"), [answer])
    assert code == 3 and "not confirmed" in err
    assert not layout.state.exists()


def test_the_approval_is_used_up_by_one_use(layout, vendor, capsys):
    run_in_terminal(approve_args(layout, vendor, "analyze"), ["analyze"])
    code, data, _ = authorize(capsys, layout, vendor, "analyze")
    assert code == 0 and data["consumed"] is False  # only looking
    code, data, _ = authorize(capsys, layout, vendor, "analyze", "--consume")
    assert code == 0 and data["consumed"] is True
    kinds = [r["kind"] for r in ledger(layout)]
    assert kinds == ["approval", "consumption"]
    code, data, _ = authorize(capsys, layout, vendor, "analyze", "--consume")
    assert code == 3 and data["reason"] == "approval_used" and data["consumed"] is False
    assert len(ledger(layout)) == 2


def test_consuming_nothing_when_the_gate_says_no(layout, vendor, capsys):
    code, data, _ = authorize(capsys, layout, vendor, "analyze", "--consume")
    assert code == 3 and data["reason"] == "no_approval" and data["consumed"] is False
    assert not layout.state.exists()


def test_a_dry_look_for_a_skill_that_needs_no_approval_writes_nothing(layout, capsys):
    mine = declare_own(layout, "personal", "csv-sales-summary")
    before = snapshot(layout.base)
    code, data, _ = authorize(capsys, layout, mine, "analyze", "--consume")
    assert code == 0 and data["consumed"] is False
    assert snapshot(layout.base) == before


def test_the_approval_for_analysis_does_not_cover_a_plan(layout, vendor, capsys):
    run_in_terminal(approve_args(layout, vendor, "analyze"), ["analyze"])
    code, data, _ = authorize(capsys, layout, vendor, "plan")
    assert code == 3 and data["reason"] == "approval_for_other_operation"
    code, data, _ = authorize(capsys, layout, vendor, "convert")
    assert code == 3 and data["reason"] == "external_conversion_closed"


def test_exclude_records_the_choice_and_a_new_approval_undoes_it(layout, vendor, capsys):
    code, _, _, err = run_in_terminal(approve_args(layout, vendor, "analyze"), ["exclude"])
    assert code == 0, err
    (record,) = ledger(layout)
    assert record["decision"] == "excluded" and record["operation"] == "all"
    assert authorize(capsys, layout, vendor, "analyze")[1]["reason"] == "excluded_by_user"
    run_in_terminal(approve_args(layout, vendor, "analyze"), ["analyze"])
    assert authorize(capsys, layout, vendor, "analyze")[0] == 0


def test_the_approval_lasts_as_long_as_asked_within_24_hours(layout, vendor):
    run_in_terminal(approve_args(layout, vendor, "analyze", "--expires-in", "90"), ["analyze"])
    record = ledger(layout)[0]
    lifetime = approvals.parse_time(record["expires_at"]) - approvals.parse_time(
        record["created_at"]
    )
    assert lifetime.total_seconds() == 90 * 60


@pytest.mark.parametrize("minutes", ["0", "-5", "1441", "abc", "1.5"])
def test_an_expiry_outside_one_minute_to_24_hours_is_refused_before_asking(layout, vendor, minutes):
    code, terminal, _, err = run_in_terminal(
        approve_args(layout, vendor, "analyze", "--expires-in", minutes), ["analyze"]
    )
    assert code == 2
    assert PROMPT_END not in terminal
    assert not layout.state.exists()


def test_exactly_24_hours_is_allowed(layout, vendor):
    code, *_ = run_in_terminal(
        approve_args(layout, vendor, "analyze", "--expires-in", "1440"), ["analyze"]
    )
    assert code == 0


def test_a_skill_that_changes_while_you_decide_is_not_approved(layout, vendor):
    notice = layout.project / ".claude" / "skills" / "vendor-formatter" / "NOTICE"

    def change(_index):
        notice.write_text(notice.read_text() + "changed\n")

    code, _, _, err = run_in_terminal(
        approve_args(layout, vendor, "analyze"), ["analyze"], before_answer=change
    )
    assert code == 6 and "changed" in err
    assert not layout.state.exists()


# --- refused before anything is asked


@pytest.mark.parametrize(
    ("scope", "rel", "operation", "reason"),
    [
        ("synced", "mock-official-docs", "plan", "rights_denied"),
        ("synced", "mock-official-docs", "analyze", "rights_unknown"),
        ("project", "downloaded-tool", "analyze", "rights_unknown"),
        ("plugin", "plugin-helper", "plan", "rights_unknown"),
        ("personal", "csv-sales-summary-scriptfy", "analyze", "excluded"),
    ],
)
def test_what_the_gate_would_refuse_anyway_is_refused_before_the_question(
    layout, scope, rel, operation, reason
):
    skill_id = layout.skill_id(scope, rel)
    code, terminal, _, err = run_in_terminal(approve_args(layout, skill_id, operation), [operation])
    assert code == 3 and reason in err
    assert PROMPT_END not in terminal
    assert not layout.state.exists()


def test_an_approval_for_converting_a_skill_that_is_not_your_own_is_refused(layout, vendor):
    # From STEP 03-02 convert can be approved, but never for a skill not confirmed as your own.
    code, terminal, _, err = run_in_terminal(approve_args(layout, vendor, "convert"), ["convert"])
    assert code == 3 and "external_conversion_closed" in err
    assert PROMPT_END not in terminal
    assert not layout.state.exists()


def test_an_unknown_skill_is_an_input_error(layout):
    code, terminal, _, err = run_in_terminal(approve_args(layout, "nope", "analyze"), ["analyze"])
    assert code == 2 and "nope" in err
    assert PROMPT_END not in terminal


# --- AT-0202-18: no terminal, no approval


@pytest.mark.parametrize("stdin", [b"analyze\n", b"yes\n" * 50, b""])
def test_a_pipe_or_a_script_cannot_approve(layout, vendor, stdin):
    before = snapshot(layout.base)
    done = subprocess.run(  # noqa: S603 - fixed arguments
        [sys.executable, "-m", "scriptfy", *approve_args(layout, vendor, "analyze")],
        input=stdin,
        capture_output=True,
        start_new_session=True,  # no controlling terminal, as under an agent's shell
        timeout=60,
        check=False,
    )
    assert done.returncode == 3
    assert b"terminal" in done.stderr
    assert done.stdout == b""
    assert snapshot(layout.base) == before
    assert not layout.state.exists()


def test_authorize_never_creates_an_approval(layout, vendor, capsys):
    for operation in ("analyze", "plan", "convert"):
        authorize(capsys, layout, vendor, operation, "--consume")
    assert not layout.state.exists()


# --- AT-0202-19: a ledger that was changed is not used


def tamper(layout: Layout, change) -> None:
    path = layout.state / approvals.STORE_FILE
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))
    path.chmod(0o600)


@pytest.fixture
def approved(layout, vendor):
    run_in_terminal(approve_args(layout, vendor, "analyze"), ["analyze"])
    run_in_terminal(approve_args(layout, vendor, "plan"), ["plan"])
    return vendor


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["records"][0].__setitem__("operation", "plan"),
        lambda d: d["records"][0].__setitem__("expires_at", "2999-01-01T00:00:00Z"),
        lambda d: d["records"].reverse(),
        lambda d: d["records"].pop(0),
    ],
    ids=["operation", "expiry", "reordered", "first removed"],
)
def test_a_changed_ledger_stops_everything_that_needs_an_approval(layout, approved, capsys, change):
    tamper(layout, change)
    code, data, _ = authorize(capsys, layout, approved, "analyze", "--consume")
    assert code == 3 and data["reason"] == "approvals_untrusted" and data["consumed"] is False
    code, terminal, _, err = run_in_terminal(approve_args(layout, approved, "analyze"), ["analyze"])
    assert code == 5 and "approvals" in err
    assert PROMPT_END not in terminal
    _, shown, _ = run_json(capsys, *rights_args(layout))
    assert shown["approvals"]["status"] == "invalid"
    assert all(s["gate"]["analyze"]["result"] != "approved" for s in shown["skills"])


def test_a_loose_or_linked_ledger_is_not_used(layout, approved, capsys, tmp_path):
    path = layout.state / approvals.STORE_FILE
    path.chmod(0o644)
    assert authorize(capsys, layout, approved, "analyze")[1]["reason"] == "approvals_untrusted"
    path.chmod(0o600)
    real = tmp_path / "elsewhere.json"
    real.write_text(path.read_text())
    path.unlink()
    path.symlink_to(real)
    assert authorize(capsys, layout, approved, "analyze")[1]["reason"] == "approvals_untrusted"


def test_a_ledger_written_by_hand_without_the_chain_is_not_used(layout, vendor, capsys):
    layout.state.mkdir(mode=0o700)
    skill = next(s for s in layout.scan()["skills"] if s["skill_id"] == vendor)
    forged = {
        "record_id": "a" * 32, "kind": "approval", "skill_id": vendor, "operation": "analyze",
        "source_hash": skill["content_hash"], "plan_hash": None, "candidate_hash": None,
        "basis_hash": "sha256:" + "0" * 64, "scope": "once",
        "expires_at": "2999-01-01T00:00:00Z", "actor": "terminal_user:0",
        "decision": "approved", "created_at": "2026-12-15T12:00:00Z",
        "method": "interactive_terminal", "ref": None, "prev": None,
        "hash": "sha256:" + "0" * 64,
    }  # fmt: skip
    path = layout.state / approvals.STORE_FILE
    path.write_text(json.dumps({"schema_version": 1, "records": [forged]}))
    path.chmod(0o600)
    code, data, _ = authorize(capsys, layout, vendor, "analyze")
    assert code == 3 and data["reason"] == "approvals_untrusted"


def test_a_ledger_that_is_absent_just_means_no_approval(layout, vendor, capsys):
    assert authorize(capsys, layout, vendor, "analyze")[1]["reason"] == "no_approval"


def test_the_declarations_ledger_is_untouched_by_approvals(layout, vendor):
    declare_own(layout, "personal", "csv-sales-summary")
    before = (layout.state / declarations.STORE_FILE).read_bytes()
    run_in_terminal(approve_args(layout, vendor, "analyze"), ["analyze"])
    assert (layout.state / declarations.STORE_FILE).read_bytes() == before


# --- input errors of authorize


def test_authorize_checks_its_input(layout, vendor, capsys):
    assert authorize(capsys, layout, "nope", "analyze")[0] == 2
    assert authorize(capsys, layout, vendor, "analyze", "--plan-hash", "not-a-hash")[0] == 2
    assert authorize(capsys, layout, vendor, "analyze", "--candidate-hash", "sha256:zz")[0] == 2
    bad_operation = ["authorize", vendor, "--operation", "rollback", *layout.args()]
    assert run_json(capsys, *bad_operation)[0] == 2
