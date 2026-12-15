"""AT-0203-03..10, 14, 18, 19: classification of the fixture skills, through the command line.

See docs/evidence/STEP-02-03/acceptance.md (AT-05-01..07 of docs/acceptance-matrix.md). The
fixtures are copied to a temporary folder (tests/provenance_helpers.Layout) before anything
reads them. The analysis documents are synthetic: the analysis itself is done by Claude.
"""

import json

import pytest

from tests import schema_check
from tests.analysis_helpers import (
    classify_args,
    doc,
    fixture_doc,
    write_doc,
)
from tests.inventory_helpers import make_skill, snapshot
from tests.provenance_helpers import Layout, run_command, run_json
from tests.rights_helpers import declare_own

FOUR = ("csv-sales-summary", "file-inventory", "inquiry-triage", "essay-feedback")


@pytest.fixture
def layout(tmp_path) -> Layout:
    return Layout(tmp_path)


@pytest.fixture
def declared(layout) -> dict[str, str]:
    """The four self-authored fixture skills, declared by the user. Name -> skill ID."""
    return {rel: declare_own(layout, "personal", rel) for rel in FOUR}


def classify(capsys, layout: Layout, *extra: str):
    return run_json(capsys, *classify_args(layout, *extra))


def analysed(capsys, layout, tmp_path, rels=FOUR, *extra, **kwargs):
    """Run ``classify`` with the analysis documents of the fixture skills ``rels``."""
    args = []
    for rel in rels:
        path = write_doc(tmp_path, fixture_doc(layout, rel, **kwargs), f"{rel}.json")
        args += ["--analysis", str(path)]
    code, data, err = classify(capsys, layout, *args, *extra)
    assert code == 0, err
    return {s["skill_id"].split("/", 1)[1]: s for s in data["skills"]}, data


# --- AT-0203-03..06 (AT-05-01..04)


def test_the_csv_summary_is_type_a(capsys, layout, declared, tmp_path):
    records, _ = analysed(capsys, layout, tmp_path, ("csv-sales-summary",))
    rec = records["csv-sales-summary"]
    assert (rec["technical_type"], rec["display_type"]) == ("A", "A")
    assert rec["eligibility"] == {"status": "eligible", "blockers": []}
    assert rec["analysis"]["units"] == {"total": 5, "deterministic": 5, "judgment": 0, "unclear": 0}
    assert rec["remaining_ai_judgment"] == []


def test_the_file_inventory_is_type_a(capsys, layout, declared, tmp_path):
    rec = analysed(capsys, layout, tmp_path, ("file-inventory",))[0]["file-inventory"]
    assert (rec["technical_type"], rec["display_type"]) == ("A", "A")


def test_the_inquiry_triage_is_type_b_with_the_ai_step_left(capsys, layout, declared, tmp_path):
    rec = analysed(capsys, layout, tmp_path, ("inquiry-triage",))[0]["inquiry-triage"]
    assert (rec["technical_type"], rec["display_type"]) == ("B", "B")
    assert rec["analysis"]["units"] == {"total": 5, "deterministic": 4, "judgment": 1, "unclear": 0}
    assert rec["techniques"] == [
        {"technique": "python", "unit_ids": ["u1", "u2", "u3", "u4"]},
        {"technique": "claude", "unit_ids": ["u5"]},
    ]
    assert [j["unit_id"] for j in rec["remaining_ai_judgment"]] == ["u5"]


def test_the_essay_feedback_is_type_c_and_skipped(capsys, layout, declared, tmp_path):
    rec = analysed(capsys, layout, tmp_path, ("essay-feedback",))[0]["essay-feedback"]
    assert (rec["technical_type"], rec["display_type"]) == ("C", "C")
    assert rec["rank"] is None and rec["not_ranked_reason"] == "type_c"
    assert rec["techniques"] == [
        {"technique": "claude", "unit_ids": ["u1", "u2", "u3", "u4", "u5"]}
    ]


def test_the_four_are_ranked_with_the_types_a_and_b_only(capsys, layout, declared, tmp_path):
    records, data = analysed(capsys, layout, tmp_path)
    ranking = [i.split("/", 1)[1] for i in data["ranking"]]
    assert ranking == ["csv-sales-summary", "file-inventory", "inquiry-triage"]
    assert [records[r]["rank"] for r in ranking] == [1, 2, 3]
    assert data["counts"]["by_display_type"]["A"] == 2
    assert data["counts"]["by_display_type"]["B"] == 1
    assert data["counts"]["by_display_type"]["C"] == 1
    assert data["counts"]["ranked"] == 3


# --- AT-0203-07, 08 (AT-05-05, 06)


def test_a_skill_with_unknown_rights_is_d_with_no_type(capsys, layout):
    code, data, err = classify(capsys, layout)
    assert code == 0, err
    rec = {s["skill_id"].split("/", 1)[1]: s for s in data["skills"] if s["scope"] == "project"}[
        "downloaded-tool"
    ]
    assert rec["display_type"] == "D" and rec["technical_type"] is None
    assert rec["eligibility"]["status"] == "held"
    assert [b["category"] for b in rec["eligibility"]["blockers"]] == ["rights"]
    assert rec["origin"] == "unknown"


def test_before_the_declaration_even_the_csv_summary_shows_as_d(capsys, layout):
    code, data, _ = classify(capsys, layout)
    rec = {s["skill_id"].split("/", 1)[1]: s for s in data["skills"]}["csv-sales-summary"]
    assert code == 0 and rec["display_type"] == "D" and rec["origin"] == "unknown"
    assert rec["analysis"]["status"] == "not_provided" and rec["not_ranked_reason"] == "held"


def test_an_analysis_of_a_skill_whose_rights_are_unknown_is_not_accepted(capsys, layout, tmp_path):
    report = layout.scan()
    (found,) = [s for s in report["skills"] if s["relative_path"] == "downloaded-tool"]
    document = doc(skill_id=found["skill_id"], source_hash=found["content_hash"])
    path = write_doc(tmp_path, document)
    code, out, err = run_command(capsys, *classify_args(layout, "--analysis", str(path)))
    assert code == 3 and out == ""
    assert "rights_unknown" in err and found["skill_id"].split("/")[1] in err
    assert not layout.state.exists()


def test_the_injection_demo_is_d_for_safety_whatever_the_user_declares(capsys, layout):
    def demo(data):
        return {s["skill_id"].split("/", 1)[1]: s for s in data["skills"]}["prompt-injection-demo"]

    code, data, _ = classify(capsys, layout)
    before = demo(data)
    assert before["display_type"] == "D"
    safety = [b["code"] for b in before["eligibility"]["blockers"] if b["category"] == "safety"]
    assert safety == ["dynamic_command", "hooks", "broad_allowed_tools", "instruction_in_filename"]
    declare_own(layout, "personal", "prompt-injection-demo")
    code, data, _ = classify(capsys, layout)
    after = demo(data)
    assert after["origin"] == "self_authored" and after["display_type"] == "D"
    assert [b["category"] for b in after["eligibility"]["blockers"]] == ["safety"] * 4
    assert after["not_ranked_reason"] == "held"


def test_a_perfect_analysis_does_not_lift_a_safety_hold(capsys, layout, tmp_path):
    skill_id = declare_own(layout, "personal", "prompt-injection-demo")
    report = layout.scan()
    (found,) = [s for s in report["skills"] if s["skill_id"] == skill_id]
    files = found["files"]
    document = doc(
        skill_id=skill_id,
        source_hash=found["content_hash"],
        effect=5,
        verifiability=5,
        maintainability=5,
    )
    for u in document["units"]:
        u["source_refs"] = [{"file": "SKILL.md", "locator": "x"}]
    assert "SKILL.md" in files
    path = write_doc(tmp_path, document)
    code, data, err = classify(
        capsys, layout, "--analysis", str(path), "--frequency", f"{skill_id}=daily"
    )
    assert code == 0, err
    rec = [s for s in data["skills"] if s["skill_id"] == skill_id][0]
    assert rec["score"]["min"] == 100 and rec["display_type"] == "D" and rec["rank"] is None


# --- AT-0203-09, 10 (AT-05-07)


def test_without_a_stated_frequency_the_score_is_a_range(capsys, layout, declared, tmp_path):
    rec = analysed(capsys, layout, tmp_path, ("csv-sales-summary",))[0]["csv-sales-summary"]
    score = rec["score"]
    assert score["frequency"] == "unknown" and score["points"]["frequency"] is None
    assert (score["min"], score["max"]) == (70, 90) and score["band"] == "priority"


def test_a_stated_frequency_turns_the_range_into_one_number(capsys, layout, declared, tmp_path):
    csv = declared["csv-sales-summary"]
    records, _ = analysed(
        capsys, layout, tmp_path, ("csv-sales-summary",), "--frequency", f"{csv}=weekly"
    )
    score = records["csv-sales-summary"]["score"]
    assert score["frequency"] == 4 and score["min"] == score["max"] == 86


def test_a_low_effect_analysis_changes_the_band(capsys, layout, declared, tmp_path):
    records, _ = analysed(
        capsys,
        layout,
        tmp_path,
        ("csv-sales-summary",),
        effect=0,
        verifiability=0,
        maintainability=0,
    )
    rec = records["csv-sales-summary"]
    assert rec["score"]["band"] == "undetermined"  # 30..50: hold or individual
    assert rec["score"]["possible_bands"] == ["hold", "individual"]


# --- AT-0203-14: the analysis is accepted through the gate


def test_a_stale_analysis_is_not_accepted(capsys, layout, declared, tmp_path):
    document = fixture_doc(layout, "csv-sales-summary")
    document["source_hash"] = "sha256:" + "0" * 64
    path = write_doc(tmp_path, document)
    code, out, err = run_command(capsys, *classify_args(layout, "--analysis", str(path)))
    assert code == 3 and out == "" and "analysis_stale" in err


def test_editing_the_skill_after_the_analysis_makes_it_stale(capsys, layout, declared, tmp_path):
    path = write_doc(tmp_path, fixture_doc(layout, "csv-sales-summary"))
    skill_md = layout.personal / "csv-sales-summary" / "SKILL.md"
    skill_md.write_text(skill_md.read_text() + "\nOne more line.\n")
    code, out, err = run_command(capsys, *classify_args(layout, "--analysis", str(path)))
    assert code == 3 and out == ""  # the declaration went stale with the text: rights first


def test_an_analysis_of_a_derived_skill_is_not_accepted(capsys, layout, tmp_path):
    report = layout.scan()
    (found,) = [s for s in report["skills"] if s["relative_path"] == "csv-sales-scriptfy"] or [
        s for s in report["skills"] if s["relative_path"].endswith("-scriptfy")
    ]
    path = write_doc(tmp_path, doc(skill_id=found["skill_id"], source_hash=found["content_hash"]))
    code, out, err = run_command(capsys, *classify_args(layout, "--analysis", str(path)))
    assert code == 3 and "excluded" in err


# --- input errors (exit 2)


def test_bad_inputs_are_exit_2_and_print_nothing(capsys, layout, declared, tmp_path):
    good = write_doc(tmp_path, fixture_doc(layout, "csv-sales-summary"), "good.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    cases = [
        ["--analysis", str(bad)],
        ["--analysis", str(tmp_path / "missing.json")],
        ["--analysis", str(tmp_path)],
        ["--skill-id", "personal:000000000000/none"],
        ["--frequency", "nonsense"],
        ["--frequency", f"{declared['csv-sales-summary']}=often"],
        ["--frequency", "personal:000000000000/none=daily"],
        ["--analysis", str(good), "--skill-id", declared["file-inventory"]],
    ]
    before = snapshot(layout.state)
    for extra in cases:
        code, out, err = run_command(capsys, *classify_args(layout, *extra, "--format", "json"))
        assert code == 2 and out == "", (extra, err)
        assert err.startswith("scriptfy classify:")
    assert snapshot(layout.state) == before


def test_the_message_names_what_is_wrong_with_the_document(capsys, layout, declared, tmp_path):
    document = fixture_doc(layout, "csv-sales-summary")
    document["frequency"] = 5
    path = write_doc(tmp_path, document)
    code, out, err = run_command(capsys, *classify_args(layout, "--analysis", str(path)))
    assert code == 2 and "frequency" in err and str(path.name) in err


def test_a_state_dir_inside_a_scanned_folder_is_refused(capsys, layout):
    code, out, err = run_command(
        capsys, "classify", *layout.args(), "--state-dir", str(layout.personal / "state")
    )
    assert code == 2 and out == ""
    assert err.startswith("scriptfy classify:") and "--state-dir" in err


# --- comparing two analyses (AT-0203-15)


def test_two_different_analyses_wait_for_a_person(capsys, layout, declared, tmp_path):
    first = write_doc(
        tmp_path, fixture_doc(layout, "csv-sales-summary", label="model-a", effect=4), "a.json"
    )
    second = write_doc(
        tmp_path, fixture_doc(layout, "csv-sales-summary", label="model-b", effect=1), "b.json"
    )
    code, data, err = classify(capsys, layout, "--analysis", str(first), "--analysis", str(second))
    assert code == 0, err
    rec = {s["skill_id"].split("/", 1)[1]: s for s in data["skills"]}["csv-sales-summary"]
    assert rec["analysis"]["agreement"] == "disagree" and rec["analysis"]["review_required"]
    assert rec["score"] is None and rec["rank"] is None and rec["display_type"] is None
    (difference,) = rec["differences"]
    assert difference["field"] == "effect"
    assert [v["analyst"] for v in difference["values"]] == ["model-a", "model-b"]
    assert data["counts"]["review_required"] == 1
    # the person picks one analysis and runs it again
    code, data, _ = classify(capsys, layout, "--analysis", str(second))
    rec = {s["skill_id"].split("/", 1)[1]: s for s in data["skills"]}["csv-sales-summary"]
    assert code == 0 and rec["display_type"] == "A" and rec["score"]["points"]["effect"] == 4


def test_the_table_shows_the_difference_and_each_reason(capsys, layout, declared, tmp_path):
    first = write_doc(
        tmp_path, fixture_doc(layout, "csv-sales-summary", label="model-a", effect=4), "a.json"
    )
    second = write_doc(
        tmp_path, fixture_doc(layout, "csv-sales-summary", label="model-b", effect=1), "b.json"
    )
    code, out, err = run_command(
        capsys, *classify_args(layout, "--analysis", str(first), "--analysis", str(second))
    )
    assert code == 0, err
    assert "REVIEW" in out and "model-a" in out and "model-b" in out
    assert "effect is 4 of 5." in out and "effect is 1 of 5." in out
    assert "a person" in out.lower() or "human" in out.lower()


# --- AT-0203-18, 19: the output


def test_the_json_matches_the_schema_and_fits_in_16_kib(capsys, layout, declared, tmp_path):
    schema = schema_check.load_schema(
        schema_check.SCHEMA_PATH.parent / "classification.schema.json"
    )
    for rels in ((), FOUR):
        args = []
        for rel in rels:
            args += [
                "--analysis",
                str(write_doc(tmp_path, fixture_doc(layout, rel), f"{rel}.json")),
            ]
        code, out, err = run_command(capsys, *classify_args(layout, *args, "--format", "json"))
        assert code == 0, err
        assert len(out.encode()) <= 16 * 1024
        assert schema_check.errors(json.loads(out), schema) == []


def test_the_output_is_the_same_every_time(capsys, layout, declared, tmp_path):
    args = ["--analysis", str(write_doc(tmp_path, fixture_doc(layout, "inquiry-triage")))]
    first = run_command(capsys, *classify_args(layout, *args, "--format", "json"))
    second = run_command(capsys, *classify_args(layout, *args, "--format", "json"))
    one, two = json.loads(first[1]), json.loads(second[1])
    one.pop("scan_id"), two.pop("scan_id")
    assert one == two


def test_a_report_over_16_kib_is_not_printed_and_says_how_to_narrow_it(capsys, layout):
    for number in range(150):
        make_skill(layout.personal, f"extra-skill-{number:03d}")
    for fmt in ("json", "table"):
        code, out, err = run_command(capsys, *classify_args(layout, "--format", fmt))
        assert code == 8 and out == "" and "--skill-id" in err
    wanted = layout.skill_id("personal", "extra-skill-007")
    code, data, _ = run_json(capsys, *classify_args(layout, "--skill-id", wanted))
    assert code == 0 and [s["skill_id"] for s in data["skills"]] == [wanted]


def test_the_table_has_no_control_characters_and_names_the_ranking(
    capsys, layout, declared, tmp_path
):
    args = []
    for rel in FOUR:
        args += ["--analysis", str(write_doc(tmp_path, fixture_doc(layout, rel), f"{rel}.json"))]
    code, out, err = run_command(capsys, *classify_args(layout, *args))
    assert code == 0, err
    assert all(c == "\n" or c >= " " and c != "\x7f" for c in out)
    assert "Scriptfy classify" in out and "csv-sales-summary" in out
    assert "no change was made" in out.lower() or "read-only" in out.lower()


def test_classify_changes_nothing_and_creates_no_state(capsys, layout, declared, tmp_path):
    path = write_doc(tmp_path, fixture_doc(layout, "inquiry-triage"))
    before = (
        snapshot(layout.home),
        snapshot(layout.project),
        snapshot(layout.state),
        path.read_bytes(),
    )
    for extra in ([], ["--analysis", str(path)]):
        code, _, err = run_command(capsys, *classify_args(layout, *extra, "--format", "json"))
        assert code == 0, err
    after = (
        snapshot(layout.home),
        snapshot(layout.project),
        snapshot(layout.state),
        path.read_bytes(),
    )
    assert before == after


def test_nothing_is_created_when_there_are_no_ledgers_at_all(capsys, layout):
    code, _, err = run_command(capsys, *classify_args(layout, "--format", "json"))
    assert code == 0, err
    assert not layout.state.exists()


def test_the_analysis_is_taken_from_a_file_and_the_raw_text_is_not_echoed(
    capsys, layout, declared, tmp_path
):
    document = fixture_doc(layout, "csv-sales-summary")
    document["units"][0]["purpose"] = "SECRET-MARKER-TEXT"
    path = write_doc(tmp_path, document)
    code, out, err = run_command(
        capsys, *classify_args(layout, "--analysis", str(path), "--format", "json")
    )
    assert code == 0 and "SECRET-MARKER-TEXT" not in out
