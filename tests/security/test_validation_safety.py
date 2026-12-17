"""AT-0401-12: the regression judgement reads no file, runs nothing and trusts nothing it reads.

The original skill's recorded output is the one thing in this step that came from a model, so
it is only ever parsed as data. These tests read the modules' source with ``ast``.
"""

import ast

from tests.conftest import REPO_ROOT

SRC = REPO_ROOT / "src" / "scriptfy"
VALIDATION = SRC / "validation.py"


def tree(name: str):
    return ast.parse((SRC / name).read_text(encoding="utf-8"))


def test_the_judgement_imports_nothing_that_reads_files_or_the_environment():
    found = set()
    for node in ast.walk(tree("validation.py")):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add((node.module or "").split(".")[0])
    assert found <= {"hashlib", "json", "re", "scriptfy"}, found


def test_the_judgement_never_evaluates_the_text_it_reads():
    for node in ast.walk(tree("validation.py")):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in {"eval", "exec", "compile", "open", "__import__"}
        if isinstance(node, ast.Attribute):
            assert node.attr not in {"loads_unsafe", "read_text", "read_bytes", "environ"}


def test_the_original_text_is_parsed_with_the_strict_parser_only():
    source = VALIDATION.read_text(encoding="utf-8")
    assert "json.loads" not in source and "casecheck.parse" in source


def test_the_validate_command_has_no_way_to_run_a_candidate_outside_a_container():
    source = (SRC / "cli.py").read_text(encoding="utf-8")
    start = source.index("def run_convert_validate")
    end = source.index("def run_convert(", start)
    body = source[start:end]
    assert "subprocess" not in body and "os.system" not in body
    assert "isolated_run.run_all" in body and "keep_result=True" in body
