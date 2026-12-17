"""AT-0405-04: the plan of the STEP 04-05 run (large inputs). Same requirements, contract and
comparison as the first plan; other cases; an efficiency hypothesis that names the input size."""

import json
import shutil

import pytest

from scriptfy import cli, plan
from tests.conftest import REPO_ROOT
from tests.plan_helpers import EXAMPLE_PATH, Env, write_plan

E2E = REPO_ROOT / "docs" / "evidence" / "STEP-04-05"
TEMPLATE = E2E / "plan" / "csv-sales-summary-large.json"
CASES = E2E / "cases" / "csv-sales-summary"


def template(skill_id: str | None = None) -> dict:
    document = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    if skill_id is not None:
        document["source"]["skill_id"] = skill_id
    return document


class LargeEnv(Env):
    """The layout of the other plan tests with the large cases and the large plan."""

    def __init__(self, base) -> None:
        super().__init__(base)
        shutil.rmtree(self.cases)
        shutil.copytree(CASES, self.cases)
        self.rewrite(template(self.skill_id))


@pytest.fixture
def env(tmp_path) -> LargeEnv:
    return LargeEnv(tmp_path)


def check(env: LargeEnv, capsys) -> tuple[int, dict]:
    code = cli.main([*env.check_args(), "--format", "json"])
    return code, json.loads(capsys.readouterr().out)


def test_the_plan_passes_the_check_against_the_large_cases(env, capsys):
    code, body = check(env, capsys)
    assert code == 0 and body["valid"] is True and body["errors"] == [], body
    assert body["counts"]["cases"] == 5 and body["counts"]["held_out"] == 2


def test_the_requirements_contract_comparison_and_source_are_those_of_the_first_plan():
    first = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
    large = template()
    for key in ("requirements", "contract", "comparison", "checks", "spec_gaps"):
        assert large[key] == first[key], key
    assert large["source"]["source_hash"] == first["source"]["source_hash"]
    assert large["deploy"]["alias"] == first["deploy"]["alias"] == "csv-sales-summary-scriptfy"


def test_the_threshold_of_the_efficiency_hypothesis_is_not_changed():
    first = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))["efficiency_hypothesis"]
    large = template()["efficiency_hypothesis"]
    assert large["threshold"] == first["threshold"]
    assert large["metric"] == first["metric"]
    assert large["status"] == "unverified" and large["measured_in"] == "STEP 04-05"


def test_the_hypothesis_says_it_is_for_large_inputs_and_admits_the_earlier_hold():
    text = template()["efficiency_hypothesis"]["statement"]
    for word in ("3,000", "04-02", "HOLD", "small"):
        assert word in text, word


def test_every_case_is_new_and_the_two_held_out_ones_keep_only_the_five_fields():
    large = template()
    ids = [c["id"] for c in large["cases"]] + [c["id"] for c in large["held_out"]]
    first = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
    old = {c["id"] for c in first["cases"]} | {c["id"] for c in first["held_out"]}
    assert not set(ids) & old
    assert len(ids) == 7
    for held in large["held_out"]:
        assert set(held) == {
            "id", "category", "requirement_ids", "input_sha256", "expected_sha256"
        }  # fmt: skip


def test_the_plan_can_be_frozen_with_an_approval_and_verified(env, capsys):
    env.grant(plan.plan_hash(env.document))
    assert cli.main([*env.freeze_args(), "--format", "json"]) == 0
    capsys.readouterr()
    (frozen,) = env.frozen_files()
    assert cli.main([*env.verify_args(frozen), "--format", "json"]) == 0


def test_a_changed_case_file_is_caught_by_the_check(env, capsys):
    target = env.cases / "csv-l1-normal-3200" / "input.csv"
    target.write_bytes(target.read_bytes() + b"2026-01-01,East,P001,1,1.00\n")
    code, body = check(env, capsys)
    assert code == 2 and body["valid"] is False


def test_the_template_names_a_placeholder_root_and_writes_nowhere(tmp_path):
    assert template()["source"]["skill_id"].startswith("personal:<ROOT>/")
    path = write_plan(tmp_path / "p.json", template("personal:abcdef012345/csv-sales-summary"))
    assert json.loads(path.read_text())["source"]["skill_id"].endswith("/csv-sales-summary")


def test_the_generator_makes_the_same_plan_file_as_the_one_on_disk():
    import importlib.util

    spec = importlib.util.spec_from_file_location("make_cases", E2E / "e2e" / "make_cases.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    made = module.render_plan(module.build_plan(module.build()))
    assert made == TEMPLATE.read_bytes()
