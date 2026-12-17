"""AT-0406-01..03: the inline-result plan and candidate (STEP 04-06, ADR 0010 proposal 5-B).

Nothing here runs the candidate (the container tests are in
``tests/integration/test_candidate_inline_docker.py``).
"""

import importlib.util
import json
import re

import pytest

from scriptfy import cli, staging
from tests.inline_helpers import (
    CANDIDATE,
    FIRST_CANDIDATE,
    MAKER,
    PLAN,
    STEP5,
    InlineStage,
)
from tests.plan_helpers import EXAMPLE_PATH


@pytest.fixture
def stage(tmp_path) -> InlineStage:
    return InlineStage(tmp_path)


def plan_of(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# --- the plan


def test_the_plan_passes_the_check(stage, capsys):
    code = cli.main([*stage.check_args(), "--format", "json"])
    body = json.loads(capsys.readouterr().out)
    assert code == 0 and body["valid"] is True and body["errors"] == [], body
    assert body["counts"]["cases"] == 5 and body["counts"]["held_out"] == 2


def test_only_the_stdout_schema_and_the_texts_differ_from_the_plan_of_step_04_05():
    new = plan_of(PLAN)
    old = plan_of(STEP5 / "plan" / "csv-sales-summary-large.json")
    for key in ("cases", "held_out", "comparison", "checks", "spec_gaps", "source"):
        assert new[key] == old[key], key
    assert [r["id"] for r in new["requirements"]] == [r["id"] for r in old["requirements"]]
    changed = [
        n["id"] for n, o in zip(new["requirements"], old["requirements"], strict=True) if n != o
    ]
    assert changed == [
        "R06"
    ]  # the one requirement that said standard output holds only the summary
    assert new["contract"]["input"] == old["contract"]["input"]
    assert new["contract"]["output"]["result"] == old["contract"]["output"]["result"]
    assert new["contract"]["output"]["schema"] != old["contract"]["output"]["schema"]
    assert new["deploy"]["alias"] == old["deploy"]["alias"]


def test_the_stdout_schema_is_the_six_keys_plus_an_optional_result_with_the_result_schema():
    output = plan_of(PLAN)["contract"]["output"]
    schema = output["schema"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == [
        "schema_version", "status", "summary", "artifacts", "warnings", "needs_ai"
    ]  # fmt: skip
    assert set(schema["properties"]) == {*schema["required"], "result"}
    assert schema["properties"]["result"] == output["result"]["schema"]


def test_the_threshold_and_the_metric_of_the_hypothesis_are_not_changed():
    first = plan_of(EXAMPLE_PATH)["efficiency_hypothesis"]
    new = plan_of(PLAN)["efficiency_hypothesis"]
    assert new["threshold"] == first["threshold"] and new["metric"] == first["metric"]
    assert new["status"] == "unverified" and new["measured_in"] == "STEP 04-06 (not yet measured)"


def test_the_hypothesis_admits_the_hold_and_names_the_adr_and_the_estimate_status():
    text = plan_of(PLAN)["efficiency_hypothesis"]["statement"]
    for word in ("8.84", "ADR 0010", "HOLD", "estimate", "3 turns"):
        assert word in text, word


def test_the_plan_can_be_frozen_and_verified(stage, capsys):
    stage.freeze()
    capsys.readouterr()
    assert cli.main(stage.verify_args(stage.frozen) + ["--format", "json"]) == 0


def test_the_generator_makes_the_same_plan_file():
    spec = importlib.util.spec_from_file_location("make_plan", MAKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.render(module.build()) == PLAN.read_bytes()


# --- the candidate


def test_only_skill_md_output_schema_and_run_py_differ_from_the_first_candidate():
    """(The manifest is made for each plan, so it is left out of both folders.)"""

    def names(folder):
        return {
            p.relative_to(folder).as_posix()
            for p in folder.rglob("*")
            if p.is_file() and p.name != "scriptfy.manifest.json"
        }

    assert names(CANDIDATE) == names(FIRST_CANDIDATE)
    different = {
        n
        for n in names(CANDIDATE)
        if (CANDIDATE / n).read_bytes() != (FIRST_CANDIDATE / n).read_bytes()
    }
    assert different == {"SKILL.md", "output.schema.json", "scripts/run.py"}


def test_skill_md_has_three_steps_and_one_program_line():
    text = (CANDIDATE / "SKILL.md").read_text(encoding="utf-8")
    assert text.count("python3 scripts/run.py") == 1
    assert re.findall(r"^\d+\. ", text, flags=re.MULTILINE) == ["1. ", "2. ", "3. "]
    assert re.search(r"^name: csv-sales-summary-scriptfy$", text, flags=re.MULTILINE)


def test_skill_md_reads_the_result_file_only_when_the_line_has_no_result():
    text = (CANDIDATE / "SKILL.md").read_text(encoding="utf-8")
    third = text.split("3. ", 1)[1]
    assert "`result`" in third and "result.json" in third
    assert re.search(r"only if[^.]*no `result`", third, flags=re.IGNORECASE)
    assert "guess" in text  # it still tells the model not to guess a result


def test_the_output_schema_file_is_the_plans_stdout_schema():
    assert (
        json.loads((CANDIDATE / "output.schema.json").read_text())
        == plan_of(PLAN)["contract"]["output"]["schema"]
    )


def test_the_candidate_passes_the_check_with_no_static_finding_and_is_sealed(stage, capsys):
    stage.freeze()
    stage.install()
    capsys.readouterr()
    code = cli.main(stage.convert_args("check", "--format", "json"))
    body = json.loads(capsys.readouterr().out)
    assert code == 0, body
    assert body["problems_total"] == 0, body
    assert body["static"]["verdict"] == "pass" and body["static"]["findings_total"] == 0
    assert body["static"]["rules_run"] == 21
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["sealed"] and report["problems_total"] == 0


def test_the_program_does_not_read_or_write_anything_new():
    """The new run.py differs from the first one only in what it prints."""
    old = (FIRST_CANDIDATE / "scripts" / "run.py").read_text(encoding="utf-8").splitlines()
    new = (CANDIDATE / "scripts" / "run.py").read_text(encoding="utf-8").splitlines()
    import difflib

    changed = [
        line[1:].strip()
        for line in difflib.unified_diff(old, new, lineterm="", n=0)
        if line[:1] in "+-" and line[:3] not in ("+++", "---")
    ]
    text = "\n".join(changed)
    for forbidden in ("open(", "import os", "import subprocess", "socket", "urllib", "requests"):
        assert forbidden not in text.replace('"w"', ""), forbidden
