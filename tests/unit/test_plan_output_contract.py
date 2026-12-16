"""AT-0302-01: the output contract of a plan (ADR 0003).

``contract.output`` has the schema of the summary on standard output and a ``result`` that names
the file holding the result in the original skill's shape. Each part is checked and each part
counts in the hash that fixes how a candidate is judged.
"""

import json

import pytest

from scriptfy import plan
from tests.plan_helpers import example


def raw(document) -> bytes:
    return json.dumps(document, ensure_ascii=False).encode("utf-8")


def rejects(document, needle: str) -> None:
    with pytest.raises(plan.PlanError, match=needle):
        plan.parse(raw(document))


def output(document=None) -> dict:
    return (document or example())["contract"]["output"]


def test_the_plan_names_the_summary_and_the_result_file():
    out = output()
    assert set(out) == {"format", "description", "schema", "result"}
    assert set(out["result"]) == {"path", "description", "schema"}
    assert out["result"]["path"] == "result.json"


def test_a_plan_without_a_result_is_refused():
    document = example()
    del document["contract"]["output"]["result"]
    rejects(document, "contract.output")


@pytest.mark.parametrize("key", ["path", "description", "schema"])
def test_a_result_missing_a_part_is_refused(key):
    document = example()
    del document["contract"]["output"]["result"][key]
    rejects(document, "contract.output.result")


def test_a_result_with_an_unknown_key_is_refused():
    document = example()
    document["contract"]["output"]["result"]["mode"] = "x"
    rejects(document, "contract.output.result")


@pytest.mark.parametrize(
    "path",
    ["", "a/b.json", "../result.json", "/etc/passwd", ".hidden", "..", "a\\b", "r\x00.json",
     "x" * 65, "result.json ", " result.json", "résultat.json", "a:b.json"],
)  # fmt: skip
def test_a_result_path_must_be_one_safe_file_name(path):
    document = example()
    document["contract"]["output"]["result"]["path"] = path
    rejects(document, "contract.output.result.path")


@pytest.mark.parametrize("path", ["result.json", "summary-2.json", "out_1.json"])
def test_ordinary_file_names_are_accepted(path):
    document = example()
    document["contract"]["output"]["result"]["path"] = path
    assert plan.parse(raw(document))["contract"]["output"]["result"]["path"] == path


@pytest.mark.parametrize("value", [None, 3, [], "text"])
def test_a_result_schema_must_be_an_object(value):
    document = example()
    document["contract"]["output"]["result"]["schema"] = value
    rejects(document, "contract.output.result.schema")


def test_a_result_schema_is_walked_like_the_other_schemas():
    document = example()
    document["contract"]["output"]["result"]["schema"] = {"type": "object", "x": "o\x1bk"}
    rejects(document, "contract.output.result.schema")


def test_a_result_description_must_be_text():
    document = example()
    document["contract"]["output"]["result"]["description"] = ""
    rejects(document, "contract.output.result.description")


@pytest.mark.parametrize(
    "change",
    [
        lambda out: out["schema"]["properties"].update(extra={"type": "string"}),
        lambda out: out["result"]["schema"]["oneOf"][0]["required"].append("row_count"),
        lambda out: out["result"].update(path="result2.json"),
    ],
    ids=["summary schema", "result schema", "result path"],
)
def test_each_part_of_the_output_changes_the_evaluation_hash(change):
    before = plan.evaluation(example())["output_schema_hash"]
    document = example()
    change(document["contract"]["output"])
    assert plan.evaluation(document)["output_schema_hash"] != before


def test_the_description_of_the_result_is_not_part_of_the_hash():
    before = plan.evaluation(example())["output_schema_hash"]
    document = example()
    document["contract"]["output"]["result"]["description"] += " More words."
    assert plan.evaluation(document)["output_schema_hash"] == before


def test_the_plan_hash_changes_when_the_result_changes():
    before = plan.plan_hash(example())
    document = example()
    document["contract"]["output"]["result"]["path"] = "other.json"
    assert plan.plan_hash(document) != before
