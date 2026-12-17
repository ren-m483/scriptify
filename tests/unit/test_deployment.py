"""The judgement of applying and rolling back an alias skill (STEPs 04-03, 04-04). Pure."""

import hashlib
import re

import pytest

from scriptfy import deployment

H1 = "sha256:" + "1" * 64
H2 = "sha256:" + "2" * 64
NAME55 = "name-length-55-" + "x" * 40
NAME56 = "name-length-56-" + "x" * 41
SHAPE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*\Z")


# --- AT-0403-01: the alias rule


def test_the_fixtures_have_the_lengths_their_names_say():
    assert len(NAME55) == 55 and len(NAME56) == 56


def test_a_normal_name_gets_the_plain_suffix():
    assert deployment.safe_alias("csv-sales-summary") == "csv-sales-summary-scriptfy"


def test_a_name_of_55_characters_gives_an_alias_of_exactly_64_and_is_used_as_it_is():
    alias = deployment.safe_alias(NAME55)
    assert alias == NAME55 + "-scriptfy" and len(alias) == 64


def test_a_name_of_56_characters_is_shortened_to_at_most_64_with_a_hash_of_the_name():
    alias = deployment.safe_alias(NAME56)
    digest = hashlib.sha256(NAME56.encode()).hexdigest()[:8]
    assert len(alias) <= 64 and alias.endswith(f"-{digest}-scriptfy")
    assert alias.startswith("name-length-56-")
    assert SHAPE.match(alias)


@pytest.mark.parametrize("length", [1, 2, 20, 54, 55, 56, 57, 63, 64])
def test_every_name_length_gives_a_safe_alias(length):
    name = ("a" + "-b" * 40)[:length].rstrip("-") or "a"
    alias = deployment.safe_alias(name)
    assert len(alias) <= 64 and SHAPE.match(alias) and alias.endswith("-scriptfy")
    assert "--" not in alias


def test_the_alias_never_has_a_double_or_edge_hyphen_even_when_the_cut_falls_on_a_hyphen():
    name = "a" * 45 + "-" + "b" * 18  # the cut at 46 characters falls just after the hyphen
    alias = deployment.safe_alias(name)
    assert "--" not in alias and SHAPE.match(alias) and len(alias) <= 64


def test_the_same_name_always_gives_the_same_alias():
    assert deployment.safe_alias(NAME56) == deployment.safe_alias(NAME56)


def test_two_long_names_that_share_a_start_give_different_aliases():
    first, second = "a" * 56, "a" * 55 + "b"
    assert deployment.safe_alias(first) != deployment.safe_alias(second)


@pytest.mark.parametrize("bad", ["", "-a", "a-", "a--b", "A", "a_b", "a b", "a/b", "é", "x" * 65])
def test_a_name_that_is_not_a_skill_name_has_no_alias(bad):
    with pytest.raises(ValueError, match="name"):
        deployment.safe_alias(bad)


@pytest.mark.parametrize("bad", [None, 5, b"abc", ["a"]])
def test_a_name_that_is_not_text_has_no_alias(bad):
    with pytest.raises(ValueError, match="name"):
        deployment.safe_alias(bad)


def test_the_standard_alias_check_accepts_the_rule_s_value_only():
    assert (
        deployment.standard_alias_problem("csv-sales-summary-scriptfy", "csv-sales-summary") is None
    )
    problem = deployment.standard_alias_problem("my-own-alias", "csv-sales-summary")
    assert "csv-sales-summary-scriptfy" in problem  # the value of the rule is shown


def test_the_standard_alias_check_of_a_56_character_name_names_the_short_alias():
    problem = deployment.standard_alias_problem(NAME56 + "-scriptfy", NAME56)
    assert problem is not None and deployment.safe_alias(NAME56) in problem


@pytest.mark.parametrize("name", [None, "", "Bad Name", 7])
def test_the_standard_alias_check_without_a_usable_original_name_says_so(name):
    problem = deployment.standard_alias_problem("anything-scriptfy", name)
    assert problem is not None and "original" in problem


@pytest.mark.parametrize("alias", ["synced", "anthropic-skills", "scriptfy"])
def test_reserved_names_are_refused(alias):
    assert "reserved" in deployment.alias_problems(alias, "other")


def test_the_same_name_as_the_original_is_refused():
    assert "same_as_original" in deployment.alias_problems("a-scriptfy", "a-scriptfy")


@pytest.mark.parametrize("alias", ["", "A-scriptfy", "a--b-scriptfy", "x" * 60 + "-scriptfy"])
def test_a_badly_shaped_alias_is_refused(alias):
    assert "invalid_shape" in deployment.alias_problems(alias, "a")


def test_an_alias_without_the_derived_suffix_is_refused():
    assert "not_derived" in deployment.alias_problems("plain-name", "other")


def test_a_good_alias_has_no_problem():
    assert deployment.alias_problems("csv-sales-summary-scriptfy", "csv-sales-summary") == []


# --- AT-0403-04: restrictions of the original


@pytest.mark.parametrize("key", list(deployment.RESTRICTION_KEYS))
def test_every_behaviour_key_of_the_original_is_found(key):
    assert deployment.restriction_keys(["name", "description", key]) == [key]


def test_the_restriction_keys_are_the_claude_code_keys_of_adr_0001():
    assert set(deployment.RESTRICTION_KEYS) == {
        "allowed-tools", "disallowed-tools", "disable-model-invocation", "user-invocable",
        "hooks", "paths", "context", "agent", "model", "effort", "shell", "when_to_use",
        "argument-hint", "arguments", "background",
    }  # fmt: skip


def test_plain_keys_are_not_restrictions():
    assert deployment.restriction_keys(["name", "description", "license", "metadata"]) == []


def test_restrictions_are_listed_once_in_a_fixed_order():
    keys = ["paths", "hooks", "paths", "allowed-tools"]
    assert deployment.restriction_keys(keys) == ["allowed-tools", "hooks", "paths"]


# --- the binding hash and the root id


def test_the_root_id_is_short_stable_and_shows_no_path():
    one = deployment.root_id("/some/where/skills")
    assert re.fullmatch(r"root:[0-9a-f]{8}", one)
    assert one == deployment.root_id("/some/where/skills") != deployment.root_id("/some/other")
    assert "where" not in one


def test_the_binding_hash_changes_with_each_thing_it_binds():
    base = deployment.binding_hash(H1, "a-scriptfy", "root:00000000")
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", base)
    assert base == deployment.binding_hash(H1, "a-scriptfy", "root:00000000")
    assert base != deployment.binding_hash(H2, "a-scriptfy", "root:00000000")
    assert base != deployment.binding_hash(H1, "b-scriptfy", "root:00000000")
    assert base != deployment.binding_hash(H1, "a-scriptfy", "root:00000001")


def test_the_binding_hash_cannot_be_confused_by_moving_a_character_between_parts():
    assert deployment.binding_hash(H1, "ab", "c") != deployment.binding_hash(H1, "a", "bc")


# --- AT-0403-02: the target root

HOME = "/home/someone"
CTX = {
    "uid": 501,
    "homes": [HOME],
    "original_dirs": ["/data/skills/csv-sales-summary"],
    "scanned_dirs": ["/data/skills"],
    "state_dir": "/state/scriptfy",
}


def facts(path="/lab/test-root", **change):
    base = {
        "given": path, "resolved": path, "exists": True, "is_symlink": False, "is_dir": True,
        "uid": 501, "mode": 0o755,
    }  # fmt: skip
    return base | change


def test_a_plain_folder_of_the_user_is_a_fine_target():
    assert deployment.root_problem(facts(), CTX) is None


@pytest.mark.parametrize(
    "path",
    [
        f"{HOME}/.claude/skills",
        f"{HOME}/.claude",
        f"{HOME}/.claude/skills/deeper",
        "/work/project/.claude/skills",
        "/work/.claude",
        "/work/.CLAUDE/skills",
    ],
)
def test_the_real_skill_roots_are_closed(path):
    code, message = deployment.root_problem(facts(path), CTX)
    assert code == "real_root_closed" and "04-05" in message


def test_a_folder_that_resolves_into_a_real_root_is_closed_too():
    found = deployment.root_problem(facts("/lab/link", resolved=f"{HOME}/.claude/skills"), CTX)
    assert found[0] == "real_root_closed"


def test_the_synced_folder_is_closed():
    assert deployment.root_problem(facts(f"{HOME}/skills/synced"), CTX)[0] == "real_root_closed"


@pytest.mark.parametrize(
    "change",
    [
        {"exists": False, "is_dir": False, "uid": None, "mode": None},
        {"is_dir": False},
        {"is_symlink": True},
        {"uid": 0},
        {"uid": 502},
        {"mode": 0o777},
        {"mode": 0o775},
        {"mode": 0o757},
    ],
)
def test_a_target_that_is_not_a_safe_private_folder_is_refused(change):
    found = deployment.root_problem(facts(**change), CTX)
    assert found is not None and found[0] == "root_invalid"


@pytest.mark.parametrize(
    "path",
    [
        "/data/skills/csv-sales-summary",  # the original itself
        "/data/skills/csv-sales-summary/sub",  # inside the original
        "/data",  # outside it (contains it)
        "/data/skills",  # a folder that was scanned
        "/data/skills/other",  # inside a folder that was scanned
        "/state/scriptfy",  # the state folder
        "/state/scriptfy/plans",  # inside it
        "/state",  # contains it
    ],
)
def test_a_target_that_overlaps_the_original_a_scanned_folder_or_the_state_is_refused(path):
    found = deployment.root_problem(facts(path), CTX)
    assert found is not None and found[0] == "root_invalid"


def test_a_name_that_only_starts_like_another_folder_does_not_overlap_it():
    assert deployment.root_problem(facts("/data/skills-other"), CTX) is None
    assert deployment.root_problem(facts("/state/scriptfy2"), CTX) is None


def test_the_message_names_no_absolute_path():
    found = deployment.root_problem(facts("/data/skills"), CTX)
    assert "/data" not in found[1] and "/state" not in found[1]


# --- AT-0403-03: conflicts


def test_an_empty_root_has_no_conflict():
    assert deployment.conflict_problem([], "a-scriptfy", []) is None
    assert deployment.conflict_problem(["other", "files.txt"], "a-scriptfy", ["other"]) is None


@pytest.mark.parametrize("entry", ["a-scriptfy", "A-Scriptfy", "A-SCRIPTFY"])
def test_an_entry_with_the_alias_as_its_name_is_a_conflict_whatever_the_case(entry):
    code, message = deployment.conflict_problem([entry, "x"], "a-scriptfy", [])
    assert code == "conflict" and "never overwrites" in message


def test_a_scanned_skill_with_the_alias_as_its_name_is_a_name_conflict():
    code, _ = deployment.conflict_problem(["x"], "a-scriptfy", ["Other", "A-scriptfy"])
    assert code == "name_conflict"


def test_a_folder_conflict_is_said_before_a_name_conflict():
    code, _ = deployment.conflict_problem(["a-scriptfy"], "a-scriptfy", ["a-scriptfy"])
    assert code == "conflict"


def test_names_that_are_not_text_are_ignored_in_the_name_check():
    assert deployment.conflict_problem([], "a-scriptfy", [None, 5, "b"]) is None


# --- the candidate


def inspected(*, problems=0, sealed=True, digest=H1, notes=()):
    return {
        "problems_total": problems, "sealed": sealed, "candidate_hash": digest,
        "problems": list(notes),
    }  # fmt: skip


def test_a_sealed_candidate_that_is_the_one_recorded_is_ok():
    assert deployment.candidate_state(inspected(), {H1}) == "ok"


def test_a_sealed_candidate_with_nothing_recorded_yet_is_ok_here_and_stopped_later():
    assert deployment.candidate_state(inspected(), set()) == "ok"


def test_a_sealed_candidate_that_differs_from_the_recorded_one_is_changed():
    assert deployment.candidate_state(inspected(digest=H2), {H1}) == "changed"


def test_a_candidate_with_problems_or_not_sealed_is_not_ready():
    assert deployment.candidate_state(inspected(problems=2), set()) == "not_ready"
    assert deployment.candidate_state(inspected(sealed=False), set()) == "not_ready"
    assert deployment.candidate_state(inspected(sealed=False, digest=None), {H1}) == "not_ready"


def test_a_candidate_changed_after_it_was_sealed_is_changed_not_merely_not_ready():
    note = (
        "manifest: candidate_hash does not match the candidate (it was changed after it was sealed)"
    )
    state = deployment.candidate_state(inspected(problems=1, sealed=False, notes=[note]), {H1})
    assert state == "changed"


def test_a_candidate_with_problems_whose_hash_is_not_the_recorded_one_is_changed():
    assert deployment.candidate_state(inspected(problems=1, digest=H2), {H1}) == "changed"


# --- AT-0403-05: the gates, in a fixed order


def bench(verdict="pass", record_id="b" * 32):
    return {
        "record_id": record_id, "verdict": verdict, "hash": H2,
        "token_reduction_percent": "41.50", "time_reduction_percent": "12.00",
    }  # fmt: skip


def valid(record_id="a" * 32):
    return {"record_id": record_id, "verdict": "pass", "created_at": "2026-12-17T00:00:00Z"}


def good(**change):
    """Facts under which nothing stops the application."""
    base = {
        "candidate": "ok",
        "ledgers": {"validations": "ok", "benchmarks": "ok", "deployments": "absent"},
        "validation": valid(),
        "benchmark": bench(),
        "ready": True,
        "restrictions": [],
        "alias": {"plan": "csv-sales-summary-scriptfy", "original_name": "csv-sales-summary"},
        "root": None,
        "conflict": None,
        "interrupted": False,
        "stale": False,
        "state": "NOT_APPLIED",
        "candidate_hash": H1,
        "live_candidate": None,
    }  # fmt: skip
    return base | change


def stop(**change):
    return deployment.decide(good(**change))


def test_when_every_gate_is_open_nothing_stops_it():
    assert deployment.decide(good()) is None


@pytest.mark.parametrize(
    ("change", "code", "exit_code"),
    [
        ({"candidate": "not_ready"}, "candidate_not_ready", 4),
        ({"candidate": "changed"}, "candidate_changed", 6),
        ({"ledgers": {"validations": "tampered", "benchmarks": "ok", "deployments": "ok"}},
         "ledger_untrusted", 6),
        ({"ledgers": {"validations": "ok", "benchmarks": "invalid", "deployments": "ok"}},
         "ledger_untrusted", 6),
        ({"ledgers": {"validations": "ok", "benchmarks": "ok", "deployments": "unsafe"}},
         "ledger_untrusted", 6),
        ({"validation": None, "ready": False}, "not_validated", 4),
        ({"benchmark": None, "ready": False}, "not_benchmarked", 4),
        ({"benchmark": bench("hold"), "ready": False}, "benchmark_hold", 4),
        ({"benchmark": bench("unverified"), "ready": False}, "performance_unverified", 4),
        ({"ready": False}, "not_benchmarked", 4),
        ({"restrictions": ["disable-model-invocation"]}, "restrictions_not_carried", 4),
        ({"alias": {"plan": "other-scriptfy", "original_name": "csv-sales-summary"}},
         "alias_not_standard", 2),
        ({"alias": {"plan": "scriptfy", "original_name": "scriptfy"}}, "alias_invalid", 2),
        ({"root": ("real_root_closed", "closed")}, "real_root_closed", 8),
        ({"root": ("root_invalid", "no")}, "root_invalid", 2),
        ({"conflict": ("conflict", "exists")}, "conflict", 6),
        ({"conflict": ("name_conflict", "same name")}, "name_conflict", 6),
        ({"interrupted": True}, "interrupted", 6),
    ],
)  # fmt: skip
def test_each_gate_stops_with_its_code_and_exit_code(change, code, exit_code):
    found = stop(**change)
    assert found["code"] == code and found["exit"] == exit_code
    assert found["message"] and "/" not in found["message"].replace("`scriptfy convert", "")


def test_a_failed_candidate_is_said_before_anything_that_needs_an_approval_or_a_root():
    found = stop(
        candidate="not_ready", benchmark=bench("hold"), ready=False,
        root=("root_invalid", "x"), conflict=("conflict", "y"), interrupted=True,
    )  # fmt: skip
    assert found["code"] == "candidate_not_ready"


def test_untrusted_ledgers_are_said_before_a_missing_record():
    found = stop(
        ledgers={"validations": "tampered", "benchmarks": "ok", "deployments": "ok"},
        validation=None, ready=False,
    )  # fmt: skip
    assert found["code"] == "ledger_untrusted"


def test_a_missing_validation_is_said_before_a_missing_benchmark():
    found = stop(validation=None, benchmark=None, ready=False)
    assert found["code"] == "not_validated"


def test_a_held_candidate_is_said_before_a_restriction_an_alias_or_a_root_problem():
    found = stop(
        benchmark=bench("hold"), ready=False, restrictions=["hooks"],
        alias={"plan": "x", "original_name": "y"}, root=("root_invalid", "x"),
    )  # fmt: skip
    assert found["code"] == "benchmark_hold"


def test_restrictions_are_said_before_the_alias_the_root_and_a_conflict():
    found = stop(
        restrictions=["paths"], alias={"plan": "x", "original_name": "y"},
        root=("root_invalid", "x"), conflict=("conflict", "y"),
    )  # fmt: skip
    assert found["code"] == "restrictions_not_carried" and "paths" in found["message"]


def test_the_alias_is_said_before_the_root_the_root_before_a_conflict_a_conflict_before_a_journal():
    both = {"plan": "other-scriptfy", "original_name": "csv-sales-summary"}
    assert stop(alias=both, root=("root_invalid", "r"))["code"] == "alias_not_standard"
    assert stop(root=("root_invalid", "r"), conflict=("conflict", "c"))["code"] == "root_invalid"
    assert stop(conflict=("conflict", "c"), interrupted=True)["code"] == "conflict"


def test_a_pass_whose_validation_is_missing_is_still_not_ready():
    # The benchmark says pass but nothing validated it: READY is false, so it stops.
    assert stop(validation=None, ready=False)["code"] == "not_validated"


def test_the_alias_gate_says_what_is_wrong_with_the_plan_alias():
    found = stop(alias={"plan": "synced", "original_name": "synced"})
    assert found["code"] == "alias_invalid" and "reserved" in found["message"]


def test_every_stop_code_has_a_message_and_an_exit_code_in_the_table():
    for code, (exit_code, message) in deployment.STOPS.items():
        assert exit_code in (2, 3, 4, 5, 6, 7, 8) and message and code == code.lower()


def test_the_exit_codes_are_the_ones_of_design_section_15():
    assert (deployment.EXIT_INPUT, deployment.EXIT_REFUSED, deployment.EXIT_FAILED) == (2, 3, 4)
    assert (deployment.EXIT_STORE, deployment.EXIT_CHANGED) == (5, 6)
    assert (deployment.EXIT_RUN_FAILED, deployment.EXIT_UNSUPPORTED) == (7, 8)


# --- AT-0403-07: the preview


def files():
    return [
        {"path": "SKILL.md", "size": 300, "sha256": H1, "in_original": True},
        {"path": "scripts/run.py", "size": 4000, "sha256": H2, "in_original": False},
    ]


def body(**change):
    base = {
        "alias": "csv-sales-summary-scriptfy",
        "root": {"root_id": "root:0badcafe", "folder": "test-root"},
        "files": files(), "files_total": 2, "validation": valid(), "benchmark": bench(),
        "candidate_hash": H1, "binding": H2,
    }  # fmt: skip
    return deployment.preview_body(**(base | change))


def test_the_preview_says_what_would_be_put_where_without_a_path():
    view = body()
    assert view["alias"] == "csv-sales-summary-scriptfy"
    assert view["target"] == {"root_id": "root:0badcafe", "folder": "test-root"}
    assert [f["path"] for f in view["files"]] == ["SKILL.md", "scripts/run.py"]
    assert all(f["change"] == "new" for f in view["files"])
    assert view["files_total"] == 2 and view["candidate_hash"] == H1 and view["binding_hash"] == H2


def test_the_preview_names_the_permissions_the_derived_skill_needs():
    text = " ".join(body()["permissions"])
    assert "python3 scripts/run.py" in text and "this computer" in text
    assert "allowed-tools" in text and "none" in text


def test_the_preview_carries_the_test_results_and_the_measurements_of_the_records():
    view = body()
    assert view["tests"] == {"record_id": "a" * 32, "verdict": "pass", "at": "2026-12-17T00:00:00Z"}
    assert view["measurements"] == {
        "record_id": "b" * 32, "verdict": "pass",
        "token_reduction_percent": "41.50", "time_reduction_percent": "12.00",
    }  # fmt: skip


def test_the_preview_says_how_to_undo_it_honestly():
    text = body()["restore"]
    assert "original" in text and "04-04" in text


def test_the_preview_without_records_shows_none_not_made_up_values():
    view = body(validation=None, benchmark=None)
    assert view["tests"] is None and view["measurements"] is None


def test_a_long_file_list_is_cut_and_the_total_is_kept():
    many = [{"path": f"references/f{i:02}.md", "size": 1, "sha256": H1, "in_original": False}
            for i in range(30)]  # fmt: skip
    view = body(files=many, files_total=30)
    assert len(view["files"]) == deployment.FILES_SHOWN and view["files_total"] == 30


def test_a_conflict_is_found_whatever_the_case_of_either_side():
    assert deployment.conflict_problem(["abc-scriptfy"], "ABC-Scriptfy", [])[0] == "conflict"
    assert deployment.conflict_problem([], "ABC-Scriptfy", ["abc-scriptfy"])[0] == "name_conflict"


# --- STEP 04-04: what is in place (AT-0404-04)

LIVE = {
    "deployment_id": "d" * 32, "generation": 1, "previous_generation": None,
    "candidate_hash": H1, "artifact_hash": H1, "source_hash": H2, "plan_hash": H1,
}  # fmt: skip


def state_facts(**change):
    base = {
        "ledger": "ok", "unfinished": False, "live": None, "folder": "absent", "entry": False,
        "original_hash": H2,
    }  # fmt: skip
    return base | change


@pytest.mark.parametrize(
    ("change", "state"),
    [
        ({}, "NOT_APPLIED"),
        ({"ledger": "absent"}, "NOT_APPLIED"),
        ({"ledger": "invalid"}, "UNTRUSTED"),
        ({"ledger": "insecure"}, "UNTRUSTED"),
        ({"ledger": "rejected"}, "UNTRUSTED"),
        ({"entry": True}, "UNMANAGED"),
        ({"folder": "other", "entry": True}, "UNMANAGED"),
        ({"unfinished": True}, "INTERRUPTED"),
        ({"live": LIVE, "folder": "clean", "entry": True}, "DEPLOYED"),
        ({"live": LIVE, "folder": "edited", "entry": True}, "EDITED"),
        ({"live": LIVE, "folder": "other", "entry": True}, "EDITED"),
        ({"live": LIVE, "folder": "absent"}, "MISSING"),
    ],
)
def test_the_state_follows_the_ledger_and_the_folder(change, state):
    assert deployment.classify(state_facts(**change))["state"] == state


def test_an_untrusted_ledger_is_said_before_anything_else():
    found = deployment.classify(
        state_facts(ledger="invalid", unfinished=True, live=LIVE, folder="edited", entry=True)
    )
    assert found["state"] == "UNTRUSTED"


def test_an_unfinished_transaction_is_said_before_the_state_of_the_folder():
    found = deployment.classify(
        state_facts(unfinished=True, live=LIVE, folder="edited", entry=True)
    )
    assert found["state"] == "INTERRUPTED"
    assert deployment.classify(state_facts(unfinished=True, entry=True))["state"] == "INTERRUPTED"


def test_a_folder_that_is_there_without_a_generation_in_place_is_not_ours():
    assert deployment.classify(state_facts(folder="clean", entry=True))["state"] == "UNMANAGED"


def test_the_stale_flag_says_the_original_is_not_the_one_the_generation_was_made_from():
    fresh = deployment.classify(state_facts(live=LIVE, folder="clean", entry=True))
    assert fresh["stale"] is False
    changed = deployment.classify(
        state_facts(live=LIVE, folder="clean", entry=True, original_hash=H1)
    )
    assert changed["stale"] is True and changed["state"] == "DEPLOYED"
    gone = deployment.classify(
        state_facts(live=LIVE, folder="clean", entry=True, original_hash=None)
    )
    assert gone["stale"] is True


def test_the_stale_flag_is_said_beside_an_edited_or_missing_state_not_instead_of_it():
    for folder, state in (("edited", "EDITED"), ("absent", "MISSING")):
        found = deployment.classify(
            state_facts(live=LIVE, folder=folder, entry=folder != "absent", original_hash=H1)
        )
        assert found == {"state": state, "stale": True}


def test_without_a_generation_in_place_there_is_nothing_to_be_stale_about():
    assert deployment.classify(state_facts())["stale"] is None


def test_the_states_are_the_ones_of_the_table_in_the_spec():
    assert set(deployment.STATES) == {
        "UNTRUSTED", "INTERRUPTED", "UNMANAGED", "EDITED", "MISSING", "DEPLOYED", "NOT_APPLIED",
    }  # fmt: skip


# --- STEP 04-04: a plan made from an original that is not the one now is STALE (AT-0404-08)


def test_a_stale_original_stops_an_application_with_the_steps_to_take():
    found = stop(stale=True)
    assert found["code"] == "stale" and found["exit"] == 6
    assert "analyse" in found["message"] and "nothing was applied" in found["message"]


def test_stale_is_said_after_the_candidate_and_the_ledgers_and_before_the_rest():
    assert stop(stale=True, candidate="changed")["code"] == "candidate_changed"
    assert stop(stale=True, candidate="not_ready")["code"] == "candidate_not_ready"
    ledgers = {"validations": "tampered", "benchmarks": "ok", "deployments": "ok"}
    assert stop(stale=True, ledgers=ledgers)["code"] == "ledger_untrusted"
    assert stop(stale=True, validation=None, ready=False)["code"] == "stale"
    assert stop(stale=True, state="EDITED", interrupted=True)["code"] == "stale"


# --- STEP 04-04: the gates for an update (AT-0404-03)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"state": "EDITED"}, "edited"),
        ({"state": "MISSING"}, "missing"),
        ({"state": "DEPLOYED", "live_candidate": H1}, "already_applied"),
    ],
)
def test_an_update_stops_when_the_generation_in_place_is_not_clean_or_is_the_same(change, code):
    found = stop(**change)
    assert found["code"] == code and found["exit"] == 6 and "04-04" not in found["message"]


def test_a_different_candidate_over_a_clean_generation_is_an_update_and_nothing_stops_it():
    assert deployment.decide(good(state="DEPLOYED", live_candidate=H2)) is None


def test_the_edited_state_is_said_after_a_conflict_and_before_an_unfinished_transaction():
    assert stop(state="EDITED", conflict=("name_conflict", "n"))["code"] == "name_conflict"
    assert stop(state="EDITED", interrupted=True)["code"] == "edited"


def test_a_failed_candidate_is_still_said_before_the_state_of_what_is_in_place():
    found = stop(state="EDITED", candidate="changed")
    assert found["code"] == "candidate_changed"


def test_the_new_stops_have_the_exit_codes_of_the_spec_and_no_path_in_their_messages():
    expected = {
        "stale": 6, "edited": 6, "missing": 6, "already_applied": 6, "original_not_found": 2,
        "ambiguous_alias": 2, "nothing_to_roll_back": 6, "not_managed": 6, "archive_missing": 6,
        "edit_not_savable": 6, "recovery_unsafe": 6, "state_changed": 6, "archive_failed": 7,
        "quarantine_failed": 7,
    }  # fmt: skip
    for code, exit_code in expected.items():
        assert deployment.STOPS[code][0] == exit_code, code
        assert "/" not in deployment.STOPS[code][1], code


def test_the_interrupted_message_points_at_the_rollback_command():
    assert "scriptfy rollback" in deployment.STOPS["interrupted"][1]


def test_the_preview_says_how_to_undo_with_the_rollback_command():
    text = body()["restore"]
    assert "scriptfy rollback" in text and "original" in text


# --- STEP 04-04: what is in the folder, and what changed (AT-0404-07)

A = "sha256:" + "a" * 64
B = "sha256:" + "b" * 64
C = "sha256:" + "c" * 64


def test_a_folder_that_is_as_it_was_has_no_difference():
    found = deployment.listing_diff({"SKILL.md": A, "x/y.py": B}, {"x/y.py": B, "SKILL.md": A}, [])
    assert found == {"entries": [], "total": 0, "shown": 0}


def test_a_difference_says_modified_added_removed_and_unsupported_with_hashes_only():
    found = deployment.listing_diff(
        {"SKILL.md": A, "gone.md": B, "same.md": C},
        {"SKILL.md": B, "new.md": C, "same.md": C},
        ["link"],
    )
    assert found["entries"] == [
        {"path": "SKILL.md", "change": "modified", "expected_sha256": A, "found_sha256": B},
        {"path": "gone.md", "change": "removed", "expected_sha256": B, "found_sha256": None},
        {"path": "link", "change": "unsupported", "expected_sha256": None, "found_sha256": None},
        {"path": "new.md", "change": "added", "expected_sha256": None, "found_sha256": C},
    ]
    assert found["total"] == 4 and found["shown"] == 4
    by_path = {e["path"]: e["change"] for e in found["entries"]}
    assert by_path == {
        "SKILL.md": "modified",
        "gone.md": "removed",
        "link": "unsupported",
        "new.md": "added",
    }
    for entry in found["entries"]:
        assert set(entry) == {"path", "change", "expected_sha256", "found_sha256"}


def test_a_long_difference_is_cut_and_the_total_is_kept():
    found = deployment.listing_diff({}, {f"f{i:03}.md": A for i in range(40)}, [])
    assert found["total"] == 40 and found["shown"] == deployment.FILES_SHOWN
    assert len(found["entries"]) == deployment.FILES_SHOWN
    assert [e["path"] for e in found["entries"]] == sorted(e["path"] for e in found["entries"])


def test_the_state_hash_is_stable_and_depends_on_the_names_the_hashes_and_the_unsupported():
    first = deployment.state_hash({"a": A, "b": B}, [])
    assert first == deployment.state_hash({"b": B, "a": A}, [])
    assert first.startswith("sha256:") and len(first) == 71
    assert first != deployment.state_hash({"a": A, "b": C}, [])
    assert first != deployment.state_hash({"a": A, "c": B}, [])
    assert first != deployment.state_hash({"a": A, "b": B}, ["link"])
    assert deployment.state_hash({}, ["x"]) != deployment.state_hash({}, ["y"])


def test_the_name_of_a_quarantine_comes_from_the_state_it_keeps():
    one = deployment.quarantine_name(deployment.state_hash({"a": A}, []))
    two = deployment.quarantine_name(deployment.state_hash({"a": B}, []))
    assert re.fullmatch(r"edited-[0-9a-f]{16}", one) and one != two


# --- STEP 04-04: what a rollback approval is tied to (AT-0404-09)


def test_the_rollback_binding_changes_with_each_thing_it_is_tied_to():
    base = deployment.rollback_binding("rollback", "d" * 32, A, "root:0badcafe")
    assert base.startswith("sha256:") and len(base) == 71
    assert base == deployment.rollback_binding("rollback", "d" * 32, A, "root:0badcafe")
    assert base != deployment.rollback_binding("recover", "d" * 32, A, "root:0badcafe")
    assert base != deployment.rollback_binding("rollback", "e" * 32, A, "root:0badcafe")
    assert base != deployment.rollback_binding("rollback", "d" * 32, B, "root:0badcafe")
    assert base != deployment.rollback_binding("rollback", "d" * 32, A, "root:0badcaf1")


def test_the_rollback_binding_is_not_the_deploy_binding_of_the_same_values():
    assert deployment.rollback_binding("rollback", "d" * 32, A, "root:0badcafe") != (
        deployment.binding_hash(A, "alias-scriptfy", "root:0badcafe")
    )


def test_an_unknown_kind_of_rollback_binding_is_refused():
    with pytest.raises(ValueError, match="kind"):
        deployment.rollback_binding("delete", "d" * 32, A, "root:0badcafe")


# --- STEP 04-04: the gates for a rollback (AT-0404-05..07, 14, 15)


def undo_facts(**change):
    base = {
        "ledger": "ok", "original_found": True, "root": None, "ambiguous": False,
        "state": {"state": "DEPLOYED", "stale": False}, "live": LIVE, "archive_ok": True,
        "saveable": True, "recovery": None,
    }  # fmt: skip
    return base | change


def undo_stop(**change):
    return deployment.decide_rollback(undo_facts(**change))


def test_a_clean_generation_may_be_rolled_back_nothing_stops_it():
    assert deployment.decide_rollback(undo_facts()) is None


@pytest.mark.parametrize(
    ("change", "code", "exit_code"),
    [
        ({"ledger": "invalid"}, "ledger_untrusted", 6),
        ({"original_found": False}, "original_not_found", 2),
        ({"root": ("real_root_closed", "closed")}, "real_root_closed", 8),
        ({"root": ("root_invalid", "no")}, "root_invalid", 2),
        ({"ambiguous": True}, "ambiguous_alias", 2),
        ({"state": {"state": "NOT_APPLIED", "stale": None}, "live": None},
         "nothing_to_roll_back", 6),
        ({"state": {"state": "UNMANAGED", "stale": None}, "live": None}, "not_managed", 6),
        ({"archive_ok": False}, "archive_missing", 6),
        ({"state": {"state": "EDITED", "stale": False}, "saveable": False}, "edit_not_savable", 6),
    ],
)  # fmt: skip
def test_each_gate_of_a_rollback_stops_with_its_code_and_exit_code(change, code, exit_code):
    found = undo_stop(**change)
    assert found["code"] == code and found["exit"] == exit_code


def test_a_stale_generation_may_still_be_rolled_back():
    assert undo_stop(state={"state": "DEPLOYED", "stale": True}) is None


def test_an_edited_or_missing_generation_is_not_stopped_by_the_state_itself():
    assert undo_stop(state={"state": "EDITED", "stale": False}) is None
    assert undo_stop(state={"state": "MISSING", "stale": False}) is None


def test_an_edited_generation_that_cannot_be_compared_is_stopped_for_its_missing_archive():
    found = undo_stop(state={"state": "EDITED", "stale": False}, archive_ok=False)
    assert found["code"] == "archive_missing"


def test_the_gates_of_a_rollback_run_in_a_fixed_order():
    assert undo_stop(ledger="invalid", original_found=False)["code"] == "ledger_untrusted"
    assert undo_stop(original_found=False, root=("root_invalid", "x"))["code"] == (
        "original_not_found"
    )
    assert undo_stop(root=("real_root_closed", "x"), ambiguous=True)["code"] == "real_root_closed"
    assert undo_stop(ambiguous=True, state={"state": "NOT_APPLIED", "stale": None})["code"] == (
        "ambiguous_alias"
    )
    assert (
        undo_stop(state={"state": "NOT_APPLIED", "stale": None}, archive_ok=False)["code"]
        == "nothing_to_roll_back"
    )
    assert (
        undo_stop(archive_ok=False, state={"state": "EDITED", "stale": False}, saveable=False)[
            "code"
        ]
        == "archive_missing"
    )


def test_an_unfinished_transaction_is_recovered_not_rolled_back_when_the_disk_is_understood():
    safe = {"steps": ["remove_tmp"], "unsafe": None}
    assert undo_stop(state={"state": "INTERRUPTED", "stale": None}, recovery=safe) is None


def test_a_recovery_that_needs_a_stored_generation_that_is_not_there_is_stopped():
    needs = {"steps": ["restore_archive"], "unsafe": None}
    found = undo_stop(
        state={"state": "INTERRUPTED", "stale": None}, recovery=needs, archive_ok=False
    )
    assert found["code"] == "archive_missing"


def test_an_unfinished_transaction_with_an_unexpected_folder_is_not_touched():
    unsafe = {"steps": [], "unsafe": "unexpected_target"}
    found = undo_stop(state={"state": "INTERRUPTED", "stale": None}, recovery=unsafe)
    assert found["code"] == "recovery_unsafe" and found["exit"] == 6


# --- STEP 04-04: what a recovery does (AT-0404-10)


def recovery_facts(**change):
    base = {
        "action": "apply", "before": None, "after": H1, "untouched": True, "target": "absent",
        "target_is_new": False, "old": False, "tmp": False,
    }  # fmt: skip
    return base | change


def steps(**change):
    return deployment.plan_recovery(recovery_facts(**change))


def test_a_transaction_that_changed_nothing_needs_no_step():
    assert steps() == {"steps": [], "unsafe": None}
    assert steps(before=H2, target="dir", untouched=True) == {"steps": [], "unsafe": None}


def test_a_temporary_folder_is_always_taken_away():
    assert steps(tmp=True) == {"steps": ["remove_tmp"], "unsafe": None}
    assert steps(tmp=True, before=H2, target="dir")["steps"] == ["remove_tmp"]


def test_a_new_folder_in_place_of_nothing_is_taken_away_when_it_is_exactly_the_new_one():
    found = steps(target="dir", target_is_new=True, untouched=False)
    assert found == {"steps": ["remove_target"], "unsafe": None}


def test_a_claimed_but_empty_folder_is_taken_away_when_nothing_was_in_place():
    found = steps(target="empty", untouched=False)
    assert found == {"steps": ["rmdir_target"], "unsafe": None}


def test_an_empty_folder_where_something_was_in_place_is_not_understood():
    found = steps(target="empty", before=H2, untouched=False)
    assert found["unsafe"] == "unexpected_target"


def test_a_folder_that_is_neither_the_old_nor_the_new_is_not_touched():
    found = steps(target="dir", target_is_new=False, untouched=False)
    assert found["unsafe"] == "unexpected_target" and found["steps"] == []
    found = steps(target="dir", before=H2, target_is_new=False, untouched=False)
    assert found["unsafe"] == "unexpected_target"


def test_a_folder_that_was_moved_aside_is_put_back_when_the_target_is_absent():
    found = steps(old=True, before=H2, target="absent", untouched=False, tmp=True)
    assert found == {"steps": ["remove_tmp", "restore_old"], "unsafe": None}


def test_a_new_folder_over_a_moved_aside_one_is_taken_away_and_the_old_is_put_back():
    found = steps(old=True, before=H2, target="dir", target_is_new=True, untouched=False)
    assert found == {"steps": ["remove_target", "restore_old"], "unsafe": None}


def test_a_moved_aside_folder_with_an_unexpected_target_is_not_touched():
    found = steps(old=True, before=H2, target="dir", target_is_new=False, untouched=False)
    assert found["unsafe"] == "unexpected_target"


def test_a_rollback_that_took_the_folder_away_is_brought_back_from_the_stored_generation():
    found = steps(action="rollback", before=H2, after=None, target="absent", untouched=False)
    assert found == {"steps": ["restore_archive"], "unsafe": None}


def test_a_new_folder_without_the_old_one_is_replaced_from_the_stored_generation():
    found = steps(before=H2, target="dir", target_is_new=True, untouched=False)
    assert found == {"steps": ["remove_target", "restore_archive"], "unsafe": None}


def test_a_rollback_whose_target_is_untouched_needs_nothing_even_if_it_was_edited():
    found = steps(action="rollback", before=H2, after=None, target="dir", untouched=True)
    assert found == {"steps": [], "unsafe": None}


def test_the_plan_of_a_recovery_names_only_known_steps():
    known = {"remove_tmp", "remove_target", "rmdir_target", "restore_old", "restore_archive"}
    for facts in (
        {"tmp": True},
        {"target": "empty", "untouched": False},
        {"old": True, "before": H2, "target": "dir", "target_is_new": True, "untouched": False},
        {"before": H2, "target": "dir", "target_is_new": True, "untouched": False},
        {"action": "rollback", "before": H2, "after": None, "untouched": False},
    ):
        assert set(steps(**facts)["steps"]) <= known


# --- STEP 04-04: the preview of an update shows what changes in each file


def preview_of(files, **more):
    return deployment.preview_body(
        alias="a-scriptfy", root={"root_id": "root:abc", "folder": "skills"}, files=files,
        files_total=len(files), validation=None, benchmark=None, candidate_hash=H1, binding=H2,
        **more,
    )  # fmt: skip


def file(path, digest, size=3):
    return {"path": path, "size": size, "sha256": digest}


def test_a_first_application_says_every_file_is_new_and_replaces_nothing():
    view = preview_of([file("SKILL.md", H1)])
    assert [f["change"] for f in view["files"]] == ["new"]
    assert view["change"] == "new" and view["replaces_generation"] is None


def test_an_update_says_what_each_file_does_to_the_generation_in_place():
    view = preview_of(
        [file("SKILL.md", H1), file("scripts/run.py", H2), file("new.md", H1)],
        previous={"SKILL.md": H1, "scripts/run.py": H1, "gone.md": H2},
        replaces=3,
    )
    assert view["change"] == "update" and view["replaces_generation"] == 3
    assert [(f["path"], f["change"]) for f in view["files"]] == [
        ("SKILL.md", "unchanged"), ("scripts/run.py", "modified"), ("new.md", "new"),
        ("gone.md", "removed"),
    ]  # fmt: skip
    assert view["files"][-1]["size"] is None


def test_the_files_of_a_preview_are_cut_at_the_limit_even_with_removed_ones():
    many = [file(f"f{n:03}.md", H1) for n in range(deployment.FILES_SHOWN + 5)]
    view = preview_of(many, previous={"old.md": H2}, replaces=1)
    assert len(view["files"]) == deployment.FILES_SHOWN and view["files_total"] == len(many)
