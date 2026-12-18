"""AT-0411-01: the direct candidate's SKILL.md tells Claude to make the output folder (E).

STEP 04-09's launch failed because run.py does not make its ``--out`` folder and nothing told
Claude to make it. ``run.py`` must stay as it is: a ``mkdir()`` in a candidate is refused by the
static check (rule C107), so the program is not changed (D is not done). Nothing here runs the
candidate.
"""

import hashlib
import re

from tests.direct_helpers import CANDIDATE

SKILL = CANDIDATE / "SKILL.md"
RUN = CANDIDATE / "scripts" / "run.py"
RUN_SHA256 = "39713d702a9c1668493ee1e609bb847563ad1b0f1c42bac74e891f026740f180"
# ^ the bytes of STEP 04-09 (with the future import): not changed by E


def step_one() -> str:
    text = SKILL.read_text(encoding="utf-8")
    return text.split("1. ", 1)[1].split("\n2. ", 1)[0]


def test_run_py_is_not_changed_by_this_step():
    assert hashlib.sha256(RUN.read_bytes()).hexdigest() == RUN_SHA256


def test_step_one_tells_claude_to_make_the_folder_before_the_program_runs():
    one = step_one()
    assert "mkdir" in one
    assert one.index("mkdir") < one.index("python3 scripts/run.py")
    assert re.search(r"does not make", one) and "exit code 2" in one
    assert "--out <that folder>" in one


def test_the_skill_still_has_two_steps_and_one_program_line():
    text = SKILL.read_text(encoding="utf-8")
    assert text.count("python3 scripts/run.py") == 1
    assert re.findall(r"^\d+\. ", text, flags=re.MULTILINE) == ["1. ", "2. "]
    assert "request" not in text.lower() and "--input" not in text


def test_it_names_no_fixed_folder_and_no_option_of_mkdir():
    one = step_one()
    assert "mkdir -p" not in one and "/t" + "mp" not in one
    assert re.search(r"mkdir`", one) or "`mkdir " in one
