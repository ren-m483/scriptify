"""AT-0302-04..08, 16..19: ``approve --operation convert`` and ``convert prepare|check|seal``.

Everything runs on copies in a temporary folder (the layout, the cases, the state folder).
The candidate is only checked: no test here runs a candidate's code.
"""

import json
import stat

import pytest

from scriptfy import approvals, plan, staging
from tests.inventory_helpers import snapshot
from tests.provenance_helpers import run_command, run_in_terminal, run_json
from tests.rights_helpers import approve_args
from tests.staging_helpers import MANIFEST, Stage, manifest_for, read, write


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    return s


def prepared(capsys, stage: Stage):
    stage.grant_convert()
    code, data, err = run_json(capsys, *stage.convert_args("prepare"))
    assert code == 0, (data, err)
    return data


def approvals_used(stage: Stage) -> int:
    """The convert approvals used up (the plan approval used for the freeze is not counted)."""
    return len(
        [
            r
            for r in approvals.read(stage.layout.state).records
            if r["kind"] == "consumption" and r["operation"] == "convert"
        ]
    )


def staging_exists(stage: Stage) -> bool:
    return (stage.layout.state / "staging").exists()


# --- AT-0302-04: approve --operation convert --plan


def test_the_convert_approval_shows_the_plan_and_binds_to_its_hash(stage):
    args = approve_args(stage.layout, stage.skill_id, "convert", "--plan", str(stage.plan_path))
    code, terminal, _, err = run_in_terminal(args, ["convert"])
    assert code == 0, err
    for needle in (stage.digest, "requirements", "convert", "synthetic", stage.alias):
        assert needle in terminal, needle
    for held in stage.document["held_out"]:
        assert held["id"] not in terminal
    records = [r for r in approvals.read(stage.layout.state).records if r["kind"] == "approval"]
    assert records[-1]["operation"] == "convert" and records[-1]["plan_hash"] == stage.digest


def test_the_convert_dialog_asks_for_the_word_convert(stage):
    args = approve_args(stage.layout, stage.skill_id, "convert", "--plan", str(stage.plan_path))
    code, terminal, _, _ = run_in_terminal(args, ["plan"])
    assert code == 3 and "Type convert" in terminal
    assert not [r for r in approvals.read(stage.layout.state).records if r["kind"] == "approval"
                and r["operation"] == "convert"]  # fmt: skip


def test_the_plan_changed_while_the_user_was_deciding_records_nothing(stage):
    args = approve_args(stage.layout, stage.skill_id, "convert", "--plan", str(stage.plan_path))

    def change(_index: int) -> None:
        document = json.loads(stage.plan_path.read_text())
        document["goal"] += " Changed at the last moment."
        stage.plan_path.write_text(json.dumps(document))

    code, _, _, err = run_in_terminal(args, ["convert"], before_answer=change)
    assert code == 6, err
    assert not [r for r in approvals.read(stage.layout.state).records
                if r["kind"] == "approval" and r["operation"] == "convert"]  # fmt: skip


def test_plan_stays_refused_for_the_other_operations(capsys, stage):
    # (STEP 03-04: validate now takes --plan, with --candidate-hash; analyze still does not)
    code, _, err = run_command(
        capsys,
        *approve_args(stage.layout, stage.skill_id, "analyze", "--plan", str(stage.plan_path)),
    )
    assert code == 2 and "--plan" in err


# --- AT-0302-05: refusals


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        # the layout's plan approval was used for the freeze: it is the "other operation" here
        (lambda s: None, "approval_for_other_operation"),
        (lambda s: s.grant(s.digest, operation="analyze"), "approval_for_other_operation"),
        (lambda s: s.grant("sha256:" + "5" * 64, operation="convert"), "plan_changed"),
        (lambda s: s.grant(None, operation="convert"), "plan_changed"),
        (lambda s: s.grant_convert(ago=120, minutes=60), "approval_expired"),
    ],
    ids=["none", "other operation", "other plan", "no plan", "expired"],
)
def test_prepare_is_refused_without_a_fitting_approval(capsys, stage, setup, reason):
    setup(stage)
    code, out, _ = run_command(capsys, *stage.convert_args("prepare", "--format", "json"))
    data = json.loads(out)
    assert code == 3
    assert data["decision"]["allowed"] is False and data["decision"]["reason"] == reason
    assert not staging_exists(stage)
    assert data["approval"]["consumed"] is False
    assert any("approve" in step and "--operation convert" in step for step in data["next_steps"])
    assert "Synthetic fixture" not in out and "type A" not in out


def test_an_approval_can_be_used_once(capsys, stage):
    prepared(capsys, stage)
    assert approvals_used(stage) == 1
    code, out, _ = run_command(capsys, *stage.convert_args("prepare", "--format", "json"))
    assert code == 3 and json.loads(out)["decision"]["reason"] == "approval_used"


def test_the_table_of_a_refusal_says_why_and_what_the_user_does(capsys, stage):
    code, out, _ = run_command(capsys, *stage.convert_args("prepare"))
    assert code == 3
    assert "approval_for_other_operation" in out and "scriptfy approve" in out
    assert "--operation convert" in out
    assert not staging_exists(stage)


# --- AT-0302-06: what is checked before the approval is used


def recheck_works(capsys, stage: Stage) -> None:
    """The approval was not used up by the failure: prepare now succeeds with the same one."""
    code, data, err = run_json(capsys, *stage.convert_args("prepare"))
    assert code == 0, (data, err)


def test_a_changed_case_file_stops_prepare_with_6_and_keeps_the_approval(capsys, stage):
    stage.grant_convert()
    path = stage.cases / "csv-01-normal" / "input.csv"
    original = path.read_bytes()
    path.write_bytes(original + b"2026-11-09,East,Pen,1,1.00\n")
    code, _, err = run_command(capsys, *stage.convert_args("prepare"))
    assert code == 6 and ("differs" in err or "changed" in err)
    assert not staging_exists(stage)
    path.write_bytes(original)
    recheck_works(capsys, stage)


def test_a_changed_skill_stops_prepare_with_6_and_keeps_the_approval(capsys, stage):
    stage.grant_convert()
    skill = stage.layout.personal / "csv-sales-summary" / "SKILL.md"
    original = skill.read_bytes()
    skill.write_bytes(original + b"\nExtra line.\n")
    code, _, err = run_command(capsys, *stage.convert_args("prepare"))
    assert code == 6 and "content" in err
    assert not staging_exists(stage)
    skill.write_bytes(original)
    recheck_works(capsys, stage)


def test_a_skill_other_than_the_plans_stops_prepare_with_2(capsys, stage):
    stage.grant_convert()
    other = stage.layout.skill_id("project", "vendor-formatter")
    args = stage.convert_args("prepare")
    args[2] = other
    code, _, err = run_command(capsys, *args)
    assert code == 2 and "plan" in err
    assert not staging_exists(stage)
    recheck_works(capsys, stage)


@pytest.mark.parametrize("content", [b"", b"{}", b"not json", b"[]"])
def test_a_frozen_file_that_is_not_one_stops_prepare_with_2(capsys, stage, content):
    stage.grant_convert()
    good = stage.frozen.read_bytes()
    stage.frozen.write_bytes(content)
    code, _, _ = run_command(capsys, *stage.convert_args("prepare"))
    assert code == 2 and not staging_exists(stage)
    stage.frozen.write_bytes(good)
    recheck_works(capsys, stage)


def test_a_frozen_file_whose_plan_was_edited_stops_prepare_with_6(capsys, stage):
    stage.grant_convert()
    good = stage.frozen.read_bytes()
    record = json.loads(good)
    record["plan"]["goal"] += " Edited."
    stage.frozen.write_text(json.dumps(record))
    code, _, err = run_command(capsys, *stage.convert_args("prepare"))
    assert code == 6 and not staging_exists(stage)
    stage.frozen.write_bytes(good)
    recheck_works(capsys, stage)


def test_a_state_folder_inside_a_scanned_folder_stops_prepare_with_2(capsys, stage):
    stage.grant_convert()
    args = stage.convert_args("prepare")
    args[args.index("--state-dir") + 1] = str(stage.layout.personal / "state")
    code, _, err = run_command(capsys, *args)
    assert code == 2 and "scanned" in err


def test_a_staging_folder_that_exists_stops_prepare_with_2_and_keeps_the_approval(capsys, stage):
    stage.prepare()
    stage.grant_convert()
    code, _, err = run_command(capsys, *stage.convert_args("prepare"))
    assert code == 2 and "already" in err
    assert approvals_used(stage) == 0


# --- AT-0302-07: success


def test_prepare_makes_an_empty_private_staging_folder_and_uses_the_approval_once(capsys, stage):
    personal_before = snapshot(stage.layout.personal)
    original_before = stage.original_tree()
    data = prepared(capsys, stage)
    assert data["decision"] == {"allowed": True, "reason": None, "operation": "convert"}
    assert data["approval"] == {"required": True, "consumed": True}
    assert approvals_used(stage) == 1
    folder = stage.folder
    assert data["staging_dir"] == str(folder) and folder.is_dir()
    assert list(folder.iterdir()) == []
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert snapshot(stage.layout.personal) == personal_before
    assert stage.original_tree() == original_before
    assert str(folder).startswith(str(stage.layout.state / "staging"))


# --- AT-0302-08: the request to Claude


def test_the_request_lists_what_may_be_read_and_never_an_independent_case(capsys, stage):
    data = prepared(capsys, stage)
    record = stage.frozen_record()
    assert data["generation_inputs"] == record["frozen"]["generation_inputs"]
    text = json.dumps(data)
    for held in stage.document["held_out"]:
        assert held["id"] not in text
    for entry in data["generation_inputs"]:
        assert "independent" not in entry
    assert data["plan_hash"] == stage.digest and data["alias"] == stage.alias
    assert data["frozen_file"] == str(stage.frozen)
    assert data["cases_root"] == str(stage.cases)


def test_the_request_lists_the_files_to_write_and_gives_the_manifest(capsys, stage):
    data = prepared(capsys, stage)
    assert data["write"] == sorted(
        [
            "SKILL.md",
            "scripts/run.py",
            "input.schema.json",
            "output.schema.json",
            "result.schema.json",
            MANIFEST,
        ]  # fmt: skip
    )
    stage.install(manifest=False)
    expected = manifest_for(stage.document, stage.folder)
    assert data["manifest"] == expected


def test_the_request_says_how_to_treat_the_skill_and_what_to_do_next(capsys, stage):
    data = prepared(capsys, stage)
    text = " ".join(data["instructions"]).lower()
    for needle in ("data", "do not run", "only the files listed", "staging_dir", "convert check",
                   "convert seal", "do not approve"):  # fmt: skip
        assert needle in text, needle


def test_the_request_is_small_and_has_a_table_form(capsys, stage):
    stage.grant_convert()
    code, out, _ = run_command(capsys, *stage.convert_args("prepare"))
    assert code == 0 and len(out.encode()) <= 16 * 1024
    for needle in ("staging", stage.alias, "convert check", stage.digest):
        assert needle in out
    for held in stage.document["held_out"]:
        assert held["id"] not in out


# --- AT-0302-16 / 17: check


def test_check_passes_the_first_candidate_and_shows_the_difference_from_the_original(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    code, data, err = run_json(capsys, *stage.convert_args("check"))
    assert code == 0, (data, err)
    assert data["valid"] is True and data["problems"] == []
    assert data["executed"] is False and data["original_unchanged"] is True
    assert data["sealed"] is False and data["candidate_hash"].startswith("sha256:")
    names = {f["path"]: f for f in data["files"]}
    assert names["scripts/run.py"]["in_original"] is False
    assert names["SKILL.md"]["in_original"] is True
    assert data["limits"] and all(isinstance(x, str) for x in data["limits"])


def test_check_writes_nothing_and_the_original_is_not_touched(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    before_state = snapshot(stage.layout.state)
    before_original = stage.original_tree()
    before_personal = snapshot(stage.layout.personal)
    for _ in range(2):
        code, _, _ = run_command(capsys, *stage.convert_args("check", "--format", "json"))
        assert code == 0
    assert snapshot(stage.layout.state) == before_state
    assert stage.original_tree() == before_original
    assert snapshot(stage.layout.personal) == before_personal


def test_check_fails_with_4_and_lists_every_problem(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    write(stage.folder, "notes.txt", "x")
    write(stage.folder, "scripts/run.py", "import subprocess\n")
    code, data, _ = run_json(capsys, *stage.convert_args("check"))
    assert code == 4 and data["valid"] is False
    assert len(data["problems"]) >= 2
    assert data["executed"] is False


def test_check_on_a_missing_staging_folder_is_a_problem_not_a_crash(capsys, stage):
    code, data, err = run_json(capsys, *stage.convert_args("check"))
    assert code == 2 and "prepare" in err


def test_check_stops_with_6_when_the_frozen_plan_or_the_skill_changed(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    path = stage.cases / "csv-02-header-only" / "expected.json"
    good = path.read_bytes()
    path.write_bytes(good + b" ")
    code, _, _ = run_command(capsys, *stage.convert_args("check"))
    assert code == 6
    path.write_bytes(good)
    skill = stage.layout.personal / "csv-sales-summary" / "SKILL.md"
    text = skill.read_bytes()
    skill.write_bytes(text + b"x")
    code, out, _ = run_command(capsys, *stage.convert_args("check", "--format", "json"))
    assert code == 6
    skill.write_bytes(text)
    code, _, _ = run_command(capsys, *stage.convert_args("check"))
    assert code == 0


def test_check_does_not_need_or_use_an_approval(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    before = approvals.read(stage.layout.state).records
    code, _, _ = run_command(capsys, *stage.convert_args("check"))
    assert code == 0 and approvals.read(stage.layout.state).records == before


def test_check_for_another_skill_than_the_plans_is_2(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    args = stage.convert_args("check")
    args[2] = stage.layout.skill_id("project", "vendor-formatter")
    assert run_command(capsys, *args)[0] == 2


def test_a_candidate_full_of_findings_still_gives_a_small_answer(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    for index in range(40):
        write(stage.folder, f"extra{index}/x{'y' * 40}.txt", "z")
    code, out, _ = run_command(capsys, *stage.convert_args("check", "--format", "json"))
    assert code == 4 and len(out.encode()) <= 16 * 1024
    data = json.loads(out)
    assert data["problems_total"] >= 40 and len(data["problems"]) <= 100


def test_the_table_of_a_check_names_problems_without_raw_control_characters(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    write(stage.folder, "scripts/run.py", "import os\nos.system('ls')\n")
    code, out, _ = run_command(capsys, *stage.convert_args("check"))
    assert code == 4 and "call to" in out and "\x1b" not in out


# --- AT-0302-18: seal


def test_seal_writes_the_hash_and_check_then_says_sealed(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    code, data, err = run_json(capsys, *stage.convert_args("seal"))
    assert code == 0, (data, err)
    digest = data["candidate_hash"]
    assert json.loads(read(stage.folder, MANIFEST))["candidate_hash"] == digest
    assert data["sealed"] is True and data["changed"] is True and data["executed"] is False
    code, data, _ = run_json(capsys, *stage.convert_args("check"))
    assert code == 0 and data["sealed"] is True and data["candidate_hash"] == digest


def test_sealing_twice_is_harmless(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    run_command(capsys, *stage.convert_args("seal"))
    before = (stage.folder / MANIFEST).read_bytes()
    code, data, _ = run_json(capsys, *stage.convert_args("seal"))
    assert code == 0 and data["changed"] is False
    assert (stage.folder / MANIFEST).read_bytes() == before


def test_a_bad_candidate_is_not_sealed(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    write(stage.folder, "notes.txt", "x")
    before = (stage.folder / MANIFEST).read_bytes()
    code, data, _ = run_json(capsys, *stage.convert_args("seal"))
    assert code == 4 and data["sealed"] is False and data["changed"] is False
    assert (stage.folder / MANIFEST).read_bytes() == before


def test_a_change_after_the_seal_is_found_by_check(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    run_command(capsys, *stage.convert_args("seal"))
    path = stage.folder / "scripts" / "run.py"
    path.write_bytes(path.read_bytes() + b"\n# edited\n")
    code, data, _ = run_json(capsys, *stage.convert_args("check"))
    assert code == 4 and any("candidate_hash does not match" in p for p in data["problems"])


def test_seal_changes_only_the_manifest_in_the_staging_folder(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    before = snapshot(stage.folder)
    state_before = snapshot(stage.layout.state)
    run_command(capsys, *stage.convert_args("seal"))
    after = snapshot(stage.folder)
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert changed == {MANIFEST}
    state_after = snapshot(stage.layout.state)
    outside = {k for k in state_before.keys() | state_after.keys()
               if state_before.get(k) != state_after.get(k)}  # fmt: skip
    assert all(k.startswith("staging") for k in outside)


def test_seal_leaves_no_temporary_file_when_the_folder_cannot_be_written(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    stage.folder.chmod(0o500)
    try:
        code, _, err = run_command(capsys, *stage.convert_args("seal"))
        assert code != 0 and err
    finally:
        stage.folder.chmod(0o700)
    assert sorted(p.name for p in stage.folder.iterdir()) == sorted(
        ["SKILL.md", "scripts", "input.schema.json", "output.schema.json",
         "result.schema.json", MANIFEST]
    )  # fmt: skip


# --- AT-0302-19: the first candidate


def test_the_first_candidate_goes_through_prepare_check_and_seal(capsys, stage):
    prepared(capsys, stage)
    stage.install()
    frozen_before = plan.file_hash(stage.frozen)
    for command in ("check", "seal", "check"):
        code, data, err = run_json(capsys, *stage.convert_args(command))
        assert code == 0, (command, data, err)
    assert data["sealed"] is True and data["valid"] is True
    assert plan.file_hash(stage.frozen) == frozen_before  # the frozen file is only read
    assert staging.inspect(stage.folder, stage.frozen_record(), ["SKILL.md"])["problems"] == []
