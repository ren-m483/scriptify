"""AT-0301-16, 17, 20: the first plan (csv-sales-summary) and its schema.

The plan is checked against the frozen fixture cases (copied to a temporary folder). Each
expected result must fit the plan's own output schema, so the contract the candidate will be
held to is not looser than the cases.
"""

import json

import pytest

from scriptfy import plan
from tests.conftest import REPO_ROOT
from tests.fixturelib import FIXTURES_DIR
from tests.plan_helpers import CASES_SOURCE, EXAMPLE_PATH, example
from tests.schema_check import errors, load_schema
from tests.unit.test_fixture_expectations import summarize_sales

SPEC_PATH = FIXTURES_DIR / "home" / "dot-claude" / "skills" / "csv-sales-summary" / "SKILL.md"


def cases_index() -> dict:
    return json.loads((CASES_SOURCE / "cases.json").read_text())


# --- AT-0301-16: the first plan


def test_the_plan_names_the_five_and_three_cases_of_the_fixture():
    document = example()
    index = {c["id"]: c for c in cases_index()["cases"]}
    assert [c["id"] for c in document["cases"]] == [
        i for i, c in index.items() if not c["independent"]
    ]
    assert [c["id"] for c in document["held_out"]] == [
        i for i, c in index.items() if c["independent"]
    ]
    assert {c["category"] for c in document["cases"]} == {"normal", "abnormal", "boundary"}
    for case in document["cases"] + document["held_out"]:
        assert case["category"] == index[case["id"]]["category"]


def test_the_hashes_in_the_plan_are_the_hashes_of_the_fixture_files():
    document = example()
    index = {c["id"]: c for c in cases_index()["cases"]}
    for case in document["cases"] + document["held_out"]:
        entry = index[case["id"]]
        assert plan.file_hash(CASES_SOURCE / entry["input"]) == case["input_sha256"]
        assert plan.file_hash(CASES_SOURCE / entry["expected"]) == case["expected_sha256"]


def test_every_expected_result_fits_the_result_schema_of_the_plan():
    schema = example()["contract"]["output"]["result"]["schema"]
    for case in cases_index()["cases"]:
        expected = json.loads((CASES_SOURCE / case["expected"]).read_text())
        assert errors(expected, schema) == [], case["id"]


def test_the_result_schema_refuses_results_that_break_the_spec():
    schema = example()["contract"]["output"]["result"]["schema"]
    good = json.loads((CASES_SOURCE / "csv-01-normal" / "expected.json").read_text())
    for broken in (
        good | {"total_revenue": "525.7"},
        good | {"total_revenue": 525.75},
        good | {"status": "fine"},
        good | {"extra": 1},
        {k: v for k, v in good.items() if k != "regions"},
        {"status": "error", "error": {"code": "invalid_value", "row": 0, "column": "region",
                                       "value": ""}},
        {"status": "error", "error": {"code": "other"}},
    ):  # fmt: skip
        assert errors(broken, schema) != [], broken


def test_the_independent_reading_of_the_spec_gives_every_expected_result():
    index = cases_index()
    for case in index["cases"]:
        result = summarize_sales(CASES_SOURCE / case["input"])
        expected = json.loads((CASES_SOURCE / case["expected"]).read_text())
        assert result == expected, case["id"]


def test_the_requirements_follow_the_steps_of_the_skill():
    document = example()
    spec = SPEC_PATH.read_text()
    for requirement in document["requirements"]:
        locator = requirement["source_ref"]["locator"]
        word = locator.split()[0]
        assert f"## {word}" in spec, locator
    step_numbers = {
        int(r["source_ref"]["locator"].split()[1])
        for r in document["requirements"]
        if r["source_ref"]["locator"].startswith("Steps ")
    }
    assert step_numbers == {1, 2, 3, 4, 5}  # every step of SKILL.md is a requirement


def test_the_critical_requirements_are_all_covered_without_gaps():
    document = plan.parse(EXAMPLE_PATH.read_bytes())
    table, gaps = plan.traceability(document)
    assert gaps == []
    assert all(row["cases"] or row["checks"] for row in table if row["critical"])
    assert len([row for row in table if row["critical"]]) >= 8


# --- AT-0301-17: the contract


def test_the_contract_repeats_what_the_skill_says():
    contract = example()["contract"]
    assert [e["code"] for e in contract["errors"]] == ["missing_column", "invalid_value"]
    assert contract["errors"][0]["fields"] == ["columns"]
    assert contract["errors"][1]["fields"] == ["row", "column", "value"]
    # ADR 0003: the one thing it writes is the result file, in the output folder it is given
    assert len(contract["side_effects"]) == 1 and "result file" in contract["side_effects"][0]
    assert contract["allowed_domains"] == []
    assert len(contract["allowed_paths"]["write"]) == 1
    assert "result file" in contract["allowed_paths"]["write"][0]
    assert contract["dependencies"] == {"runtime": "python_standard_library", "packages": []}
    assert contract["remaining_ai_judgment"] == []
    assert contract["input"]["schema"]["required"] == ["csv_path"]
    skill = SPEC_PATH.read_text()
    for code in ("missing_column", "invalid_value"):
        assert code in skill


def test_the_spec_gaps_name_what_the_skill_does_not_decide():
    gaps = example()["spec_gaps"]
    assert len(gaps) >= 3
    topics = " ".join(g["topic"].lower() for g in gaps)
    for word in ("empty", "utf-8", "twice"):
        assert word in topics
    for gap in gaps:
        assert "not" in gap["handling"].lower() or "limit" in gap["handling"].lower()


def test_the_first_plan_is_a_hypothesis_not_a_result():
    document = example()
    assert document["efficiency_hypothesis"]["status"] == "unverified"
    assert document["original_execution"]["executed"] is False
    assert document["original_execution"]["area"] == "test_area_only"
    assert "03-01" not in json.dumps(document["checks"])  # later steps are named, not this one
    assert document["deploy"]["original_changed"] is False


# --- AT-0301-20: schema and documents


def test_the_example_fits_the_plan_schema():
    schema = load_schema(REPO_ROOT / "schemas" / "plan.schema.json")
    assert errors(example(), schema, schema) == []


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.pop("goal"),
        lambda d: d.update(extra=1),
        lambda d: d["held_out"][0].update(purpose="leaks"),
        lambda d: d["original_execution"].update(executed=True),
        lambda d: d["original_execution"].update(area="anywhere"),
        lambda d: d["efficiency_hypothesis"].update(status="verified"),
        lambda d: d["cases"][0].update(input_sha256="sha256:xyz"),
        lambda d: d["requirements"][0].update(id="X1"),
        lambda d: d["cases"].clear(),
    ],
)
def test_the_plan_schema_refuses_what_the_checker_refuses(change):
    document = example()
    change(document)
    schema = load_schema(REPO_ROOT / "schemas" / "plan.schema.json")
    assert errors(document, schema, schema) != []


def test_the_spec_and_the_development_notes_describe_plan():
    spec = (REPO_ROOT / "docs" / "specs" / "plan.md").read_text()
    for needle in ("plan check", "plan freeze", "plan verify", "approve", "--plan", "plan_hash"):
        assert needle in spec
    assert "plan" in (REPO_ROOT / "docs" / "development.md").read_text()
