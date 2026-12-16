"""AT-0302-15, 20: the check never runs a candidate, and a candidate has no way back.

A candidate is data in this step. The check reads its files, parses its code with ``ast`` and
searches text. These tests plant a candidate whose code would leave a mark if it were run or
imported, and read the Scriptfy code that reads candidates for anything that could run one.
"""

import ast
import json
import re
from pathlib import Path

import pytest

from scriptfy import cli
from tests.conftest import REPO_ROOT
from tests.provenance_helpers import run_command, run_json
from tests.staging_helpers import CANDIDATE_SOURCE, MANIFEST, Stage, quiet, read, write

SRC = REPO_ROOT / "src" / "scriptfy"
STAGING = SRC / "staging.py"


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    s.grant_convert()
    assert quiet(s.convert_args("prepare", "--format", "json")) == 0
    s.install()
    return s


# --- AT-0302-15: nothing is run


def trap(marker: Path) -> str:
    return f"open({str(marker)!r}, 'w').write('ran')\nraise SystemExit(7)\n"


@pytest.mark.parametrize("command", ["check", "seal", "check"])
def test_a_candidate_that_would_leave_a_mark_is_never_run(capsys, stage, tmp_path, command):
    marker = tmp_path / "MARKER-code-ran"
    write(stage.folder, "scripts/run.py", trap(marker))
    run_command(capsys, *stage.convert_args(command, "--format", "json"))
    assert not marker.exists()


def test_a_candidate_with_a_decorator_or_import_time_effect_is_not_run_either(
    capsys, stage, tmp_path
):
    marker = tmp_path / "MARKER-import-ran"
    code = (
        f"import builtins\n@(lambda f: open({str(marker)!r}, 'w').write('x') or f)\n"
        "def main():\n    pass\n"
        f"class C(metaclass=type('M', (type,), {{'__init__': lambda *a: open({str(marker)!r}, 'w')}})):\n"  # noqa: E501
        "    pass\n"
    )
    write(stage.folder, "scripts/run.py", code)
    run_command(capsys, *stage.convert_args("check", "--format", "json"))
    assert not marker.exists()


def test_a_file_that_looks_like_a_python_package_is_not_imported(capsys, stage, tmp_path):
    marker = tmp_path / "MARKER-init-ran"
    write(stage.folder, "scripts/__init__.py", trap(marker))
    write(stage.folder, "sitecustomize.py", trap(marker))
    write(stage.folder, "conftest.py", trap(marker))
    code, data, _ = run_json(capsys, *stage.convert_args("check"))
    assert code == 4 and not marker.exists()
    assert any("not an allowed file" in p for p in data["problems"])


def test_the_check_never_changes_the_files_of_a_candidate(capsys, stage):
    before = {p.name: p.read_bytes() for p in stage.folder.rglob("*") if p.is_file()}
    for command in ("check", "check"):
        run_command(capsys, *stage.convert_args(command, "--format", "json"))
    after = {p.name: p.read_bytes() for p in stage.folder.rglob("*") if p.is_file()}
    assert before == after
    assert not list(stage.folder.rglob("__pycache__"))


def functions_in(path: Path) -> tuple[set[str], set[str], set[str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names, attributes, imports = set(), set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            names.add(node.func.id)
        if isinstance(node, ast.Attribute):
            attributes.add(node.attr)
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        if isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    return names, attributes, imports


def test_the_staging_code_cannot_run_or_load_anything():
    names, attributes, imports = functions_in(STAGING)
    assert not names & {"eval", "exec", "__import__", "open_code", "breakpoint"}
    assert "compile" not in names  # ast.parse is used, never compile of text for running
    assert not attributes & {
        "system", "popen", "Popen", "run", "check_output", "spawn", "execv", "execvp", "fork",
        "import_module", "load_module", "exec_module", "spec_from_file_location", "urlopen",
        "connect", "loads_code",
    }  # fmt: skip
    assert not imports & {
        "subprocess", "importlib", "runpy", "socket", "urllib", "http", "requests", "ctypes",
        "shutil", "pickle", "marshal", "imp", "code", "codeop",
    }  # fmt: skip


def test_the_staging_code_reads_no_environment_and_follows_no_link():
    text = STAGING.read_text(encoding="utf-8")
    assert "environ" not in text and "getenv" not in text
    assert "O_NOFOLLOW" in text


def test_the_cli_has_no_option_that_forces_or_falls_back():
    parser = cli.build_parser()
    options: set[str] = set()

    def walk(p):
        for action in p._actions:  # noqa: SLF001
            options.update(action.option_strings)
            for sub in getattr(action, "choices", None) or {}:
                child = action.choices[sub] if isinstance(action.choices, dict) else None
                if child is not None and hasattr(child, "_actions"):
                    walk(child)

    walk(parser)
    for word in ("force", "fallback", "fall-back", "bypass", "skip-check", "no-check", "unsafe",
                 "yes", "assume", "execute", "run"):  # fmt: skip
        assert not [o for o in options if word in o], word


# --- AT-0302-20: no way back to the original, nothing executed from the AI's output


def test_the_first_candidate_has_no_way_back_to_the_original():
    skill = (CANDIDATE_SOURCE / "SKILL.md").read_text(encoding="utf-8")
    code = (CANDIDATE_SOURCE / "scripts" / "run.py").read_text(encoding="utf-8")
    assert "allowed-tools" not in skill
    text = (skill + code).lower()
    assert "fall back" not in text and "fallback" not in text
    assert "csv-sales-summary/" not in text and ".claude" not in text
    assert "needs_ai" in code
    assert not re.search(r"needs_ai[\"']?\s*[:=]\s*True", code)


def test_the_first_candidate_has_only_standard_library_imports_and_no_dangerous_calls():
    code = (CANDIDATE_SOURCE / "scripts" / "run.py").read_text(encoding="utf-8")
    tree = ast.parse(code)
    import sys

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] in sys.stdlib_module_names, alias.name
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module.split(".")[0] in sys.stdlib_module_names
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in {"eval", "exec", "compile", "__import__"}
    assert not re.search(r"\b(subprocess|socket|urllib|ctypes|importlib|pickle)\b", code)


def test_a_manifest_cannot_carry_a_way_back(capsys, stage):
    data = json.loads(read(stage.folder, MANIFEST))
    for key in ("fallback", "on_error", "original", "run_original", "fallback_skill"):
        write(stage.folder, MANIFEST, json.dumps(data | {key: "csv-sales-summary"}))
        code, out, _ = run_command(capsys, *stage.convert_args("check", "--format", "json"))
        assert code == 4 and f"unknown key {key}" in out
