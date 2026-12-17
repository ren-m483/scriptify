"""AT-0407-06, 07: the plan and the candidate that takes the CSV path as an argument (STEP 04-07,
ADR 0010 proposal 5-A). Nothing here runs the candidate (the container tests are in
``tests/integration/test_candidate_direct_docker.py``)."""

import difflib
import importlib.util
import json
import re

import pytest

from scriptfy import cli, staging
from tests.direct_helpers import (
    CANDIDATE,
    COMMAND,
    INLINE_CANDIDATE,
    MAKER,
    PLAN,
    DirectStage,
)
from tests.inline_helpers import PLAN as INLINE_PLAN
from tests.plan_helpers import EXAMPLE_PATH


@pytest.fixture
def stage(tmp_path) -> DirectStage:
    return DirectStage(tmp_path)


def plan_of(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# --- the plan


def test_the_plan_passes_the_check(stage, capsys):
    code = cli.main([*stage.check_args(), "--format", "json"])
    body = json.loads(capsys.readouterr().out)
    assert code == 0 and body["valid"] is True and body["errors"] == [], body
    assert body["counts"]["cases"] == 5 and body["counts"]["held_out"] == 2


def test_the_plan_can_be_frozen_and_verified(stage, capsys):
    stage.freeze()
    capsys.readouterr()
    assert cli.main(stage.verify_args(stage.frozen) + ["--format", "json"]) == 0


def test_the_generator_makes_the_same_plan_file():
    spec = importlib.util.spec_from_file_location("make_plan_direct", MAKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.render(module.build()) == PLAN.read_bytes()


def test_only_the_named_parts_differ_from_the_plan_of_step_04_06():
    new, old = plan_of(PLAN), plan_of(INLINE_PLAN)
    for key in ("cases", "held_out", "comparison", "checks", "spec_gaps", "source", "deploy"):
        assert new[key] == old[key], key
    changed = [
        n["id"] for n, o in zip(new["requirements"], old["requirements"], strict=True) if n != o
    ]
    assert changed == ["R10"]
    assert new["contract"]["output"] == old["contract"]["output"]
    assert new["contract"]["input"]["schema"] == old["contract"]["input"]["schema"]
    assert new["contract"]["input"]["description"] != old["contract"]["input"]["description"]
    for key in ("dependencies", "allowed_domains", "side_effects", "errors", "data_classification"):
        assert new["contract"][key] == old["contract"][key], key
    assert new["contract"]["allowed_paths"]["write"] == old["contract"]["allowed_paths"]["write"]


def test_the_threshold_and_the_metric_are_those_of_the_first_plan():
    first = plan_of(EXAMPLE_PATH)["efficiency_hypothesis"]
    new = plan_of(PLAN)["efficiency_hypothesis"]
    assert new["threshold"] == first["threshold"] and new["metric"] == first["metric"]
    assert new["status"] == "unverified" and "not yet measured" in new["measured_in"]
    for word in ("8.84", "HOLD", "estimate", "Bash", "isolated"):
        assert word in new["statement"], word


def test_the_original_is_run_with_bash_only_in_an_isolated_container():
    steps = " ".join(plan_of(PLAN)["original_execution"]["procedure"])
    for word in ("Read, Write and Bash", "isolated container", "not root", "no network"):
        assert word in steps, word
    assert "nothing the model writes runs on the host" in steps


def test_the_plan_no_longer_speaks_of_a_request_file():
    document = plan_of(PLAN)
    text = json.dumps(document["requirements"]) + json.dumps(document["contract"]["allowed_paths"])
    assert "JSON file that names it" not in text and "named by csv_path" not in text


# --- the candidate


def names(folder):
    return {
        p.relative_to(folder).as_posix()
        for p in folder.rglob("*")
        if p.is_file() and p.name != "scriptfy.manifest.json"
    }


def test_only_skill_md_and_run_py_differ_from_the_candidate_of_step_04_06():
    assert names(CANDIDATE) == names(INLINE_CANDIDATE)
    different = {
        n
        for n in names(CANDIDATE)
        if (CANDIDATE / n).read_bytes() != (INLINE_CANDIDATE / n).read_bytes()
    }
    assert different == {"SKILL.md", "scripts/run.py"}


def test_skill_md_has_two_steps_and_one_program_line():
    text = (CANDIDATE / "SKILL.md").read_text(encoding="utf-8")
    assert text.count("python3 scripts/run.py") == 1
    assert "python3 scripts/run.py --csv " in text and "--out " in text
    assert re.findall(r"^\d+\. ", text, flags=re.MULTILINE) == ["1. ", "2. "]
    assert re.search(r"^name: csv-sales-summary-scriptfy$", text, flags=re.MULTILINE)
    assert "request" not in text.lower() and "--input" not in text


def test_skill_md_reads_the_result_file_only_when_the_line_has_no_result():
    text = (CANDIDATE / "SKILL.md").read_text(encoding="utf-8")
    second = text.split("2. ", 1)[1]
    assert re.search(r"only if[^.]*no `result`", second, flags=re.IGNORECASE)
    assert "result.json" in second and "do not guess" in text


def test_the_program_takes_the_csv_and_reads_no_request_file():
    text = (CANDIDATE / "scripts" / "run.py").read_text(encoding="utf-8")
    assert '"--csv"' in text and '"--out"' in text and '"--input"' not in text
    assert "read_request" not in text and "json.load(" not in text
    assert "request" not in text.replace("requested", "")


def test_the_program_differs_from_the_inline_one_only_in_how_it_gets_the_path():
    old = (INLINE_CANDIDATE / "scripts" / "run.py").read_text(encoding="utf-8").splitlines()
    new = (CANDIDATE / "scripts" / "run.py").read_text(encoding="utf-8").splitlines()
    changed = "\n".join(
        line[1:]
        for line in difflib.unified_diff(old, new, lineterm="", n=0)
        if line[:1] == "+" and line[:3] != "+++"
    )
    for forbidden in ("open(", "import os", "import subprocess", "socket", "urllib", "requests"):
        assert forbidden not in changed.replace('"w"', ""), forbidden


def test_the_manifest_command_names_the_csv_directly(stage):
    stage.freeze()
    stage.install()
    data = json.loads((stage.folder / "scriptfy.manifest.json").read_text())
    assert data["runtime"]["command"] == COMMAND


def test_the_candidate_passes_the_check_with_no_static_finding_and_is_sealed(stage, capsys):
    stage.freeze()
    stage.install()
    capsys.readouterr()
    code = cli.main(stage.convert_args("check", "--format", "json"))
    body = json.loads(capsys.readouterr().out)
    assert code == 0, body
    assert body["problems_total"] == 0, body
    assert body["static"]["verdict"] == "pass" and body["static"]["findings_total"] == 0
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["sealed"] and report["problems_total"] == 0
