"""AT-0303-15, 16, 20: the static check reads text only, and a pass is never a permission.

``scriptfy.security`` must not run, import or evaluate what it is given. These tests look at its
own source (with ``ast``) and give it programs that would leave a mark if anything ran them.
"""

import ast
import sys

import pytest

from scriptfy import approvals, security
from tests.conftest import REPO_ROOT
from tests.unit.test_security import PLAN, RUN

SRC = REPO_ROOT / "src" / "scriptfy"
SECURITY = SRC / "security.py"


def tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


# --- AT-0303-15: it reads text only


def test_the_module_imports_only_what_it_needs_to_read_text():
    found = set()
    for node in ast.walk(tree(SECURITY)):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add((node.module or "").split(".")[0])
    assert found == {"__future__", "ast", "io", "re", "sys", "tokenize", "unicodedata", "warnings"}


def test_the_module_calls_nothing_that_runs_opens_or_reads_the_surroundings():
    banned_names = {"eval", "exec", "__import__", "open", "input", "breakpoint"}
    for node in ast.walk(tree(SECURITY)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in banned_names, node.func.id
        if isinstance(node, ast.Attribute):
            assert node.attr not in {"system", "popen", "environ", "getenv", "read_text"}
    used = names_used(SECURITY)
    assert not used & {"environ", "getenv", "subprocess", "importlib", "pathlib", "socket", "os"}


def test_compile_is_used_once_only_to_find_syntax_errors():
    module = tree(SECURITY)
    calls = [
        n
        for n in ast.walk(module)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "compile"
    ]
    assert len(calls) == 1
    call = calls[0]
    assert [a.value for a in call.args[2:3]] == ["exec"]
    # the result is a bare expression statement: the code object is thrown away, never run
    statements = [n for n in ast.walk(module) if isinstance(n, ast.Expr) and n.value is call]
    assert len(statements) == 1


def test_nothing_in_the_candidate_runs_or_is_imported(tmp_path, capsys):
    mark = tmp_path / "mark.txt"
    before = set(sys.modules)
    sources = [
        f"open({str(mark)!r}, 'w').write('ran')\n",
        f"import pathlib\npathlib.Path({str(mark)!r}).write_text('ran')\n",
        "import antigravity\n",
        "import this\n",
        "raise SystemExit(7)\n",
        "import sys\nsys.exit(3)\n",
        "print('printed by the candidate')\n",
        "class Boom:\n    def __del__(self):\n        raise RuntimeError\nBoom()\n",
        "x = 1 / 0\n",
        "while True:\n    pass\n",
        "import zzz_not_installed_module\n",
        "def f():\n    return f()\nf()\n",
    ]
    for source in sources:
        result = security.analyze({RUN: source}, PLAN)
        assert isinstance(result["findings"], list)
    assert not mark.exists()
    assert capsys.readouterr().out == ""
    new = set(sys.modules) - before
    assert not ({"antigravity", "this", "zzz_not_installed_module"} & new)
    assert not [m for m in new if m.startswith("zzz")]


def test_a_candidate_can_not_reach_the_checker_through_its_own_source():
    # texts are only ever read as strings
    with pytest.raises(TypeError):
        security.analyze({RUN: ["import os"]}, PLAN)
    with pytest.raises(TypeError):
        security.analyze({1: "x = 1"}, PLAN)


# --- AT-0303-16: a pass is not a permission


def test_execution_allowed_is_only_ever_the_literal_false():
    values = []
    for node in ast.walk(tree(SECURITY)):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == "execution_allowed":
                    values.append(value)
    assert len(values) == 1
    assert isinstance(values[0], ast.Constant) and values[0].value is False


def names_used(path) -> set[str]:
    """Every imported module, name and attribute in the code (not in docstrings or comments)."""
    found = set()
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            found |= {node.module or "", *(a.name for a in node.names)}
        elif isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
    return found


def test_no_gate_reads_the_static_result():
    for name in ("policy.py", "approvals.py", "approve.py", "plan.py", "rights.py"):
        used = names_used(SRC / name)
        assert not used & {"security", "static", "execution_allowed", "analyze"}, name


def test_the_cli_only_shows_the_static_result():
    module = tree(SRC / "cli.py")
    assert "security" not in names_used(SRC / "cli.py")
    assert "execution_allowed" not in (SRC / "cli.py").read_text(encoding="utf-8")
    holders = set()
    for function in ast.walk(module):
        if isinstance(function, ast.FunctionDef):
            for node in ast.walk(function):
                if isinstance(node, ast.Constant) and node.value == "static":
                    holders.add(function.name)
    assert holders == {"_check_body"}  # the one place the check body carries the report


def test_no_approval_to_run_a_candidate_outside_the_runner_or_to_deploy_can_be_made():
    # STEP 03-04 made `validate` (a run in the isolated runner only) grantable; STEP 04-03 made
    # `deploy` (a first application under an alias in a test root) grantable; STEP 04-04 made
    # `rollback` (taking an application away, or bringing the previous one back) grantable; the
    # rest stay shut.
    assert set(approvals.GRANTABLE) == {
        "analyze",
        "plan",
        "convert",
        "validate",
        "deploy",
        "rollback",
    }
    for operation in ("benchmark", "all", "run"):
        assert operation not in approvals.GRANTABLE


def test_the_report_of_a_pass_still_says_it_is_not_a_permission():
    report = security.report(security.analyze({RUN: "x = 1\nprint(x)\n"}, PLAN), PLAN)
    assert report["verdict"] == "pass" and report["execution_allowed"] is False
    assert any("not permission to run" in limit for limit in report["limits"])


# --- AT-0303-20: hostile input


@pytest.mark.parametrize(
    "texts",
    [
        {RUN: "x = 1\n" * 20000},
        {f"f{i}.md": "# " + "x" * 1000 for i in range(200)},
        {RUN: "import os\n" * 20000},
        {RUN: "‮" * 100000},
        {RUN: "á" * 50000},
        {"requirements.lock": "x==1 --hash=sha256:" + "a" * 64 + "\n" * 50000},
        {"requirements.lock": "\\\n" * 50000},
        {RUN: "# " + "ghp_" * 30000},
    ],
)
def test_hostile_texts_end_quickly_with_a_small_report(texts):
    import json
    import time

    start = time.monotonic()
    result = security.analyze(texts, PLAN)
    report = security.report(result, PLAN)
    assert time.monotonic() - start < 20
    assert len(json.dumps(report)) < 12000
    assert len(result["findings"]) <= security.MAX_FINDINGS
    assert len(result["notes"]) <= security.MAX_NOTES
