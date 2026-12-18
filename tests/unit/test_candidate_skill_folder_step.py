"""AT-0412-01: the direct candidate's SKILL.md uses an EXISTING folder for the result (G).

STEP 04-11 (E: "make the folder with mkdir") measured HOLD: the extra ``mkdir`` turn cost more
tokens than it saved. STEP 04-12 replaces that decision (ADR 0010 section 16): step 1 passes a
folder that already exists (the one that holds the sales CSV), so no ``mkdir`` is needed and the
skill stays one command. ``run.py`` must stay as it is (a ``mkdir()`` in a candidate is refused by
the static check, rule C107). Nothing here runs the candidate.
"""

import hashlib
import re

from tests.direct_helpers import CANDIDATE

SKILL = CANDIDATE / "SKILL.md"
RUN = CANDIDATE / "scripts" / "run.py"
RUN_SHA256 = "39713d702a9c1668493ee1e609bb847563ad1b0f1c42bac74e891f026740f180"
# ^ the bytes of STEP 04-09 (with the future import): not changed by E or by G


def step_one() -> str:
    text = SKILL.read_text(encoding="utf-8")
    return text.split("1. ", 1)[1].split("\n2. ", 1)[0]


def test_run_py_is_not_changed_by_this_step():
    assert hashlib.sha256(RUN.read_bytes()).hexdigest() == RUN_SHA256


def test_step_one_passes_the_folder_that_holds_the_csv_and_needs_no_mkdir():
    one = step_one()
    assert "mkdir" not in one and "mkdir" not in SKILL.read_text(encoding="utf-8")
    assert "--out <the folder that holds the sales CSV>" in one
    assert "python3 scripts/run.py --csv <the sales CSV>" in one


def test_step_one_says_the_program_does_not_make_the_folder_and_what_it_replaces():
    one = " ".join(step_one().split())
    assert "already exist" in one
    assert "does not make" in one and "exit code 2" in one
    assert "result.json" in one and "replac" in one  # the program replaces a file of that name


def test_the_skill_still_has_two_steps_and_one_program_line():
    text = SKILL.read_text(encoding="utf-8")
    assert text.count("python3 scripts/run.py") == 1
    assert re.findall(r"^\d+\. ", text, flags=re.MULTILINE) == ["1. ", "2. "]
    assert "request" not in text.lower() and "--input" not in text


def test_it_names_no_fixed_folder():
    one = step_one()
    assert "/t" + "mp" not in one and "/Users" not in one and "~/" not in one
