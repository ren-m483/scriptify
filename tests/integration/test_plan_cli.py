"""AT-0301-09..15, 19: ``plan check``, ``approve --plan``, ``plan freeze`` and ``plan verify``.

Everything runs on copies in a temporary folder: the fixtures under tests/fixtures are never
written. The approval dialog is a real pseudo-terminal, as for ``approve`` itself.
"""

import json
import os
import shutil
import stat

import pytest

from scriptfy import approvals, plan
from tests.inventory_helpers import snapshot
from tests.plan_helpers import EXAMPLE_PATH, Env, example, write_plan
from tests.provenance_helpers import run_command, run_in_terminal, run_json
from tests.rights_helpers import approve_args


@pytest.fixture
def env(tmp_path) -> Env:
    return Env(tmp_path)


def plan_hash_of(env: Env) -> str:
    return plan.plan_hash(plan.read_file(env.plan_path))


def frozen(capsys, env: Env):
    """Approve (as the pty dialog would) and freeze; return the file written."""
    env.grant(plan_hash_of(env))
    code, out, err = run_command(capsys, *env.freeze_args("--format", "json"))
    assert code == 0, (out, err)
    (path,) = env.frozen_files()
    return path


# --- AT-0301-09 / 10: plan check


def test_the_first_plan_passes_check_against_the_fixture_cases(capsys, env):
    code, data, err = run_json(capsys, *env.check_args())
    assert code == 0, err
    assert data["valid"] is True and data["errors"] == []
    assert data["plan_hash"] == plan_hash_of(env)
    assert data["counts"] == {
        "requirements": 10, "critical": 10, "cases": 5, "held_out": 3, "checks": 2,
    }  # fmt: skip
    assert data["tool"]["name"] == "scriptfy"


def test_the_skill_id_in_the_plan_is_not_needed_to_check_the_files(capsys, env):
    document = example()  # still says personal:<ROOT>/...
    write_plan(env.plan_path, document)
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 0 and data["valid"] is True


def test_check_prints_the_requirement_table_without_the_labels_of_held_out_cases(capsys, env):
    code, out, _ = run_command(capsys, *env.check_args())
    assert code == 0
    for needle in ("R01", "R10", "csv-01-normal", "K01", "plan_hash", env.document["goal"][:20]):
        assert needle in out or needle == env.document["goal"][:20]
    for held in env.document["held_out"]:
        assert held["id"] not in out
    code, out, _ = run_command(capsys, *env.check_args("--format", "json"))
    for held in env.document["held_out"]:
        assert held["id"] not in out
    assert "purpose" not in json.dumps(json.loads(out)["requirements"])


def test_check_writes_nothing_and_is_small(capsys, env, tmp_path):
    before = snapshot(tmp_path)
    code, out, _ = run_command(capsys, *env.check_args("--format", "json"))
    assert code == 0 and len(out.encode()) <= 16 * 1024
    assert snapshot(tmp_path) == before
    assert not (env.layout.state / "plans").exists()


@pytest.mark.parametrize(
    ("what", "needle"),
    [
        ("missing_input", "csv-02-header-only"),
        ("missing_expected", "csv-03-quoted-unicode-ties"),
        ("changed_input", "csv-01-normal"),
        ("changed_expected", "csv-05-bad-quantity"),
        ("changed_held_out", "held_out"),
    ],
)
def test_a_case_file_that_is_missing_or_does_not_match_its_hash_is_named(capsys, env, what, needle):
    folder = env.cases
    if what == "missing_input":
        (folder / "csv-02-header-only" / "input.csv").unlink()
    elif what == "missing_expected":
        (folder / "csv-03-quoted-unicode-ties" / "expected.json").unlink()
    elif what == "changed_input":
        with (folder / "csv-01-normal" / "input.csv").open("a") as handle:
            handle.write("2026-11-02,East,Pen,1,1.00\n")
    elif what == "changed_expected":
        (folder / "csv-05-bad-quantity" / "expected.json").write_text("{}")
    else:
        (folder / "csv-07-independent-negative" / "expected.json").write_text("{}")
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 2 and data["valid"] is False
    assert any(needle in error for error in data["errors"])


def test_the_independent_set_in_the_cases_file_must_equal_the_held_out_list(capsys, env):
    index = json.loads((env.cases / "cases.json").read_text())
    for case in index["cases"]:  # a held-out case turned into a generation case, or the reverse
        if case["id"] == "csv-08-independent-three-decimals":
            case["independent"] = False
    (env.cases / "cases.json").write_text(json.dumps(index))
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 2
    assert any("csv-08-independent-three-decimals" in error for error in data["errors"])
    index = json.loads((env.cases / "cases.json").read_text())
    for case in index["cases"]:
        if case["id"] == "csv-01-normal":
            case["independent"] = True
    (env.cases / "cases.json").write_text(json.dumps(index))
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 2 and any("csv-01-normal" in error for error in data["errors"])


def test_a_plan_case_that_is_not_in_the_cases_file_is_named(capsys, env):
    document = example(env.skill_id)
    document["cases"][0]["id"] = "csv-99-not-there"
    env.rewrite(document)
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 2 and any("csv-99-not-there" in error for error in data["errors"])


def test_a_symlinked_case_file_is_not_followed(capsys, env, tmp_path):
    target = env.cases / "csv-01-normal" / "input.csv"
    original = target.read_bytes()
    outside = tmp_path / "outside.csv"
    outside.write_bytes(original)
    target.unlink()
    target.symlink_to(outside)
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 2 and any(
        "csv-01-normal" in error and "link" in error for error in data["errors"]
    )


def test_a_fifo_case_file_is_refused_without_waiting(capsys, env):
    target = env.cases / "csv-02-header-only" / "input.csv"
    target.unlink()
    os.mkfifo(target)
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 2 and any("csv-02-header-only" in error for error in data["errors"])


def test_the_gaps_in_traceability_stop_check_and_are_all_listed(capsys, env):
    document = example(env.skill_id)
    document["checks"] = []
    for case in document["cases"] + document["held_out"]:
        case["requirement_ids"] = [r for r in case["requirement_ids"] if r != "R04"]
    env.rewrite(document)
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 2 and data["valid"] is False
    assert any("R04" in e for e in data["errors"]) and any("R10" in e for e in data["errors"])
    rows = {row["id"]: row for row in data["requirements"]}
    assert rows["R04"]["cases"] == []


def test_a_plan_that_cannot_be_read_is_an_input_error_with_the_place(capsys, env):
    env.plan_path.write_text('{"schema_version": 1, "unknown": 1}')
    code, out, err = run_command(capsys, *env.check_args())
    assert code == 2 and "unexpected key" in err + out


def test_a_missing_plan_or_cases_folder_is_an_input_error(capsys, env, tmp_path):
    code, _, err = run_command(capsys, "plan", "check", str(tmp_path / "none.json"),
                               "--cases-root", str(env.cases))  # fmt: skip
    assert code == 2 and err
    code, _, err = run_command(capsys, "plan", "check", str(env.plan_path),
                               "--cases-root", str(tmp_path / "none"))  # fmt: skip
    assert code == 2 and err


def test_check_output_cannot_hide_control_characters(capsys, env):
    document = example(env.skill_id)
    document["requirements"][0]["title"] = "Columns"
    env.rewrite(document)
    code, out, _ = run_command(capsys, *env.check_args())
    assert code == 0 and "\x1b" not in out


# --- AT-0301-11: approve --plan


def test_the_approval_shows_the_plan_and_binds_to_its_hash(env):
    expected = plan_hash_of(env)
    args = approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path))
    code, terminal, out, err = run_in_terminal(args, ["plan"])
    assert code == 0, err
    for needle in (expected, "requirements", "10", "critical", "held-out", "synthetic", "plan"):
        assert needle in terminal, needle
    for held in env.document["held_out"]:
        assert held["id"] not in terminal
    (record,) = [r for r in approvals.read(env.layout.state).records if r["kind"] == "approval"]
    assert record["operation"] == "plan" and record["plan_hash"] == expected
    assert record["candidate_hash"] is None


def test_an_approval_without_a_plan_keeps_a_null_plan_hash(env):
    code, _, _, err = run_in_terminal(approve_args(env.layout, env.skill_id, "plan"), ["plan"])
    assert code == 0, err
    (record,) = [r for r in approvals.read(env.layout.state).records if r["kind"] == "approval"]
    assert record["plan_hash"] is None


def test_without_a_terminal_the_plan_approval_is_refused(capsys, env):
    code, _, err = run_command(
        capsys, *approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path))
    )
    assert code == 3 and "no_terminal" in err
    assert approvals.read(env.layout.state).records == []


def test_any_other_answer_records_nothing(env):
    args = approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path))
    for answer in ("yes", "analyze", "y", ""):
        code, _, _, _ = run_in_terminal(args, [answer])
        assert code == 3
    assert approvals.read(env.layout.state).records == []


def test_plan_belongs_to_the_plan_operation_only(capsys, env):
    code, _, err = run_command(
        capsys, *approve_args(env.layout, env.skill_id, "analyze", "--plan", str(env.plan_path))
    )
    assert code == 2 and "--plan" in err
    assert approvals.read(env.layout.state).records == []


def test_a_plan_for_another_skill_or_another_content_is_refused_before_the_question(env):
    other = example(env.layout.skill_id("project", "vendor-formatter"))
    write_plan(env.plan_path, other)
    code, terminal, _, err = run_in_terminal(
        approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path)), ["plan"]
    )
    assert code == 2 and "Type plan" not in terminal
    changed = example(env.skill_id)
    changed["source"]["source_hash"] = "sha256:" + "0" * 64
    write_plan(env.plan_path, changed)
    code, terminal, _, err = run_in_terminal(
        approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path)), ["plan"]
    )
    assert code == 2 and "Type plan" not in terminal
    assert approvals.read(env.layout.state).records == []


def test_an_invalid_plan_or_one_with_gaps_is_refused_before_the_question(env):
    document = example(env.skill_id)
    document["checks"] = []
    env.rewrite(document)
    code, terminal, _, err = run_in_terminal(
        approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path)), ["plan"]
    )
    assert code == 2 and "R10" in err and "Type plan" not in terminal
    env.plan_path.write_text("{}")
    code, terminal, _, err = run_in_terminal(
        approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path)), ["plan"]
    )
    assert code == 2 and "Type plan" not in terminal
    assert approvals.read(env.layout.state).records == []


# --- AT-0301-12: no freeze without a matching approval


@pytest.mark.parametrize("kind", ["none", "analyze_only", "no_plan_hash", "other_plan", "expired"])
def test_no_approval_for_this_exact_plan_means_no_freeze(capsys, env, kind):
    reasons = {
        "none": "no_approval",
        "analyze_only": "approval_for_other_operation",
        "no_plan_hash": "plan_changed",
        "other_plan": "plan_changed",
        "expired": "approval_expired",
    }
    if kind == "analyze_only":
        env.grant(None, operation="analyze")
    elif kind == "no_plan_hash":
        env.grant(None)
    elif kind == "other_plan":
        env.grant("sha256:" + "a" * 64)
    elif kind == "expired":
        env.grant(plan_hash_of(env), minutes=60, ago=120)
    before = snapshot(env.layout.state)
    code, data, _ = run_json(capsys, *env.freeze_args())
    assert code == 3 and data["decision"]["allowed"] is False
    assert data["decision"]["reason"] == reasons[kind]
    assert env.frozen_files() == []
    assert snapshot(env.layout.state) == before  # no approval used, nothing written


def test_a_changed_skill_invalidates_the_approval(capsys, env):
    env.grant(plan_hash_of(env))
    skill = env.layout.personal / "csv-sales-summary" / "SKILL.md"
    skill.write_text(skill.read_text() + "\nAn added line.\n")
    code, data, err = run_json(capsys, *env.freeze_args())
    assert code == 6 and env.frozen_files() == []  # the plan names the old content


# --- AT-0301-13: the freeze


def test_freeze_writes_one_private_file_and_uses_the_approval_once(capsys, env):
    path = frozen(capsys, env)
    digest = plan_hash_of(env)
    assert path.name == f"plan-{digest[7:23]}.json" and path.parent.name == "plans"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    record = json.loads(path.read_text())
    assert record["plan_hash"] == digest and record["plan"] == plan.read_file(env.plan_path)
    assert record["approval"] == {"operation": "plan", "consumed": True}
    cases = {c["id"]: c for c in record["frozen"]["cases"]}
    assert len(cases) == 8 and sum(c["independent"] for c in cases.values()) == 3
    assert cases["csv-06-independent-normal"]["input_sha256"].startswith("sha256:")
    assert set(record["frozen"]["evaluation"]) == {
        "comparison_hash", "output_schema_hash", "cases_hash",
    }  # fmt: skip
    used = [r for r in approvals.read(env.layout.state).records if r["kind"] == "consumption"]
    assert len(used) == 1


def test_the_frozen_file_names_what_may_be_given_to_a_generator(capsys, env):
    record = json.loads(frozen(capsys, env).read_text())
    inputs = record["frozen"]["generation_inputs"]
    assert "plan" in inputs
    for case in env.document["cases"]:
        assert any(case["id"] in item for item in inputs)
    for held in env.document["held_out"]:
        assert not any(held["id"] in item for item in inputs)
    assert not any(item.endswith("cases.json") for item in inputs)


def test_the_frozen_file_holds_no_content_of_an_independent_case(capsys, env):
    text = frozen(capsys, env).read_text()
    for held in env.document["held_out"]:
        folder = env.cases / held["id"]
        for name in ("input.csv", "expected.json"):
            for line in (folder / name).read_text().splitlines():
                if len(line) > 12:
                    assert line not in text


def test_freeze_reports_without_the_whole_file(capsys, env):
    env.grant(plan_hash_of(env))
    code, data, err = run_json(capsys, *env.freeze_args())
    assert code == 0, err
    assert data["decision"] == {"allowed": True, "reason": None, "operation": "plan"}
    assert data["approval"] == {"required": True, "consumed": True}
    assert data["plan_hash"] == plan_hash_of(env)
    assert data["frozen_file"] == str(env.frozen_files()[0])
    assert "plan" not in data  # the plan itself is in the file, not on the screen


def test_the_second_freeze_is_refused_and_no_approval_is_used(capsys, env):
    path = frozen(capsys, env)
    before = path.read_bytes()
    env.grant(plan_hash_of(env))
    code, _, err = run_command(capsys, *env.freeze_args())
    assert code == 2 and "already" in err
    assert path.read_bytes() == before  # never overwritten
    consumed = [r for r in approvals.read(env.layout.state).records if r["kind"] == "consumption"]
    assert len(consumed) == 1  # the second approval is still unused


def test_one_approval_freezes_once(capsys, env):
    env.grant(plan_hash_of(env))
    assert run_command(capsys, *env.freeze_args())[0] == 0
    (path,) = env.frozen_files()
    path.unlink()
    code, data, _ = run_json(capsys, *env.freeze_args())
    assert code == 3 and data["decision"]["reason"] == "approval_used"
    assert env.frozen_files() == []


def test_a_plan_changed_after_the_approval_is_not_frozen(capsys, env):
    env.grant(plan_hash_of(env))
    document = example(env.skill_id)
    document["goal"] += " And one more thing."
    env.rewrite(document)
    code, data, _ = run_json(capsys, *env.freeze_args())
    assert code == 3 and data["decision"]["reason"] == "plan_changed"
    assert env.frozen_files() == []


def test_the_whole_flow_with_the_real_dialog(capsys, env):
    args = approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path))
    code, _, _, err = run_in_terminal(args, ["plan"])
    assert code == 0, err
    code, out, err = run_command(capsys, *env.freeze_args())
    assert code == 0, err
    assert "Frozen" in out and plan_hash_of(env) in out
    code, out, err = run_command(capsys, *env.verify_args(env.frozen_files()[0]))
    assert code == 0, err


# --- AT-0301-14: bad input never uses an approval


def test_a_plan_with_gaps_is_never_frozen_and_uses_no_approval(capsys, env):
    document = example(env.skill_id)
    document["checks"] = []
    env.rewrite(document)
    env.grant(plan_hash_of(env))
    code, _, err = run_command(capsys, *env.freeze_args())
    assert code == 2 and "R10" in err
    assert not any(r["kind"] == "consumption" for r in approvals.read(env.layout.state).records)
    assert env.frozen_files() == []


def test_a_case_that_does_not_match_stops_the_freeze_before_the_approval(capsys, env):
    env.grant(plan_hash_of(env))
    (env.cases / "csv-05-bad-quantity" / "expected.json").write_text("{}")
    code, _, err = run_command(capsys, *env.freeze_args())
    assert code == 2 and "csv-05-bad-quantity" in err
    assert not any(r["kind"] == "consumption" for r in approvals.read(env.layout.state).records)


def test_an_unknown_skill_and_missing_roots_are_input_errors(capsys, env):
    document = example(env.layout.skill_id("personal", "file-inventory"))
    document["source"]["skill_id"] = "personal:0123456789ab/nothing"
    env.rewrite(document)
    code, _, err = run_command(capsys, *env.freeze_args())
    assert code == 2 and "no skill" in err
    code, _, err = run_command(
        capsys, "plan", "freeze", str(env.plan_path), "--cases-root", str(env.cases)
    )
    assert code == 2 and "no root" in err


def test_a_state_dir_inside_a_scanned_folder_is_refused(capsys, env):
    args = env.freeze_args()
    args[args.index("--state-dir") + 1] = str(env.layout.personal / "state")
    code, _, err = run_command(capsys, *args)
    assert code == 2 and "inside a folder that is scanned" in err
    assert not (env.layout.personal / "state").exists()


def test_a_broken_ledger_is_exit_5_and_writes_nothing(capsys, env):
    env.grant(plan_hash_of(env))
    ledger = env.layout.state / approvals.STORE_FILE
    ledger.write_text("not a ledger")
    code, _, err = run_command(capsys, *env.freeze_args())
    assert code in (3, 5) and env.frozen_files() == []


def test_an_unwritable_plans_folder_stops_before_the_approval_is_used(capsys, env):
    env.grant(plan_hash_of(env))
    (env.layout.state / "plans").write_text("a file where the folder should be")
    code, _, err = run_command(capsys, *env.freeze_args())
    assert code == 2 and err
    assert not any(r["kind"] == "consumption" for r in approvals.read(env.layout.state).records)


# --- AT-0301-15: verify


def test_verify_accepts_what_was_just_frozen(capsys, env):
    path = frozen(capsys, env)
    code, data, err = run_json(capsys, *env.verify_args(path))
    assert code == 0, err
    assert data["unchanged"] is True and data["changes"] == []
    assert data["plan_hash"] == plan_hash_of(env)


@pytest.mark.parametrize(
    ("what", "needle"),
    [
        ("expected", "csv-01-normal"),
        ("input", "csv-02-header-only"),
        ("held_out_expected", "csv-06-independent-normal"),
        ("held_out_input", "csv-08-independent-three-decimals"),
        ("removed_case", "csv-04-missing-column"),
        ("cases_index", "independent"),
    ],
)
def test_a_change_to_what_was_frozen_is_found_and_named(capsys, env, what, needle):
    path = frozen(capsys, env)
    folder = env.cases
    if what == "expected":
        target = folder / "csv-01-normal" / "expected.json"
        target.write_bytes(target.read_bytes().replace(b"525.75", b"525.76"))
    elif what == "input":
        with (folder / "csv-02-header-only" / "input.csv").open("a") as handle:
            handle.write(" ")
    elif what == "held_out_expected":
        (folder / "csv-06-independent-normal" / "expected.json").write_text("{}")
    elif what == "held_out_input":
        (folder / "csv-08-independent-three-decimals" / "input.csv").write_text("x")
    elif what == "removed_case":
        shutil.rmtree(folder / "csv-04-missing-column")
    else:
        index = json.loads((folder / "cases.json").read_text())
        for case in index["cases"]:
            if case["id"] == "csv-07-independent-negative":
                case["independent"] = False
        (folder / "cases.json").write_text(json.dumps(index))
    code, data, _ = run_json(capsys, *env.verify_args(path))
    assert code == 6 and data["unchanged"] is False
    assert any(needle in change for change in data["changes"])


@pytest.mark.parametrize(
    "edit",
    [
        lambda r: r["plan"]["comparison"].update(numeric_tolerance=1),
        lambda r: r["plan"]["contract"]["output"]["schema"].update(type="array"),
        lambda r: r["plan"]["requirements"][0].update(statement="Anything goes."),
        lambda r: r["frozen"]["evaluation"].update(comparison_hash="sha256:" + "0" * 64),
        lambda r: r["frozen"]["evaluation"].update(cases_hash="sha256:" + "0" * 64),
        lambda r: r["frozen"]["cases"][0].update(expected_sha256="sha256:" + "0" * 64),
        lambda r: r["frozen"]["generation_inputs"].append("csv-06-independent-normal/input.csv"),
        lambda r: r["frozen"]["generation_inputs"].pop(),
        lambda r: r.update(plan_hash="sha256:" + "0" * 64),
    ],
)
def test_a_changed_frozen_file_is_found(capsys, env, edit):
    path = frozen(capsys, env)
    record = json.loads(path.read_text())
    edit(record)
    path.write_text(json.dumps(record))
    code, data, _ = run_json(capsys, *env.verify_args(path))
    assert code == 6 and data["changes"]


def test_a_frozen_file_renamed_to_another_hash_is_found(capsys, env, tmp_path):
    path = frozen(capsys, env)
    other = path.with_name("plan-" + "0" * 16 + ".json")
    path.rename(other)
    code, data, _ = run_json(capsys, *env.verify_args(other))
    assert code == 6 and any("name" in change for change in data["changes"])


@pytest.mark.parametrize("content", ["", "{}", "[]", "not json", '{"schema_version": 1}'])
def test_a_frozen_file_that_is_not_one_is_an_input_error(capsys, env, content):
    path = env.base / "plan-0000000000000000.json"
    path.write_text(content)
    code, _, err = run_command(capsys, *env.verify_args(path))
    assert code == 2 and err


def test_verify_writes_nothing(capsys, env, tmp_path):
    path = frozen(capsys, env)
    before = snapshot(tmp_path)
    assert run_command(capsys, *env.verify_args(path))[0] == 0
    assert snapshot(tmp_path) == before


# --- AT-0301-19: nothing else changed


def test_the_help_lists_plan_and_the_old_commands_are_unchanged(capsys):
    code, out, _ = run_command(capsys, "--help")
    assert code == 0 and "plan" in out
    for command in ("inventory", "classify", "analyze", "approve", "authorize"):
        assert command in out
    code, _, _ = run_command(capsys, "convert")
    assert code == 2


# --- found by the mutation checks: defences that other defences were hiding


def test_a_linked_folder_inside_the_cases_root_is_not_followed(capsys, env, tmp_path):
    outside = tmp_path / "elsewhere"
    shutil.copytree(env.cases / "csv-01-normal", outside)
    shutil.rmtree(env.cases / "csv-01-normal")
    (env.cases / "csv-01-normal").symlink_to(outside, target_is_directory=True)
    code, data, _ = run_json(capsys, *env.check_args())
    assert code == 2
    assert any("csv-01-normal" in e and "outside" in e for e in data["errors"])


def test_the_plan_changed_while_the_user_was_deciding_records_nothing(env):
    args = approve_args(env.layout, env.skill_id, "plan", "--plan", str(env.plan_path))

    def change(_index: int) -> None:
        document = example(env.skill_id)
        document["goal"] += " Changed at the last moment."
        write_plan(env.plan_path, document)

    code, _, _, err = run_in_terminal(args, ["plan"], before_answer=change)
    assert code == 6, err
    assert approvals.read(env.layout.state).records == []


def test_writing_a_frozen_file_never_replaces_one(env, tmp_path):
    record = {"schema_version": 1, "marker": "first"}
    target = tmp_path / "plan-0000000000000000.json"
    plan.write_frozen(target, record)
    with pytest.raises(plan.PlanError, match="already frozen"):
        plan.write_frozen(target, {"schema_version": 1, "marker": "second"})
    assert json.loads(target.read_text())["marker"] == "first"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_the_case_hash_of_the_evaluation_covers_the_held_out_cases():
    document = plan.read_file(EXAMPLE_PATH)
    before = plan.evaluation(document)["cases_hash"]
    document["held_out"][0]["expected_sha256"] = "sha256:" + "0" * 64
    assert plan.evaluation(document)["cases_hash"] != before
    document = plan.read_file(EXAMPLE_PATH)
    document["cases"][0]["input_sha256"] = "sha256:" + "0" * 64
    assert plan.evaluation(document)["cases_hash"] != before
