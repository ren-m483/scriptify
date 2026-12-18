"""AT-0412-02: the scripts of the STEP 04-12 measurement keep the rules of the project.

They read the source with ``ast`` and the text. The scripts are not run here (they start Claude
Code and Docker, and need the user at the terminal); ``tests/unit/test_remeasure_tools_0412.py``
runs the session builder with the Claude call replaced.
"""

import ast
import re

import pytest

from tests.conftest import REPO_ROOT

FOLDER = REPO_ROOT / "docs" / "evidence" / "STEP-04-12" / "e2e"
SCRIPTS = [
    "make_plan.py",
    "world.py",
    "common.py",
    "install_candidate.py",
    "wrappers.py",
    "sessions.py",
    "run_originals.py",
    "run_measure.py",
]
SUBPROCESS_USERS = {"sessions.py"}  # the one place that starts Claude Code


def source(name: str) -> str:
    return (FOLDER / name).read_text(encoding="utf-8")


def tree(name: str) -> ast.AST:
    return ast.parse(source(name))


def calls(name: str) -> list[ast.Call]:
    return [n for n in ast.walk(tree(name)) if isinstance(n, ast.Call)]


def dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return node.id if isinstance(node, ast.Name) else ""


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_script_exists_and_parses(name):
    tree(name)


@pytest.mark.parametrize("name", SCRIPTS)
def test_no_shell_no_eval_no_system(name):
    for call in calls(name):
        target = dotted(call.func)
        assert target not in {"os.system", "os.popen", "eval", "exec", "os.execv", "os.execvp"}
        for keyword in call.keywords:
            if keyword.arg == "shell":
                assert isinstance(keyword.value, ast.Constant) and keyword.value.value is False


@pytest.mark.parametrize("name", SCRIPTS)
def test_only_the_session_builder_starts_a_program(name):
    started = [dotted(c.func) for c in calls(name) if dotted(c.func).startswith("subprocess.")]
    if name in SUBPROCESS_USERS:
        assert started == ["subprocess.run"]  # Claude Code itself, an argument list
    else:
        assert started == [], (name, started)


@pytest.mark.parametrize("name", SCRIPTS)
def test_nothing_makes_an_approval_or_a_declaration_for_the_user(name):
    text = source(name)
    for forbidden in (
        "approvals.grant", "declarations.append", "declare_own", ".grant(", "approvals.consume",
        "policy.consume",
    ):  # fmt: skip
        assert forbidden not in text, forbidden
    for call in calls(name):
        if dotted(call.func) in {"cli.main", "quiet_cli"}:
            for argument in call.args:
                if isinstance(argument, ast.List) and argument.elts:
                    first = argument.elts[0]
                    assert not (
                        isinstance(first, ast.Constant) and first.value in {"approve", "declare"}
                    ), "a script must not run approve or declare"


@pytest.mark.parametrize("name", SCRIPTS)
def test_no_real_skills_folder_and_no_permission_bypass(name):
    for node in ast.walk(tree(name)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value.replace(".claude-plugin", "")
            assert ".claude" not in text or "refuse" in name, (name, node.value[:60])
    text = source(name)
    for flag in ("--dangerously-skip-permissions", "bypassPermissions", "acceptEdits", "--yolo"):
        assert flag not in text
    for mode in re.findall(r'"--permission-mode",\s*"([^"]+)"', text):
        assert mode == "dontAsk"


def test_no_script_loads_a_plugin_folder_or_a_setting_into_a_session():
    for name in SCRIPTS:
        text = source(name)
        assert "--plugin-dir" not in text, name
    text = source("sessions.py")
    assert '"--setting-sources", "project"' in text and "--strict-mcp-config" in text
    assert "--no-session-persistence" in text and "--disable-slash-commands" in text


def test_the_budget_is_eight_dollars_in_all_fifty_and_thirty_cents_a_session():
    text = source("common.py")
    assert re.search(r"BUDGET_TOTAL\s*=\s*8\.0\b", text)
    assert re.search(r'BUDGET_SESSION\s*=\s*\{"original":\s*0\.50,\s*"candidate":\s*0\.30\}', text)
    for name in ("run_measure.py", "run_originals.py"):
        assert "BUDGET_TOTAL" in source(name) and "session_cap" in source(name), name


def test_both_versions_get_the_same_tools_and_a_bash_for_one_program_only():
    text = source("sessions.py")
    assert 'TOOLS = ("Bash", "Read", "Write")' in text
    assert text.count("Bash({launcher} *)") == 1  # one rule for both versions
    assert "Bash(*)" not in text and 'f"Bash(' in text
    assert re.search(r"Read\(/\{session\}/\*\*\)", text) and re.search(
        r"Edit\(/\{session\}/\*\*\)", text
    )


def test_the_launchers_are_written_outside_the_sessions_folder():
    text = source("sessions.py")
    assert 'work / "bin"' in text and 'work / "sessions"' in text
    assert "S_IRUSR | stat.S_IXUSR" in text  # read and run for the owner, not writable


def test_the_wrappers_are_the_only_way_the_candidate_or_a_script_runs():
    text = source("wrappers.py")
    assert "runner.execute" in text
    for banned in ("import subprocess", "os.system", "importlib", "runpy", "exec(", "eval("):
        assert banned not in text, banned


def test_the_wrappers_say_they_never_run_on_the_host():
    text = source("wrappers.py")
    assert "never run" in text.lower() or "never runs" in text.lower() or "not run" in text
    assert "EXIT_NOT_RUN" in text


def test_the_session_builder_allows_no_mkdir_and_no_other_bash_rule_than_the_launcher():
    text = source("sessions.py")
    assert "Bash(mkdir" not in text and "mkdir -p" not in text and "Bash(*)" not in text
    assert text.count("Bash(") == text.count('f"Bash({launcher} *)"') + text.count("Bash(*)")
    assert text.count('f"Bash({launcher} *)"') == 1


def test_the_harness_never_makes_the_output_folder_of_a_session():
    """``run_measure.py`` makes the folder of its own report; that is another ``out``."""
    for name in ("sessions.py", "wrappers.py"):
        receivers = [
            ast.unparse(n.func)
            for n in ast.walk(tree(name))
            if isinstance(n, ast.Call) and dotted(n.func).endswith(".mkdir")
        ]
        assert "out.mkdir" not in receivers, name


def test_the_candidate_prompt_no_longer_says_that_the_program_makes_its_output_folder():
    assert "makes its own output folder" not in source("sessions.py")
