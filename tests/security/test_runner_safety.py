"""AT-0304-17, 18: the runner starts docker and nothing else, and nothing runs on the host.

These tests read the modules' own source with ``ast``. They show that the only program the
runner starts is the one found as ``docker``, that no code the candidate wrote is imported,
evaluated or run by Scriptfy, and that no other module of Scriptfy starts a process for a
candidate. A passing run is never a permission (``security.execution_allowed`` stays False).
"""

import ast

import pytest

from scriptfy import approvals, runner, security
from tests.conftest import REPO_ROOT

SRC = REPO_ROOT / "src" / "scriptfy"
RUNNER = SRC / "runner.py"
PURE = (
    "schema.py", "casecheck.py", "isolated_run.py", "validation.py", "validation_ledger.py",
    "benchmark.py", "benchmark_ledger.py", "deployment.py", "deploy_ledger.py",
)  # fmt: skip
BANNED_CALLS = {"eval", "exec", "compile", "__import__", "breakpoint", "input"}
BANNED_NAMES = {
    "importlib", "runpy", "pty", "ctypes", "multiprocessing", "socket", "pickle", "marshal",
    "shell", "system", "popen", "spawn", "execv", "execve", "fork", "forkpty", "posix_spawn",
}  # fmt: skip


def tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def imports(path) -> set[str]:
    found = set()
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add((node.module or "").split(".")[0])
    return found


def names(path) -> set[str]:
    found = set()
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            found |= {a.name for a in node.names}
    return found


def calls(path):
    return [n for n in ast.walk(tree(path)) if isinstance(n, ast.Call)]


# --- the runner


def test_the_runner_imports_only_what_it_needs_to_drive_docker():
    assert imports(RUNNER) == {
        "contextlib", "dataclasses", "json", "os", "pathlib", "re", "shutil", "stat",
        "subprocess", "threading", "time", "uuid",
    }  # fmt: skip


def test_the_runner_never_evaluates_imports_or_forks():
    for call in calls(RUNNER):
        if isinstance(call.func, ast.Name):
            assert call.func.id not in BANNED_CALLS, call.func.id
    assert not names(RUNNER) & BANNED_NAMES


def test_only_two_calls_start_a_process_and_both_start_the_docker_binary():
    started = [
        c
        for c in calls(RUNNER)
        if isinstance(c.func, ast.Attribute)
        and isinstance(c.func.value, ast.Name)
        and c.func.value.id == "subprocess"
        and c.func.attr not in {"TimeoutExpired"}
    ]
    assert sorted(c.func.attr for c in started) == ["Popen", "run"]
    for call in started:
        first = call.args[0]
        assert isinstance(first, ast.List) and isinstance(first.elts[0], ast.Name)
        assert first.elts[0].id == "binary"  # the path ``docker_binary`` found for ``docker``
        assert isinstance(first.elts[1], ast.Starred)  # then an argument list, never a string
        assert not any(k.arg == "shell" for k in call.keywords)
        assert not any(k.arg == "executable" for k in call.keywords)
        assert any(k.arg == "env" for k in call.keywords)  # never the caller's whole environment
        assert any(k.arg == "stdin" for k in call.keywords)


def test_the_binary_comes_only_from_a_path_search_for_docker():
    text = RUNNER.read_text(encoding="utf-8")
    assert text.count("shutil.which(") == 1 and text.count('shutil.which("docker"') == 1
    for forbidden in ("sys.executable", "os.system", "shell=True", "/bin/sh", "bash"):
        assert forbidden not in text, forbidden


def test_the_runner_has_no_way_to_run_a_candidate_without_docker():
    """There is no function whose job is to start the candidate's command on the host."""
    functions = {n.name for n in ast.walk(tree(RUNNER)) if isinstance(n, ast.FunctionDef)}
    assert not functions & {"run_local", "run_host", "run_direct", "fallback", "execute_local"}
    assert not any("local" in name or "direct" in name for name in functions)


def test_the_candidate_text_is_only_ever_written_to_files_never_run_by_the_runner():
    for call in calls(RUNNER):
        if isinstance(call.func, ast.Name):
            assert call.func.id not in {"exec", "eval", "compile"}
        if isinstance(call.func, ast.Attribute):
            assert call.func.attr not in {"import_module", "load_module", "exec_module"}
    assert "O_EXCL" in RUNNER.read_text(encoding="utf-8")  # files are created, never replaced


def test_the_fixed_probe_program_is_valid_python_and_has_no_placeholder():
    assert ast.parse(runner.PROBE).body  # a fixed text, not a template filled from anything
    assert "{input}" not in runner.PROBE and "%s" not in runner.PROBE


# --- the modules that judge the results start nothing


@pytest.mark.parametrize("name", PURE)
def test_the_judging_modules_start_no_process_and_open_no_socket(name):
    path = SRC / name
    assert not imports(path) & {
        "subprocess",
        "socket",
        "os",
        "importlib",
        "runpy",
        "ctypes",
        "pty",
        "multiprocessing",
        "urllib",
        "http",
        "shutil",
    }
    for call in calls(path):
        if isinstance(call.func, ast.Name):
            assert call.func.id not in BANNED_CALLS | {"open"}, (name, call.func.id)
    assert not names(path) & BANNED_NAMES


def test_a_pattern_that_could_hang_the_host_is_refused_not_matched():
    """Patterns are matched on the host against what a candidate wrote (see ``pattern_problem``)."""
    from scriptfy import schema

    assert schema.unsupported({"type": "string", "pattern": "(a+)+$"}) is not None


# --- only runner.py and the modules that call it may start a process for a candidate


def test_no_other_module_of_scriptfy_starts_a_process():
    starters = []
    for path in sorted(SRC.glob("*.py")):
        # STEP 04-09: ``hostpython.py`` starts one program, ``python3 -I -c <version>``, to learn
        # the version of the python3 of this computer (never a candidate). It is held to that by
        # ``test_hostpython_is_the_only_other_module_that_starts_a_process`` below and by
        # ``tests/unit/test_min_python.py``; every other module is still held to this test.
        if path.name in ("runner.py", "hostpython.py"):
            continue
        if imports(path) & {"subprocess", "multiprocessing", "pty"}:
            starters.append(path.name)
        for call in calls(path):
            if isinstance(call.func, ast.Attribute) and call.func.attr in {
                "system",
                "popen",
                "execv",
                "execve",
                "spawn",
            }:
                starters.append(path.name)
    assert starters == [], starters


def test_hostpython_is_the_only_other_module_that_starts_a_process():
    starters = sorted(
        path.name for path in SRC.glob("*.py") if imports(path) & {"subprocess", "multiprocessing"}
    )
    assert starters == ["hostpython.py", "runner.py"]
    text = (SRC / "hostpython.py").read_text(encoding="utf-8")
    assert text.count("subprocess.run(") == 1 and "Popen" not in text
    for forbidden in (
        "shell",
        "os.system",
        "os.popen",
        "exec(",
        "eval(",
        "importlib",
        "sys.executable",
    ):
        assert forbidden not in text, forbidden
    # what it starts: the python3 found on an absolute PATH folder, asked for its version only
    assert '"-I", "-c", CODE' in text and "env={" in text and "stdin=subprocess.DEVNULL" in text
    assert text.count("shutil.which(") == 1 and 'shutil.which("python3"' in text


def test_only_the_cli_and_the_runs_module_use_the_runner():
    users = sorted(
        path.name
        for path in SRC.glob("*.py")
        if path.name != "runner.py" and "runner" in names(path) | imports(path)
    )
    assert users == ["cli.py", "isolated_run.py"]


def test_the_approval_modules_never_read_the_runner_or_start_anything():
    for name in ("policy.py", "approvals.py", "approve.py"):
        path = SRC / name
        assert "runner" not in names(path) | imports(path), name
        assert not imports(path) & {"subprocess", "socket"}, name


# --- a pass is never a permission


def test_validate_is_a_one_time_approval_and_the_static_report_still_denies_execution():
    assert "validate" in approvals.GRANTABLE
    from tests.unit.test_security import PLAN

    analysis = security.analyze({"scripts/run.py": "print(1)\n"}, PLAN)
    assert security.report(analysis, PLAN)["execution_allowed"] is False


def test_the_run_report_never_claims_a_host_run():
    from scriptfy import reporting

    body = {
        "stopped": {"code": "x", "message": "m"}, "approval": {"consumed": False},
        "next_steps": [],
    }  # fmt: skip
    text = reporting.convert_run_table(body)
    assert "Nothing was run on this computer" in text
