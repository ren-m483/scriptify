"""AT-0405-12, -13: the scripts of the STEP 04-05 end-to-end run keep the rules of the project.

They read the source with ``ast`` and the text. The scripts are not run here (they start Claude
Code and Docker, and need the user at the terminal).
"""

import ast
import re
import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT

FOLDER = REPO_ROOT / "docs" / "evidence" / "STEP-04-05" / "e2e"
SCRIPTS = [
    "make_cases.py",
    "world.py",
    "common.py",
    "install_candidate.py",
    "run_originals.py",
    "run_measure.py",
    "run_launch.py",
]


def source(name: str) -> str:
    return (FOLDER / name).read_text(encoding="utf-8")


def calls(name: str) -> list[ast.Call]:
    return [n for n in ast.walk(ast.parse(source(name))) if isinstance(n, ast.Call)]


def dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return node.id if isinstance(node, ast.Name) else ""


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_script_exists_and_parses(name):
    ast.parse(source(name))


@pytest.mark.parametrize("name", SCRIPTS)
def test_no_shell_no_eval_no_system(name):
    for call in calls(name):
        target = dotted(call.func)
        assert target not in {"os.system", "os.popen", "eval", "exec", "os.execv", "os.execvp"}
        for keyword in call.keywords:
            if keyword.arg == "shell":
                assert isinstance(keyword.value, ast.Constant) and keyword.value.value is False


@pytest.mark.parametrize("name", SCRIPTS)
def test_nothing_makes_an_approval_or_a_declaration_for_the_user(name):
    text = source(name)
    for forbidden in (
        "approvals.grant", "declarations.append", "declare_own", ".grant(", "approvals.consume",
        "policy.consume",
    ):  # fmt: skip
        assert forbidden not in text, forbidden
    for call in calls(name):
        if dotted(call.func) in {"cli.main", "quiet_cli", "main"}:
            for argument in call.args:
                if isinstance(argument, ast.List) and argument.elts:
                    first = argument.elts[0]
                    assert not (
                        isinstance(first, ast.Constant) and first.value in {"approve", "declare"}
                    ), "a script must not run approve or declare"


def string_constants(name: str) -> list[tuple[str, str]]:
    """(text, name of the innermost function it is in) for every string literal of the script."""
    found: list[tuple[str, str]] = []

    def visit(node: ast.AST, owner: str) -> None:
        if isinstance(node, ast.FunctionDef):
            owner = node.name
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.append((node.value, owner))
        for child in ast.iter_child_nodes(node):
            visit(child, owner)

    visit(ast.parse(source(name)), "<module>")
    return found


@pytest.mark.parametrize("name", SCRIPTS)
def test_no_real_skills_folder_and_no_permission_bypass(name):
    # The one place a script may name a .claude folder is the check that REFUSES to work in one.
    for text, owner in string_constants(name):
        if ".claude" in text.replace(".claude-plugin", ""):
            assert (name, owner) == ("world.py", "refuse_place"), (name, owner, text)
    text = source(name)
    for flag in ("--dangerously-skip-permissions", "bypassPermissions", "acceptEdits", "--yolo"):
        assert flag not in text
    for mode in re.findall(r'"--permission-mode",\s*"([^"]+)"', text):
        assert mode == "dontAsk"


def test_the_budget_is_six_dollars_in_all_and_thirty_cents_a_session():
    for name in ("run_measure.py", "run_originals.py", "run_launch.py"):
        text = source(name)
        assert re.search(r"BUDGET_TOTAL\s*=\s*6\.0\b", text), name
    assert re.search(r"BUDGET_SESSION\s*=\s*0\.30\b", source("run_measure.py"))
    assert re.search(r"BUDGET_SESSION\s*=\s*0\.30\b", source("run_launch.py"))


def test_the_launch_shows_the_user_what_runs_on_the_host_and_asks_first():
    text = source("run_launch.py")
    assert "--i-approve-one-host-run" in text  # the user's own word on the command line
    assert "--plugin-dir" in text and "--setting-sources" in text
    assert "--no-session-persistence" in text and "--tools" in text


def test_only_the_launch_loads_a_plugin_folder_into_a_session():
    for name in ("make_cases.py", "world.py", "run_originals.py", "run_measure.py"):
        assert "--plugin-dir" not in source(name), name


def test_the_launch_refuses_without_the_users_flag_and_starts_nothing(tmp_path):
    """Run for real: without ``--i-approve-one-host-run`` it exits 2 before it reads any world."""
    done = subprocess.run(  # noqa: S603 - fixed argv; the script returns before it starts anything
        [
            sys.executable,
            "-I",
            str(FOLDER / "run_launch.py"),
            "claude",
            "--world",
            str(tmp_path / "none"),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert done.returncode == 2, done.stderr
    assert "--i-approve-one-host-run" in done.stderr and "outside the container" in done.stderr
    assert not (tmp_path / "none").exists()
