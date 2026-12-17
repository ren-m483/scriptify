"""AT-0303-12..14, 18, 19: the static check inside ``scriptfy convert check|seal``.

The candidate is a copy of the first candidate in a temporary staging folder; one file is
changed and ``convert check`` must say so. Nothing here runs a candidate.
"""

import json

import pytest

from scriptfy import security, staging
from tests.conftest import REPO_ROOT
from tests.provenance_helpers import run_command, run_json
from tests.staging_helpers import MANIFEST, Stage, write
from tests.static_corpus import BENIGN, DANGEROUS, MALICIOUS_CANDIDATES, TEXT_DANGEROUS

RUN = "scripts/run.py"


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


def check_json(capsys, stage: Stage):
    return run_json(capsys, *stage.convert_args("check"))


def static_of(stage: Stage) -> dict:
    return staging.inspect(stage.folder, stage.frozen_record(), ())["static"]


# --- AT-0303-12: the first candidate


def test_the_first_candidate_passes_with_no_finding_and_k01_passes(capsys, stage):
    code, data, err = check_json(capsys, stage)
    assert code == 0, (data, err)
    static = data["static"]
    assert static["ruleset"] == "static-1" and static["verdict"] == "pass"
    assert static["findings_total"] == 0 and static["by_rule"] == {}
    assert static["plan_checks"] == [
        {"id": "K01", "stage": "static", "result": "pass"},
        {"id": "K02", "stage": "isolated_run", "result": "not_run"},
    ]
    assert static["execution_allowed"] is False
    assert [n["rule"] for n in static["notes"]] == ["N301"]
    assert static["notes"][0]["file"] == RUN
    assert static["limits"] == list(security.LIMITS)


def test_the_example_candidate_files_pass_the_lint_and_the_formatter():
    import subprocess
    import sys

    ruff = [sys.executable, "-m", "ruff"]
    folder = REPO_ROOT / "docs/examples/candidate/csv-sales-summary-scriptfy"
    # ruff is a development tool: the check is for this repository's own example, not Scriptfy's
    result = subprocess.run(
        [*ruff, "check", str(folder)], capture_output=True, text=True, check=False
    )
    if "No module named ruff" in result.stderr:
        pytest.skip("ruff is not installed in this environment")
    assert result.returncode == 0, result.stdout
    formatted = subprocess.run(
        [*ruff, "format", "--check", str(folder)], capture_output=True, text=True, check=False
    )
    assert formatted.returncode == 0, formatted.stdout


def test_the_checks_changes_nothing_and_gives_the_same_answer_twice(capsys, stage):
    first = check_json(capsys, stage)[1]
    second = check_json(capsys, stage)[1]
    assert first == second


# --- AT-0303-13: the answer


def one_per_rule():
    seen, chosen = set(), []
    for rule, name, source in DANGEROUS:
        if rule not in seen:
            seen.add(rule)
            chosen.append((rule, name, source))
    return chosen


@pytest.mark.parametrize(("rule", "name", "source"), one_per_rule(), ids=lambda v: str(v)[:24])
def test_a_dangerous_candidate_fails_with_4_and_says_which_rule(capsys, stage, rule, name, source):
    write(stage.folder, RUN, source)
    code, data, _ = check_json(capsys, stage)
    assert code == 4 and data["valid"] is False, name
    assert any(f"[{rule}]" in p for p in data["problems"]), (name, data["problems"])
    assert data["static"]["verdict"] == "fail"
    assert rule in data["static"]["by_rule"]
    assert data["static"]["plan_checks"][0] == {"id": "K01", "stage": "static", "result": "fail"}
    assert data["static"]["plan_checks"][1]["result"] == "not_run"
    assert data["static"]["execution_allowed"] is False
    assert data["executed"] is False


@pytest.mark.parametrize("name", sorted(MALICIOUS_CANDIDATES))
def test_a_whole_malicious_candidate_is_refused_and_cannot_be_sealed(capsys, stage, name):
    source, wanted = MALICIOUS_CANDIDATES[name]
    write(stage.folder, RUN, source)
    code, data, _ = check_json(capsys, stage)
    assert code == 4
    assert wanted <= set(data["static"]["by_rule"])
    before = (stage.folder / MANIFEST).read_bytes()
    code, sealed, _ = run_json(capsys, *stage.convert_args("seal"))
    assert code == 4 and sealed["sealed"] is False and sealed["changed"] is False
    assert (stage.folder / MANIFEST).read_bytes() == before
    assert json.loads(before)["candidate_hash"] is None


@pytest.mark.parametrize("name", sorted(BENIGN))
def test_an_ordinary_candidate_program_is_allowed_through_the_whole_check(capsys, stage, name):
    write(stage.folder, RUN, BENIGN[name])
    code, data, _ = check_json(capsys, stage)
    assert code == 0, (name, data["problems"])
    assert data["static"]["verdict"] == "pass"


def test_a_secret_in_any_file_fails_the_check(capsys, stage):
    token = "gh" + "p_" + "a" * 36
    skill = (stage.folder / "SKILL.md").read_text(encoding="utf-8")
    write(stage.folder, "SKILL.md", skill + f"\ntoken = '{token}'\n")
    code, data, _ = check_json(capsys, stage)
    assert code == 4
    assert any("SKILL.md" in p and "[P101]" in p and token not in p for p in data["problems"])
    assert token not in json.dumps(data)


def test_the_value_of_a_secret_never_reaches_the_table_either(capsys, stage):
    token = "gh" + "p_" + "b" * 36
    write(stage.folder, RUN, f"# {token}\nx = 1\n")
    code, out, _ = run_command(capsys, *stage.convert_args("check"))
    assert code == 4 and token not in out and "looks like a secret" in out


def test_without_the_code_file_the_static_check_is_not_run_and_not_a_pass(capsys, stage):
    (stage.folder / RUN).unlink()
    code, data, _ = check_json(capsys, stage)
    assert code == 4
    assert data["static"]["verdict"] == "not_run"
    assert [c["result"] for c in data["static"]["plan_checks"]] == ["not_run", "not_run"]
    assert any("scripts/run.py: missing" in p for p in data["problems"])


def test_a_flood_of_findings_gives_a_small_answer_and_the_true_total(capsys, stage):
    write(stage.folder, RUN, "".join(f"eval('{i}')\n" for i in range(5000)))
    code, out, _ = run_command(capsys, *stage.convert_args("check", "--format", "json"))
    assert code == 4 and len(out.encode()) <= 16 * 1024
    data = json.loads(out)
    assert data["problems_total"] >= 5000 and len(data["problems"]) < 60
    assert data["static"]["findings_total"] >= 5000
    assert data["static"]["by_rule"]["C101"] >= 5000


def test_the_table_shows_the_static_part_the_limits_and_the_not_a_permission_line(capsys, stage):
    code, out, _ = run_command(capsys, *stage.convert_args("check"))
    assert code == 0
    for needle in (
        "Static check (static-1): pass",
        "plan check K01 (static): pass",
        "plan check K02 (isolated_run): not run",
        "note N301",
        "NOT permission to run",
        "execution allowed: no",
        "What the static check does not find:",
    ):
        assert needle in out, needle
    assert "Traceback" not in out


def test_the_table_of_a_failed_candidate_names_the_rules_without_raw_control_characters(
    capsys, stage
):
    write(stage.folder, RUN, "x = 1  # ‮\x1b[31m\n" + "eval('1')\n")
    code, out, _ = run_command(capsys, *stage.convert_args("check"))
    assert code == 4
    assert "‮" not in out and "\x1b" not in out
    assert "FAIL" in out and "C101" in out and "P103" in out


# --- AT-0303-14: seal


def test_a_clean_candidate_is_sealed_and_stays_valid(capsys, stage):
    code, data, _ = run_json(capsys, *stage.convert_args("seal"))
    assert code == 0 and data["sealed"] is True
    code, data, _ = check_json(capsys, stage)
    assert code == 0 and data["sealed"] is True and data["static"]["verdict"] == "pass"


def test_a_sealed_candidate_that_a_new_rule_would_refuse_is_found_by_check(capsys, stage):
    run_json(capsys, *stage.convert_args("seal"))
    path = stage.folder / RUN
    path.write_text(path.read_text(encoding="utf-8") + "\neval('1')\n", encoding="utf-8")
    code, data, _ = check_json(capsys, stage)
    assert code == 4 and data["sealed"] is False
    assert any("[C101]" in p for p in data["problems"])
    assert any("candidate_hash does not match" in p for p in data["problems"])


# --- AT-0303-10: dependencies through the whole check


def test_a_candidate_with_a_listed_package_passes_with_a_note_about_the_licence(tmp_path):
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    record = s.frozen_record()
    record["plan"]["contract"]["dependencies"]["packages"] = ["requests"]
    write(s.folder, "requirements.lock", "requests==2.32.3 --hash=sha256:" + "a" * 64 + "\n")
    write(s.folder, RUN, "import requests\n\nprint(requests)\n")
    manifest = s.fresh_manifest(dependencies={"packages": ["requests"]})
    write(s.folder, MANIFEST, json.dumps(manifest))
    report = staging.inspect(s.folder, record, ())
    assert report["problems"] == []
    assert [n["rule"] for n in report["static"]["notes"]] == ["N303"]
    assert report["static"]["verdict"] == "pass" and report["static"]["execution_allowed"] is False


# --- AT-0303-19: the documents


def test_the_spec_names_every_rule_and_every_allowed_module():
    spec = (REPO_ROOT / "docs/specs/security-static.md").read_text(encoding="utf-8")
    for rule in [*security.RULES, *security.NOTE_RULES]:
        assert rule in spec, rule
    for module in security.ALLOWED_MODULES:
        assert f"`{module}`" in spec, module
    assert "合格しても実行してよいことにはならない" in spec


def test_the_other_documents_point_to_the_static_check():
    candidate = (REPO_ROOT / "docs/specs/candidate.md").read_text(encoding="utf-8")
    assert "security-static.md" in candidate
    development = (REPO_ROOT / "docs/development.md").read_text(encoding="utf-8")
    assert "security-static.md" in development and "STEP 03-03" in development


def test_text_rules_find_each_secret_kind_through_the_whole_check(capsys, stage):
    seen = set()
    for rule, name, text in TEXT_DANGEROUS:
        if rule in seen:
            continue
        seen.add(rule)
        write(stage.folder, RUN, f"# {text}\nx = 1\nprint(x)\n")
        code, data, _ = check_json(capsys, stage)
        assert code == 4 and rule in data["static"]["by_rule"], name
