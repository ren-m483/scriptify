"""AT-0301-01..08: the plan document, its shape, its numbers, its traceability and its hash.

The plan is data: it is parsed and checked, never run. The examples are the first real plan
(``docs/examples/plan/csv-sales-summary.json``) with one thing changed at a time.
"""

import copy
import json

import pytest

from scriptfy import plan
from tests.plan_helpers import example


def raw(document) -> bytes:
    return json.dumps(document, ensure_ascii=False).encode("utf-8")


def rejects(document, needle: str) -> None:
    with pytest.raises(plan.PlanError, match=needle):
        plan.parse(raw(document))


def edited(*steps):
    """The example with each ``(path, value)`` set; a path is a list of keys and indexes."""
    document = example()
    for path, value in steps:
        target = document
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
    return document


# --- AT-0301-01: reading the document


def test_the_first_plan_is_accepted():
    document = plan.parse(raw(example()))
    assert document["source"]["spec_files"] == ["SKILL.md"]
    assert len(document["cases"]) == 5 and len(document["held_out"]) == 3


@pytest.mark.parametrize(
    ("data", "needle"),
    [
        (b" " * (plan.MAX_BYTES + 1), "256 KiB"),
        (b"\xff\xfe{}", "UTF-8"),
        (b'{"a": 1, "a": 2}', "duplicate key"),
        (b'{"schema_version": NaN}', "not valid JSON|finite|number"),
        (b"not json", "not valid JSON"),
        (b"[]", "object"),
        (b'"text"', "object"),
        (b"", "not valid JSON"),
    ],
)
def test_a_document_that_cannot_be_read_is_refused(data, needle):
    with pytest.raises(plan.PlanError, match=needle):
        plan.parse(data)


def test_a_deeply_nested_document_is_refused_not_a_crash():
    deep = b"[" * 5000 + b"]" * 5000
    with pytest.raises(plan.PlanError):
        plan.parse(deep)


@pytest.mark.parametrize("char", ["‮", "\x1b", "​", "\x00", "\n"])
def test_control_and_format_characters_are_refused_in_any_text(char):
    rejects(edited((["goal"], f"Summarize{char}it")), "control or format character")
    rejects(
        edited((["requirements", 0, "statement"], f"x{char}y")), "requirements\\[0\\].statement"
    )


def test_a_control_character_inside_a_schema_text_is_refused():
    document = edited()
    document["contract"]["output"]["result"]["schema"]["oneOf"][0]["properties"]["status"][
        "const"
    ] = "o\x1bk"
    rejects(document, "control or format character")


# --- AT-0301-02: the sections


@pytest.mark.parametrize("key", plan.TOP_KEYS)
def test_a_missing_section_is_named(key):
    document = example()
    del document[key]
    rejects(document, f"missing key '{key}'")


@pytest.mark.parametrize("key", plan.CONTRACT_KEYS)
def test_a_missing_contract_part_is_named(key):
    document = example()
    del document["contract"][key]
    rejects(document, f"contract.*missing key '{key}'")


@pytest.mark.parametrize(
    "path",
    [
        ["extra"],
        ["source", "extra"],
        ["requirements", 0, "extra"],
        ["contract", "extra"],
        ["contract", "errors", 0, "extra"],
        ["spec_gaps", 0, "extra"],
        ["comparison", "extra"],
        ["cases", 0, "extra"],
        ["checks", 0, "extra"],
        ["efficiency_hypothesis", "extra"],
        ["original_execution", "extra"],
        ["deploy", "extra"],
        ["rollback", "extra"],
    ],
)
def test_an_unknown_key_is_refused_everywhere(path):
    document = example()
    target = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = 1
    rejects(document, "unexpected key 'extra'")


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (["schema_version"], 2),
        (["goal"], 7),
        (["goal"], ""),
        (["requirements"], {}),
        (["contract", "side_effects"], "none"),
        (["contract", "data_classification"], "secret-ish"),
        (["contract", "input", "schema"], []),
        (["contract", "output", "format"], "yaml"),
        (["contract", "dependencies", "packages"], "none"),
        (["comparison", "method"], "close_enough"),
        (["comparison", "numeric_tolerance"], -1),
        (["comparison", "numeric_tolerance"], "0"),
        (["comparison", "numeric_tolerance"], True),
        (["approvals_needed"], ["plan", "launch"]),
        (["approvals_needed"], []),
        (["source", "source_hash"], "sha256:short"),
        (["source", "skill_id"], ""),
        (["source", "spec_files"], ["../outside.md"]),
        (["source", "spec_files"], ["/etc/passwd"]),
        (["planner", "kind"], "oracle"),
    ],
)
def test_a_value_of_the_wrong_kind_is_refused(path, value):
    document = example()
    target = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(plan.PlanError):
        plan.parse(raw(document))


# --- AT-0301-03: requirements


def test_requirement_ids_must_be_unique_and_well_formed():
    document = example()
    document["requirements"][1]["id"] = "R01"
    rejects(document, "duplicate")
    for bad in ("r01", "R1", "R001", "REQ-01", ""):
        rejects(edited((["requirements", 0, "id"], bad)), "requirements\\[0\\].id")


@pytest.mark.parametrize(
    ("field", "value"),
    [("kind", "wish"), ("critical", "yes"), ("critical", 1), ("title", ""), ("statement", "")],
)
def test_a_requirement_field_is_checked(field, value):
    rejects(edited((["requirements", 0, field], value)), f"requirements\\[0\\].{field}")


def test_a_requirement_must_point_at_a_spec_file_the_plan_lists():
    rejects(
        edited((["requirements", 0, "source_ref", "file"], "OTHER.md")),
        "requirements\\[0\\].source_ref.file",
    )


def test_there_must_be_a_critical_requirement():
    document = example()
    for requirement in document["requirements"]:
        requirement["critical"] = False
    rejects(document, "at least one critical requirement")


# --- AT-0301-04: the cases


def test_four_cases_are_too_few():
    document = example()
    document["cases"] = document["cases"][:4]
    rejects(document, "cases.*5")


def test_every_category_must_be_present():
    for category in ("normal", "abnormal", "boundary"):
        document = example()
        for case in document["cases"]:
            if case["category"] == category:
                case["category"] = "normal" if category != "normal" else "abnormal"
        rejects(document, f"no {category} case")


def test_one_held_out_case_is_too_few():
    document = example()
    document["held_out"] = document["held_out"][:1]
    rejects(document, "held_out.*2")


def test_exactly_five_cases_and_two_held_out_cases_are_enough():
    document = example()
    document["held_out"] = document["held_out"][:2]
    assert plan.parse(raw(document))["held_out"][1]["id"]


def test_case_ids_are_unique_including_across_the_two_lists():
    document = example()
    document["cases"][1]["id"] = document["cases"][0]["id"]
    rejects(document, "duplicate")
    document = example()
    document["held_out"][0]["id"] = document["cases"][0]["id"]
    rejects(document, "duplicate")


@pytest.mark.parametrize("bad", ["sha256:ABC", "abc", "sha256:" + "g" * 64, None, 5])
def test_case_hashes_must_be_sha256(bad):
    rejects(edited((["cases", 0, "input_sha256"], bad)), "cases\\[0\\].input_sha256")
    rejects(edited((["held_out", 0, "expected_sha256"], bad)), "held_out\\[0\\].expected_sha256")


# --- AT-0301-06: nothing about an independent case but its label and hashes


@pytest.mark.parametrize("key", ["purpose", "input", "expected", "path", "file", "content", "note"])
def test_a_held_out_case_carries_only_five_keys(key):
    document = example()
    document["held_out"][0][key] = "anything"
    rejects(document, f"held_out\\[0\\].*{key}")


def test_a_generation_case_must_state_a_purpose_and_a_held_out_case_must_not():
    document = example()
    del document["cases"][0]["purpose"]
    rejects(document, "missing key 'purpose'")


# --- AT-0301-07: the original skill and the hypothesis


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (["original_execution", "area"], "anywhere"),
        (["original_execution", "area"], "home"),
        (["original_execution", "requires_user_approval"], False),
        (["original_execution", "requires_user_approval"], "true"),
        (["original_execution", "executed"], True),
        (["original_execution", "procedure"], []),
        (["original_execution", "procedure"], [""]),
        (["efficiency_hypothesis", "status"], "confirmed"),
        (["efficiency_hypothesis", "status"], "verified"),
    ],
)
def test_the_original_skill_runs_only_in_a_test_area_with_approval_and_not_yet(path, value):
    document = example()
    target = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(plan.PlanError):
        plan.parse(raw(document))


# --- AT-0301-05: traceability


def gaps_of(document) -> list[str]:
    return plan.traceability(plan.parse(raw(document)))[1]


def test_the_first_plan_has_no_gap_and_a_full_table():
    document = plan.parse(raw(example()))
    table, gaps = plan.traceability(document)
    assert gaps == []
    rows = {row["id"]: row for row in table}
    assert set(rows) == {r["id"] for r in document["requirements"]}
    assert rows["R01"]["cases"] == ["csv-01-normal", "csv-04-missing-column"]
    assert rows["R10"]["cases"] == [] and rows["R10"]["checks"] == ["K01", "K02"]
    assert rows["R03"]["held_out"] == 2  # a count only: the labels of held-out cases are not listed
    assert all("held_out_ids" not in row for row in table)


def test_a_critical_behavior_requirement_with_no_case_is_a_gap():
    document = example()
    for case in document["cases"] + document["held_out"]:
        case["requirement_ids"] = [r for r in case["requirement_ids"] if r != "R04"]
    gaps = gaps_of(document)
    assert any("R04" in gap for gap in gaps)


def test_a_requirement_seen_only_by_held_out_cases_is_still_a_gap():
    document = example()
    for case in document["cases"]:
        case["requirement_ids"] = [r for r in case["requirement_ids"] if r != "R04"]
    assert any("R04" in gap for gap in gaps_of(document))


def test_a_critical_safety_requirement_with_no_check_is_a_gap():
    document = example()
    document["checks"] = []
    assert any("R10" in gap for gap in gaps_of(document))


def test_a_case_cannot_stand_in_for_a_safety_check():
    document = example()
    document["checks"] = []
    document["cases"][0]["requirement_ids"].append("R10")
    assert any("R10" in gap for gap in gaps_of(document))


def test_a_non_critical_requirement_may_have_no_test():
    document = example()
    document["requirements"][7]["critical"] = False  # R08
    for case in document["cases"] + document["held_out"]:
        case["requirement_ids"] = [r for r in case["requirement_ids"] if r != "R08"]
    assert gaps_of(document) == []


def test_a_test_naming_an_unknown_requirement_is_a_gap():
    document = example()
    document["cases"][0]["requirement_ids"].append("R77")
    document["checks"][0]["requirement_ids"].append("R78")
    gaps = gaps_of(document)
    assert any("R77" in gap for gap in gaps) and any("R78" in gap for gap in gaps)


def test_a_case_with_no_requirement_is_a_gap_and_so_is_a_check():
    document = example()
    document["cases"][2]["requirement_ids"] = []
    document["held_out"][0]["requirement_ids"] = []
    document["checks"][1]["requirement_ids"] = []
    gaps = gaps_of(document)
    assert any(document["cases"][2]["id"] in gap for gap in gaps)
    assert any(document["held_out"][0]["id"] in gap for gap in gaps)
    assert any("K02" in gap for gap in gaps)


def test_every_gap_is_listed_not_only_the_first():
    document = example()
    document["checks"] = []
    for case in document["cases"] + document["held_out"]:
        case["requirement_ids"] = [r for r in case["requirement_ids"] if r not in ("R04", "R05")]
    gaps = gaps_of(document)
    assert sum(any(r in gap for gap in gaps) for r in ("R04", "R05", "R10")) == 3


# --- AT-0301-08: the plan hash


def test_the_plan_hash_has_the_right_form_and_is_stable():
    document = plan.parse(raw(example()))
    first = plan.plan_hash(document)
    assert first.startswith("sha256:") and len(first) == 71
    assert plan.plan_hash(copy.deepcopy(document)) == first


def test_the_plan_hash_ignores_key_order_and_spacing():
    document = plan.parse(raw(example()))
    spaced = json.dumps(example(), indent=4, sort_keys=True, ensure_ascii=True).encode()
    assert plan.plan_hash(plan.parse(spaced)) == plan.plan_hash(document)
    reversed_keys = json.dumps(dict(reversed(list(example().items())))).encode()
    assert plan.plan_hash(plan.parse(reversed_keys)) == plan.plan_hash(document)


@pytest.mark.parametrize(
    "path",
    [
        ["goal"],
        ["source", "source_hash"],
        ["planner", "label"],
        ["requirements", 3, "statement"],
        ["requirements", 3, "critical"],
        ["contract", "input", "schema", "required"],
        ["contract", "output", "schema", "required"],
        ["contract", "output", "result", "schema", "oneOf", 0, "required"],
        ["contract", "output", "result", "path"],
        ["contract", "errors", 0, "when"],
        ["contract", "allowed_paths", "read"],
        ["contract", "dependencies", "runtime"],
        ["spec_gaps", 0, "handling"],
        ["comparison", "rationale"],
        ["comparison", "ordered_arrays"],
        ["cases", 0, "input_sha256"],
        ["cases", 4, "expected_sha256"],
        ["held_out", 0, "expected_sha256"],
        ["held_out", 2, "requirement_ids"],
        ["checks", 0, "statement"],
        ["efficiency_hypothesis", "threshold"],
        ["original_execution", "procedure"],
        ["deploy", "alias"],
        ["rollback", "method"],
        ["approvals_needed"],
    ],
)
def test_changing_any_part_changes_the_plan_hash(path):
    original = plan.parse(raw(example()))
    changed = copy.deepcopy(original)
    target = changed
    for key in path[:-1]:
        target = target[key]
    old = target[path[-1]]
    if isinstance(old, bool):
        target[path[-1]] = not old
    elif isinstance(old, list):
        target[path[-1]] = [*old, old[0]] if old and isinstance(old[0], str) else old[::-1][:-1]
    elif isinstance(old, str) and old.startswith("sha256:"):
        target[path[-1]] = "sha256:" + "0" * 64
    elif isinstance(old, str):
        target[path[-1]] = old + " (changed)"
    assert plan.plan_hash(changed) != plan.plan_hash(original)
