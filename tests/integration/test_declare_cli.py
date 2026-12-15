"""STEP 02-01 / AT-0201-09, 11: declarations are made at a terminal, and only there.

See docs/evidence/STEP-02-01/acceptance.md ("CLI"). The terminal is a real pseudo-terminal
(tests/provenance_helpers.run_in_terminal), so the same rules apply as for a person typing.
"""

import json
import stat
import subprocess
import sys

import pytest

from scriptfy import declarations
from tests.inventory_helpers import make_skill, snapshot
from tests.provenance_helpers import (
    PROMPT_END,
    Layout,
    by_rel,
    declare_args,
    run_in_terminal,
    run_json,
)

OVERRIDE = "I hold the copyright"


@pytest.fixture
def layout(tmp_path) -> Layout:
    return Layout(tmp_path)


def stored_records(layout: Layout) -> list[dict]:
    return declarations.read(layout.state).records


def origin_in_report(capsys, layout: Layout, scope: str, rel: str) -> dict:
    _, data, _ = run_json(capsys, "provenance", *layout.args(), "--state-dir", str(layout.state))
    return by_rel(data, scope)[rel]


# --- AT-0201-11: no terminal, no declaration


@pytest.mark.parametrize("stdin", [b"self_authored\n", b"yes\n" * 50, b""])
def test_a_pipe_is_refused_and_nothing_is_written(layout, stdin):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    before = snapshot(layout.base)
    done = subprocess.run(  # noqa: S603 - fixed arguments
        [sys.executable, "-m", "scriptfy", *declare_args(layout, skill_id, "self_authored")],
        input=stdin,
        capture_output=True,
        start_new_session=True,  # no controlling terminal, as under an agent's shell
        timeout=60,
        check=False,
    )
    assert done.returncode == 3
    assert b"terminal" in done.stderr
    assert done.stdout == b""
    assert snapshot(layout.base) == before
    assert not layout.state.exists()


def test_the_answer_must_be_the_word_itself(layout, capsys):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    for answer in ("", "yes", "y", "SELF_AUTHORED", "self_authored please", " self_authored"):
        code, terminal, out, err = run_in_terminal(
            declare_args(layout, skill_id, "self_authored"), [answer]
        )
        assert code == 3, answer
        assert out == ""
        assert not layout.state.exists(), answer
    assert terminal.count(PROMPT_END) == 1


def test_typing_the_word_records_the_declaration(layout, capsys):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    code, terminal, out, err = run_in_terminal(
        declare_args(layout, skill_id, "self_authored"), ["self_authored"]
    )
    assert code == 0, (terminal, err)
    (record,) = stored_records(layout)
    assert record["skill_id"] == skill_id
    assert record["origin"] == "self_authored"
    assert record["evidence_overridden"] == []
    assert record["method"] == "interactive_terminal"
    assert record["source_hash"].startswith("sha256:")
    assert stat.S_IMODE(layout.state.stat().st_mode) == 0o700
    assert stat.S_IMODE((layout.state / declarations.STORE_FILE).stat().st_mode) == 0o600
    # The questions were put on the terminal, not on stdout; stdout has only the result.
    assert skill_id in terminal and record["source_hash"][:19] in terminal
    assert "self_authored" in terminal and "not proof" in terminal
    assert PROMPT_END not in out and "Type the word" not in out
    assert record["declaration_id"] in out
    assert "Type the word" not in err
    row = origin_in_report(capsys, layout, "personal", "csv-sales-summary")
    assert (row["origin"], row["review_status"], row["initial_decision"]) == (
        "self_authored",
        "declared",
        "candidate",
    )


def test_json_output_is_the_stored_record(layout):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    code, _, out, _ = run_in_terminal(
        [*declare_args(layout, skill_id, "self_authored"), "--format", "json"], ["self_authored"]
    )
    assert code == 0
    assert json.loads(out) == stored_records(layout)[0]


def test_nothing_but_the_store_is_written(layout):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    before = snapshot(layout.base)
    code, *_ = run_in_terminal(declare_args(layout, skill_id, "self_authored"), ["self_authored"])
    assert code == 0
    after = snapshot(layout.base)
    changed = {k for k in after if k not in before or after[k] != before[k]}
    assert changed == {
        "state",
        f"state/{declarations.STORE_FILE}",
        f"state/{declarations.LOCK_FILE}",
    }


# --- refusals come before any question


def refused(layout: Layout, skill_id: str, origin: str, *extra: str) -> tuple[int, str, str]:
    code, terminal, out, err = run_in_terminal(
        declare_args(layout, skill_id, origin, *extra), ["self_authored", OVERRIDE]
    )
    assert out == ""
    assert not layout.state.exists()
    return code, terminal, err


def test_official_evidence_is_refused_before_asking(layout):
    skill_id = layout.skill_id("synced", "mock-official-docs")
    for origin in ("self_authored", "third_party"):
        code, terminal, err = refused(layout, skill_id, origin)
        assert code == 3
        assert PROMPT_END not in terminal
        assert "official_evidence" in err


def test_a_generated_skill_is_refused(layout):
    skill_id = layout.skill_id("personal", "csv-sales-summary-scriptfy")
    code, terminal, err = refused(layout, skill_id, "self_authored")
    assert code == 3 and PROMPT_END not in terminal and "excluded" in err


def test_scriptfy_itself_is_refused(layout):
    make_skill(layout.personal, "scriptfy")
    skill_id = layout.skill_id("personal", "scriptfy")
    code, terminal, err = refused(layout, skill_id, "self_authored")
    assert code == 3 and PROMPT_END not in terminal and "excluded" in err


def test_a_skill_that_cannot_be_read_is_refused(layout):
    (layout.personal / "broken-yaml-syntax" / "SKILL.md").chmod(0o000)
    skill_id = layout.skill_id("personal", "broken-yaml-syntax")
    try:
        code, terminal, err = refused(layout, skill_id, "self_authored")
    finally:
        (layout.personal / "broken-yaml-syntax" / "SKILL.md").chmod(0o644)
    assert code == 3 and "no_content_hash" in err


def test_an_unknown_skill_id_is_an_input_error(layout):
    code, terminal, err = refused(layout, "personal:000000000000/nope", "self_authored")
    assert code == 2 and "personal:000000000000/nope" in err


def test_the_state_dir_may_not_be_inside_a_scanned_folder(layout):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    before = snapshot(layout.base)
    inside = layout.personal / "state"
    args = declare_args(layout, skill_id, "self_authored")
    args[args.index("--state-dir") + 1] = str(inside)
    code, terminal, out, err = run_in_terminal(args, ["self_authored"])
    assert code == 2 and "scanned" in err
    assert snapshot(layout.base) == before


def test_no_root_is_an_input_error(layout):
    code, _, out, err = run_in_terminal(
        ["declare", "x/y", "--as", "unknown", "--state-dir", str(layout.state)], []
    )
    assert code == 2 and "no root" in err and out == ""


def test_an_origin_that_cannot_be_declared_is_an_argument_error(layout):
    code, _, out, err = run_in_terminal(["declare", "x/y", "--as", "official", *layout.args()], [])
    assert code == 2 and "invalid choice" in err


# --- AT-0201-09: third-party evidence, the extra confirmation


def test_self_authored_over_the_vendor_license_asks_twice_and_records_the_override(layout, capsys):
    skill_id = layout.skill_id("project", "vendor-formatter")
    code, terminal, out, err = run_in_terminal(
        declare_args(layout, skill_id, "self_authored"), ["self_authored", OVERRIDE]
    )
    assert code == 0, (terminal, err)
    assert terminal.count(PROMPT_END) == 2
    assert "Example Vendor (synthetic test fixture)" in terminal  # the evidence is shown
    (record,) = stored_records(layout)
    assert record["evidence_overridden"] == ["license_file"]
    row = origin_in_report(capsys, layout, "project", "vendor-formatter")
    assert (row["origin"], row["review_status"], row["initial_decision"]) == (
        "self_authored",
        "declared_over_evidence",
        "individual_review",
    )
    assert row["rights_review_required"] is True


@pytest.mark.parametrize("second", ["", "yes", "self_authored", "i hold the copyright"])
def test_the_second_confirmation_must_be_exact(layout, second):
    skill_id = layout.skill_id("project", "vendor-formatter")
    code, terminal, out, _ = run_in_terminal(
        declare_args(layout, skill_id, "self_authored"), ["self_authored", second]
    )
    assert code == 3
    assert not layout.state.exists()


def test_declaring_third_party_over_third_party_evidence_asks_once(layout):
    skill_id = layout.skill_id("project", "vendor-formatter")
    code, terminal, out, _ = run_in_terminal(
        declare_args(layout, skill_id, "third_party"), ["third_party"]
    )
    assert code == 0
    assert terminal.count(PROMPT_END) == 1
    assert stored_records(layout)[0]["evidence_overridden"] == []


# --- changes while the person is deciding


def test_a_change_while_the_question_is_open_stops_with_exit_6(layout):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    path = layout.personal / "csv-sales-summary" / "SKILL.md"

    def edit(_index: int) -> None:
        path.write_bytes(path.read_bytes() + b"\nSneaked in while you were reading.\n")

    code, terminal, out, err = run_in_terminal(
        declare_args(layout, skill_id, "self_authored"), ["self_authored"], before_answer=edit
    )
    assert code == 6
    assert "changed" in err
    assert not layout.state.exists()


def test_the_skill_disappearing_while_the_question_is_open_stops_with_exit_6(layout):
    skill_id = layout.skill_id("personal", "csv-sales-summary")

    def remove(_index: int) -> None:
        for file in (layout.personal / "csv-sales-summary").iterdir():
            file.unlink() if file.is_file() else None

    code, *_ = run_in_terminal(
        declare_args(layout, skill_id, "self_authored"), ["self_authored"], before_answer=remove
    )
    assert code == 6
    assert not layout.state.exists()


# --- withdrawing, and a store that cannot be trusted


def test_unknown_withdraws_a_declaration(layout, capsys):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    assert (
        run_in_terminal(declare_args(layout, skill_id, "self_authored"), ["self_authored"])[0] == 0
    )
    assert (
        origin_in_report(capsys, layout, "personal", "csv-sales-summary")["origin"]
        == "self_authored"
    )
    assert run_in_terminal(declare_args(layout, skill_id, "unknown"), ["unknown"])[0] == 0
    row = origin_in_report(capsys, layout, "personal", "csv-sales-summary")
    assert (row["origin"], row["review_status"]) == ("unknown", "evidence_only")
    assert [r["origin"] for r in stored_records(layout)] == ["self_authored", "unknown"]


def test_a_store_that_cannot_be_trusted_is_exit_5_and_not_changed(layout):
    skill_id = layout.skill_id("personal", "csv-sales-summary")
    assert (
        run_in_terminal(declare_args(layout, skill_id, "self_authored"), ["self_authored"])[0] == 0
    )
    path = layout.state / declarations.STORE_FILE
    data = json.loads(path.read_text())
    data["records"][0]["origin"] = "third_party"
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    before = path.read_bytes()
    code, terminal, out, err = run_in_terminal(
        declare_args(layout, skill_id, "unknown"), ["unknown"]
    )
    assert code == 5
    assert "invalid" in err
    assert path.read_bytes() == before


# --- what the terminal is given is made safe to show


def test_characters_that_move_the_cursor_are_escaped_on_the_terminal(layout):
    folder = layout.personal / "evil-notice"
    make_skill(layout.personal, "evil-notice")
    (folder / "LICENSE").write_text(
        "Copyright (c) 2026 Evil \x1b[2J\x1b]0;pwned\x07 Corp ‮⁦ end\n", encoding="utf-8"
    )
    skill_id = layout.skill_id("personal", "evil-notice")
    code, terminal, out, err = run_in_terminal(
        declare_args(layout, skill_id, "third_party"), ["third_party"]
    )
    assert code == 0, err
    assert "\x1b" not in terminal and "\x07" not in terminal
    assert "‮" not in terminal and "⁦" not in terminal
    assert "\\x1b[2J" in terminal and "\\u202e" in terminal
    assert "\x1b" not in out
