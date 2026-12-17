"""AT-0402-11: the benchmark judgement reads no file, starts nothing and trusts nothing it reads.

What a model said in a benchmark session is data: it is parsed as strict JSON and compared with
the frozen result, and never run, evaluated or kept in a report. These tests read the modules'
source with ``ast``.
"""

import ast

from tests.conftest import REPO_ROOT

SRC = REPO_ROOT / "src" / "scriptfy"


def tree(name: str):
    return ast.parse((SRC / name).read_text(encoding="utf-8"))


def imported(name: str) -> set[str]:
    found = set()
    for node in ast.walk(tree(name)):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add((node.module or "").split(".")[0])
    return found


def test_the_judgement_imports_nothing_that_reads_files_or_the_environment():
    assert imported("benchmark.py") <= {
        "hashlib",
        "json",
        "math",
        "re",
        "decimal",
        "fractions",
        "scriptfy",
    }


def test_the_ledger_imports_only_the_ledger_machinery():
    assert imported("benchmark_ledger.py") <= {"re", "uuid", "datetime", "scriptfy"}


def test_the_judgement_never_evaluates_or_opens_anything():
    for node in ast.walk(tree("benchmark.py")):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in {"eval", "exec", "compile", "open", "__import__"}
        if isinstance(node, ast.Attribute):
            assert node.attr not in {"read_text", "read_bytes", "environ", "system", "Popen"}


def test_everything_that_came_from_a_model_is_parsed_with_the_strict_parser_only():
    source = (SRC / "benchmark.py").read_text(encoding="utf-8")
    assert "json.loads" not in source and source.count("casecheck.parse") >= 2


def test_the_benchmark_command_cannot_start_a_model_a_container_or_a_candidate():
    source = (SRC / "cli.py").read_text(encoding="utf-8")
    start = source.index("def run_convert_benchmark")
    end = source.index("def _benchmark_next_steps", start)
    body = source[start:end]
    for banned in (
        "subprocess",
        "os.system",
        "runner.",
        "run_all",
        "run_one",
        "_use_approval",
        "approvals.consume",
    ):
        assert banned not in body, banned
    assert "benchmark.evaluate" in body and "benchmark_ledger.record" in body


def test_a_verdict_cannot_be_recorded_without_the_validation_it_rests_on():
    source = (SRC / "benchmark_ledger.py").read_text(encoding="utf-8")
    assert 'raise Refused("not_validated")' in source
