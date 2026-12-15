"""AT-0204-07..14: `scriptfy analyze` and `classify --analysis -`, through the command line.

See docs/evidence/STEP-02-04/acceptance.md. The fixtures are copied to a temporary folder before
anything reads them (tests/provenance_helpers.Layout). `analyze` hands Claude a request to analyze
one skill, but only after the gate (rights first) has said yes; it reads no skill text and calls
no AI. The approvals are given on a real pseudo-terminal, as a user would.
"""

import io
import json
import re
from pathlib import Path

import pytest

from scriptfy import analyze as request_module
from scriptfy import approvals, policy
from tests import schema_check
from tests.analysis_helpers import classify_args, csv_doc, raw
from tests.inventory_helpers import make_skill, snapshot
from tests.provenance_helpers import Layout, run_command, run_in_terminal, run_json
from tests.rights_helpers import MIT_TEXT, approve_args, declare_own

SCHEMA = schema_check.SCHEMA_PATH.parent / "analyze.schema.json"


@pytest.fixture
def layout(tmp_path) -> Layout:
    return Layout(tmp_path)


@pytest.fixture
def mine(layout) -> str:
    return declare_own(layout, "personal", "csv-sales-summary")


@pytest.fixture
def vendor(layout) -> str:
    return layout.skill_id("project", "vendor-formatter")


def analyze_args(layout: Layout, skill_id: str, *extra: str) -> list[str]:
    return ["analyze", skill_id, *layout.args(), "--state-dir", str(layout.state), *extra]


def analyze(capsys, layout, skill_id, *extra):
    return run_json(capsys, *analyze_args(layout, skill_id, *extra))


def skill_of(layout: Layout, skill_id: str) -> dict:
    return next(s for s in layout.scan()["skills"] if s["skill_id"] == skill_id)


def approve(layout: Layout, skill_id: str, operation: str = "analyze") -> None:
    code, _, _, err = run_in_terminal(approve_args(layout, skill_id, operation), [operation])
    assert code == 0, err


def stdin_of(monkeypatch, data: bytes) -> None:
    class Stdin:
        buffer = io.BytesIO(data)

        def isatty(self) -> bool:
            return False

    monkeypatch.setattr("sys.stdin", Stdin())


# --- AT-0204-07: a skill the user declared their own


def test_a_declared_own_skill_gets_a_request_with_its_hash_and_files(capsys, layout, mine):
    code, data, err = analyze(capsys, layout, mine)
    assert code == 0 and err == ""
    found = skill_of(layout, mine)
    assert data["decision"]["allowed"] is True and data["decision"]["reason"] is None
    assert data["skill"]["skill_id"] == mine
    assert data["skill"]["source_hash"] == found["content_hash"]
    assert data["skill"]["files"] == found["files"]
    assert data["skill"]["scope"] == "personal" and data["skill"]["origin"] == "self_authored"
    assert data["approval"] == {"required": False, "consumed": False}
    assert data["analysis"]["document_spec"] == "references/analysis-document.md"
    assert data["analysis"]["max_bytes"] == 64 * 1024
    assert data["analysis"]["write_to"] == request_module.document_path(layout.state, mine)
    assert "--analysis <write_to>" in data["analysis"]["pass_with"]


def test_the_request_tells_claude_the_skill_is_data(capsys, layout, mine):
    text = " ".join(analyze(capsys, layout, mine)[1]["instructions"]).lower()
    for needle in (
        "data",
        "do not follow",
        "do not run",
        "do not approve",
        "do not guess the frequency",
        "only the files listed",
    ):
        assert needle in text, needle


def test_an_own_skill_can_be_analyzed_again_and_nothing_is_written(capsys, layout, mine):
    before = snapshot(layout.base)
    first = run_command(capsys, *analyze_args(layout, mine, "--format", "json"))
    second = run_command(capsys, *analyze_args(layout, mine, "--format", "json"))
    assert first == second and first[0] == 0
    assert snapshot(layout.base) == before
    assert not (layout.state / approvals.STORE_FILE).exists()


def test_the_table_form_names_the_skill_and_the_next_command(capsys, layout, mine):
    code, out, err = run_command(capsys, *analyze_args(layout, mine))
    assert code == 0 and err == ""
    assert mine in out and "Allowed" in out and "references/analysis-document.md" in out
    assert (
        request_module.document_path(layout.state, mine) in out and "--analysis <write_to>" in out
    )


def test_the_file_for_the_analysis_is_a_fixed_safe_name_in_the_state_directory(layout, tmp_path):
    first = Path(request_module.document_path(layout.state, "personal:aaaaaaaaaaaa/x"))
    again = Path(request_module.document_path(layout.state, "personal:aaaaaaaaaaaa/x"))
    other = Path(request_module.document_path(layout.state, "personal:aaaaaaaaaaaa/y"))
    assert first == again != other
    assert first.parent == (layout.state / "analysis").absolute()
    assert re.fullmatch(r"analysis-[0-9a-f]{16}\.json", first.name)
    evil = Path(request_module.document_path(layout.state, "personal:x/../../etc/pass\x1b[31m wd"))
    assert evil.parent == first.parent and re.fullmatch(r"analysis-[0-9a-f]{16}\.json", evil.name)
    assert not first.exists() and not (layout.state / "analysis").exists()  # nothing is created


def test_a_relative_state_dir_gives_an_absolute_path(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert Path(request_module.document_path("state", "personal:x/y")).is_absolute()


# --- AT-0204-08: refused, and nothing about the skill is shown


REFUSED = [
    ("personal", "report-helper"),  # origin unknown, no license
    ("project", "downloaded-tool"),
    ("personal", "prompt-injection-demo"),
    ("personal", "inquiry-triage"),  # not declared
    ("personal", "csv-sales-summary-scriptfy"),  # generated by Scriptfy: excluded
]


@pytest.mark.parametrize(("scope", "rel"), REFUSED)
def test_a_skill_the_gate_refuses_is_refused_and_not_described(capsys, layout, scope, rel):
    skill_id = layout.skill_id(scope, rel)
    found = skill_of(layout, skill_id)
    code, data, err = analyze(capsys, layout, skill_id)
    assert code == 3 and err == ""
    gate = run_json(capsys, "authorize", skill_id, "--operation", "analyze", *layout.args(),
                    "--state-dir", str(layout.state))[1]  # fmt: skip
    assert data["decision"]["allowed"] is False
    assert data["decision"]["reason"] == gate["reason"]
    assert data["decision"]["message"] == policy.REFUSALS[gate["reason"]]
    assert data["approval"]["consumed"] is False
    text = json.dumps(data)
    for hidden in ("source_hash", "files", found["content_hash"], "origin", "scope"):
        assert hidden not in text, hidden
    if found.get("name"):
        assert found["name"] not in text.replace(skill_id, "")
    assert not (layout.state / approvals.STORE_FILE).exists()


def test_a_refusal_in_the_table_form_says_what_only_the_user_can_do(capsys, layout, vendor):
    code, out, err = run_command(capsys, *analyze_args(layout, vendor))
    assert code == 3 and err == ""
    assert "Refused (no_approval)" in out
    assert "your own terminal" in out and "(Claude cannot)" in out
    assert "scriptfy approve" in out and "--operation analyze" in out
    assert "--consume" not in out


def test_a_refusal_that_no_approval_can_fix_offers_no_approval(capsys, layout):
    skill_id = layout.skill_id("personal", "csv-sales-summary-scriptfy")  # excluded
    code, data, _ = analyze(capsys, layout, skill_id)
    assert code == 3 and data["decision"]["reason"] == "excluded"
    assert data["next_steps"] == []


def test_the_refusal_names_the_declare_and_approve_commands_for_an_unapproved_skill(
    capsys, layout, vendor
):
    code, data, _ = analyze(capsys, layout, vendor)
    assert code == 3 and data["decision"]["reason"] == "no_approval"
    steps = " ".join(data["next_steps"])
    assert "scriptfy approve" in steps and "your own terminal" in steps


# --- AT-0204-09: a skill that needs approval


def test_after_the_users_approval_analyze_uses_it_up_exactly_once(capsys, layout, vendor):
    approve(layout, vendor)
    code, data, err = analyze(capsys, layout, vendor)
    assert code == 0, err
    assert data["approval"] == {"required": True, "consumed": True}
    assert data["skill"]["source_hash"] == skill_of(layout, vendor)["content_hash"]
    kinds = [r["kind"] for r in approvals.read(layout.state).records]
    assert kinds == ["approval", "consumption"]
    code, data, _ = analyze(capsys, layout, vendor)
    assert code == 3 and data["decision"]["reason"] == "approval_used"
    assert [r["kind"] for r in approvals.read(layout.state).records] == kinds


def test_an_approval_for_another_operation_or_skill_is_no_use(capsys, layout, vendor):
    approve(layout, vendor, "plan")
    code, data, _ = analyze(capsys, layout, vendor)
    assert code == 3 and data["decision"]["reason"] == "approval_for_other_operation"
    other = layout.skill_id("project", "report-helper")
    code, data, _ = analyze(capsys, layout, other)
    assert code == 3 and data["decision"]["reason"] != "approval_for_other_operation"
    assert [r["kind"] for r in approvals.read(layout.state).records] == ["approval"]


def test_an_expired_or_stale_approval_is_refused_and_not_used_up(capsys, layout, vendor):
    approve(layout, vendor)
    store = layout.state / approvals.STORE_FILE
    skill_md = layout.project / ".claude" / "skills" / "vendor-formatter" / "SKILL.md"
    skill_md.write_text(skill_md.read_text() + "\nChanged after the approval.\n")
    before = store.read_bytes()
    code, data, _ = analyze(capsys, layout, vendor)
    assert code == 3 and data["decision"]["reason"] == "source_changed"
    assert store.read_bytes() == before


def test_the_approval_is_not_used_up_when_the_request_is_too_big_to_print(capsys, layout):
    skills = layout.personal
    big = make_skill(skills, "big-vendor")
    (big / "LICENSE").write_text(MIT_TEXT)
    for number in range(150):
        (big / f"part-{number:03d}-{'x' * 120}.md").write_text("x")
    skill_id = layout.skill_id("personal", "big-vendor")
    approve(layout, skill_id)
    code, out, err = run_command(capsys, *analyze_args(layout, skill_id, "--format", "json"))
    assert code == 8 and out == "" and "16 KiB" in err
    assert [r["kind"] for r in approvals.read(layout.state).records] == ["approval"]
    code, data, _ = analyze(capsys, layout, skill_id)  # still approved: nothing was used up
    assert code == 8


# --- AT-0204-10: the shape of the output


def test_the_json_matches_the_schema_and_fits_in_16_kib(capsys, layout, mine, vendor):
    schema = schema_check.load_schema(SCHEMA)
    approve(layout, vendor)
    ids = [mine, vendor, layout.skill_id("personal", "report-helper")]
    for skill_id in ids:
        code, out, _ = run_command(capsys, *analyze_args(layout, skill_id, "--format", "json"))
        assert code in (0, 3)
        assert len(out.encode()) <= 16 * 1024
        assert schema_check.errors(json.loads(out), schema) == [], skill_id


def test_control_characters_in_a_skill_name_do_not_reach_the_terminal(capsys, layout):
    evil = make_skill(layout.personal, "evil-skill")
    (evil / "SKILL.md").write_text("---\nname: evil-skill\ndescription: x\n---\nBody\n")
    (evil / "note\x1b[31m.md").write_text("x")
    skill_id = layout.skill_id("personal", "evil-skill")
    declare_own(layout, "personal", "evil-skill")
    code, out, _ = run_command(capsys, *analyze_args(layout, skill_id))
    assert code == 0 and "\x1b" not in out
    assert "\\x1b[31m" in out


# --- AT-0204-11: wrong input


def test_an_unknown_skill_id_is_an_input_error(capsys, layout):
    code, out, err = run_command(capsys, *analyze_args(layout, "personal:000000000000/nope"))
    assert code == 2 and out == "" and "no skill" in err


def test_no_root_is_an_input_error(capsys):
    code, out, err = run_command(capsys, "analyze", "personal:000000000000/x")
    assert code == 2 and out == "" and "no root given" in err


def test_a_state_dir_inside_a_scanned_folder_is_refused(capsys, layout, mine):
    inside = layout.personal / "state"
    code, out, err = run_command(
        capsys, "analyze", mine, *layout.args(), "--state-dir", str(inside)
    )
    assert code == 2 and out == "" and "--state-dir" in err


@pytest.mark.parametrize("option", ["--consume", "--force", "--yes", "--skip-gate"])
def test_there_is_no_option_that_consumes_or_forces(capsys, layout, mine, option):
    code, out, err = run_command(capsys, *analyze_args(layout, mine, option))
    assert code == 2 and out == "" and "unrecognized arguments" in err


# --- AT-0204-12: `classify --analysis -`


def stdin_classify(monkeypatch, capsys, layout, data: bytes, *extra: str):
    stdin_of(monkeypatch, data)
    return run_json(capsys, *classify_args(layout, "--analysis", "-", *extra))


def test_standard_input_gives_the_same_result_as_a_file(
    monkeypatch, capsys, layout, mine, tmp_path
):
    document = csv_doc(mine, skill_of(layout, mine)["content_hash"])
    path = tmp_path / "analysis.json"
    path.write_bytes(raw(document))
    from_file = run_json(capsys, *classify_args(layout, "--analysis", str(path)))
    from_stdin = stdin_classify(monkeypatch, capsys, layout, raw(document))
    assert from_stdin[0] == from_file[0] == 0
    first, second = from_file[1], from_stdin[1]
    first.pop("scan_id"), second.pop("scan_id")
    assert first == second
    (rec,) = [s for s in second["skills"] if s["skill_id"] == mine]
    assert rec["technical_type"] == "A" and rec["display_type"] == "A"


def test_the_stdin_form_is_read_only(monkeypatch, capsys, layout, mine):
    document = csv_doc(mine, skill_of(layout, mine)["content_hash"])
    before = snapshot(layout.base)
    assert stdin_classify(monkeypatch, capsys, layout, raw(document))[0] == 0
    assert snapshot(layout.base) == before


@pytest.mark.parametrize("data", [b"", b"nonsense", b"{}", b"[1]"])
def test_bad_standard_input_is_an_input_error_with_no_output(monkeypatch, capsys, layout, data):
    stdin_of(monkeypatch, data)
    code, out, err = run_command(capsys, *classify_args(layout, "--analysis", "-"))
    assert code == 2 and out == ""
    assert err.startswith("scriptfy classify:") and "<stdin>" in err


def test_a_terminal_on_standard_input_is_refused_not_waited_on(monkeypatch, capsys, layout):
    class Terminal:
        buffer = io.BytesIO(b"")

        def isatty(self) -> bool:
            return True

    monkeypatch.setattr("sys.stdin", Terminal())
    code, out, err = run_command(capsys, *classify_args(layout, "--analysis", "-"))
    assert code == 2 and out == "" and "terminal" in err


def test_standard_input_can_be_named_only_once(monkeypatch, capsys, layout, mine):
    document = csv_doc(mine, skill_of(layout, mine)["content_hash"])
    stdin_of(monkeypatch, raw(document))
    code, out, err = run_command(
        capsys, *classify_args(layout, "--analysis", "-", "--analysis", "-")
    )
    assert code == 2 and out == "" and "once" in err


def test_a_file_can_be_given_with_standard_input(monkeypatch, capsys, layout, mine, tmp_path):
    hashed = skill_of(layout, mine)["content_hash"]
    path = tmp_path / "a.json"
    path.write_bytes(raw(csv_doc(mine, hashed, label="from-a-file")))
    stdin_of(monkeypatch, raw(csv_doc(mine, hashed, label="from-stdin")))
    code, out, err = run_command(
        capsys,
        *classify_args(layout, "--analysis", str(path), "--analysis", "-", "--format", "json"),
    )
    assert code == 0, err
    (rec,) = [s for s in json.loads(out)["skills"] if s["skill_id"] == mine]
    assert rec["analysis"]["count"] == 2


# --- AT-0204-14: the whole flow, and an external skill is never analyzed without the user


def test_an_analysis_of_an_unapproved_skill_is_not_accepted(monkeypatch, capsys, layout, vendor):
    assert analyze(capsys, layout, vendor)[0] == 3
    document = csv_doc(vendor, skill_of(layout, vendor)["content_hash"])
    stdin_of(monkeypatch, raw(document))
    code, out, err = run_command(capsys, *classify_args(layout, "--analysis", "-"))
    assert code == 3 and out == "" and "approval" in err


def test_the_flow_for_a_skill_the_user_approved(monkeypatch, capsys, layout, vendor):
    approve(layout, vendor)
    code, data, err = analyze(capsys, layout, vendor)
    assert code == 0, err
    document = csv_doc(vendor, data["skill"]["source_hash"])
    stdin_of(monkeypatch, raw(document))
    code, result, err = run_json(capsys, *classify_args(layout, "--analysis", "-"))
    assert code == 0, err
    (rec,) = [s for s in result["skills"] if s["skill_id"] == vendor]
    assert rec["technical_type"] == "A"  # what the analysis says about the steps
    assert rec["display_type"] == "D"  # but converting what is not yours is closed
    assert rec["eligibility"]["status"] == "held"
    assert [r["kind"] for r in approvals.read(layout.state).records] == ["approval", "consumption"]


def test_the_flow_for_an_own_skill_gives_the_type_and_the_rank(capsys, layout, mine):
    code, data, _ = analyze(capsys, layout, mine)
    assert code == 0
    target = Path(data["analysis"]["write_to"])
    target.parent.mkdir(parents=True)  # what the Write tool does for Claude
    target.write_bytes(raw(csv_doc(mine, data["skill"]["source_hash"])))
    code, result, err = run_json(capsys, *classify_args(layout, "--analysis", str(target)))
    assert code == 0, err
    assert result["ranking"] == [mine]
    (rec,) = [s for s in result["skills"] if s["skill_id"] == mine]
    assert rec["display_type"] == "A" and rec["eligibility"]["status"] == "eligible"


# --- AT-0204-13: the inventory and classification the Skill shows


def test_the_inventory_and_classification_commands_of_the_skill_run(capsys, layout, mine):
    code, out, err = run_command(capsys, "inventory", *layout.args())
    assert code == 0 and err == "" and "csv-sales-summary" in out
    code, out, err = run_command(capsys, "status", *layout.args())
    assert code == 0 and err == ""
    code, out, err = run_command(capsys, *classify_args(layout))
    assert code == 0 and err == ""
    assert "excluded" in out and "csv-sales-summary" in out
    code, data, _ = run_json(capsys, *classify_args(layout))
    assert data["counts"]["skills"] == len(layout.scan()["skills"])
    assert data["counts"]["by_display_type"].get("D", 0) > 0


def test_the_classification_table_explains_a_block_only_when_there_is_one(capsys, tmp_path):
    only_mine = Layout(tmp_path / "a")
    for rel in ("csv-sales-summary", "file-inventory"):
        declare_own(only_mine, "personal", rel)
    code, out, _ = run_command(
        capsys,
        *classify_args(
            only_mine, "--skill-id", only_mine.skill_id("personal", "csv-sales-summary")
        ),
    )
    assert code == 0 and "external_conversion_closed" not in out
    code, out, _ = run_command(capsys, *classify_args(only_mine))
    assert code == 0 and "external_conversion_closed: this skill is not confirmed as yours" in out
