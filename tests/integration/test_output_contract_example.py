"""AT-0302-02, 03: the first plan after ADR 0003, its schema, its spec and the ADR."""

import json

import pytest

from scriptfy import plan
from tests.conftest import REPO_ROOT
from tests.plan_helpers import CASES_SOURCE, example
from tests.schema_check import errors, load_schema

SUMMARY_KEYS = {"schema_version", "status", "summary", "artifacts", "warnings", "needs_ai"}


def summary(**change) -> dict:
    base = {
        "schema_version": 1,
        "status": "ok",
        "summary": "Summarized 6 rows into 3 regions",
        "artifacts": ["result.json"],
        "warnings": [],
        "needs_ai": False,
    }
    return base | change


def summary_schema() -> dict:
    return example()["contract"]["output"]["schema"]


def result_schema() -> dict:
    return example()["contract"]["output"]["result"]["schema"]


def test_the_summary_schema_requires_the_six_keys_of_the_design():
    schema = summary_schema()
    assert set(schema["required"]) == SUMMARY_KEYS
    assert set(schema["properties"]) == SUMMARY_KEYS
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize("status", ["ok", "error"])
def test_a_summary_of_either_status_fits(status):
    assert errors(summary(status=status), summary_schema()) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"needs_ai": True},
        {"status": "done"},
        {"schema_version": 2},
        {"artifacts": "result.json"},
        {"warnings": [1]},
        {"summary": 5},
        {"extra": 1},
    ],
)
def test_a_summary_that_breaks_the_design_does_not_fit(bad):
    assert errors(summary(**bad), summary_schema()) != []


@pytest.mark.parametrize("key", sorted(SUMMARY_KEYS))
def test_a_summary_missing_a_key_does_not_fit(key):
    document = summary()
    del document[key]
    assert errors(document, summary_schema()) != []


def test_every_expected_result_fits_the_result_schema():
    cases = json.loads((CASES_SOURCE / "cases.json").read_text())["cases"]
    assert len(cases) == 8
    for case in cases:  # the independent cases too: the contract may not be looser than they are
        expected = json.loads((CASES_SOURCE / case["expected"]).read_text())
        assert errors(expected, result_schema()) == [], case["id"]


def test_the_result_schema_refuses_results_that_break_the_spec():
    schema = result_schema()
    bad = [
        {"status": "ok"},
        {"status": "ok", "row_count": 1, "total_quantity": 1, "total_revenue": "1.5", "regions": []},  # noqa: E501
        {"status": "error", "error": {"code": "nope"}},
        {"status": "error"},
    ]  # fmt: skip
    for result in bad:
        assert errors(result, schema) != [], result


def test_the_summary_is_not_the_result_and_the_result_is_not_a_summary():
    case = json.loads((CASES_SOURCE / "csv-01-normal" / "expected.json").read_text())
    assert errors(case, summary_schema()) != []
    assert errors(summary(), result_schema()) != []


def test_the_plan_is_still_valid_and_complete(tmp_path):
    from tests.plan_helpers import copy_cases

    document = example()
    plan.validate(document)
    rows, gaps = plan.traceability(document)
    assert gaps == [] and len(rows) == 10
    assert plan.check_files(document, copy_cases(tmp_path)) == []


def test_the_error_contract_says_the_exit_code_is_not_zero():
    text = json.dumps(example()["contract"]["errors"])
    assert "exit" in text.lower() and "non-zero" in text.lower()


def test_the_plan_schema_file_requires_the_result():
    schema = load_schema(REPO_ROOT / "schemas" / "plan.schema.json")
    assert errors(example(), schema) == []
    document = example()
    del document["contract"]["output"]["result"]
    assert errors(document, schema) != []


def test_the_spec_and_the_adr_say_what_changed():
    adr = (REPO_ROOT / "docs" / "decisions" / "0003-output-envelope.md").read_text()
    for needle in ("9.2", "result", "plan_hash", "設計書に揃える"):
        assert needle in adr
    spec = (REPO_ROOT / "docs" / "specs" / "plan.md").read_text()
    for needle in ("result", "output_schema_hash", "needs_ai"):
        assert needle in spec
