"""AT-0409-06: the direct candidate's ``run.py`` runs on the oldest Python it declares (3.9).

STEP 04-08 found that ``def inline(result: dict | None)`` stops at once on Python 3.9 (the
``python3`` of this computer): the container's Python 3.12 had hidden it. The candidate is never
run on the host by a test (only in the container), so these tests read its source with ``ast``
and name what 3.9 cannot take. ``floor_problems`` is itself tested on small sources that do and
do not have the faults.
"""

import ast
import json

import pytest

from scriptfy import staging
from tests.direct_helpers import CANDIDATE, DirectStage

RUN = CANDIDATE / "scripts" / "run.py"
FLOOR = (3, 9)


def _annotations(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.annotation is not None:
            yield node.annotation
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.returns:
            yield node.returns
        elif isinstance(node, ast.AnnAssign):
            yield node.annotation


def floor_problems(source: str) -> list[str]:
    """What in ``source`` Python 3.9 cannot take (syntax, or a runtime error at definition)."""
    try:
        tree = ast.parse(source, feature_version=FLOOR)
    except SyntaxError as exc:
        return [f"syntax: {exc.msg}"]
    found = []
    future = any(
        isinstance(n, ast.ImportFrom)
        and n.module == "__future__"
        and any(a.name == "annotations" for a in n.names)
        for n in tree.body
    )
    if not future:
        for note in _annotations(tree):
            if any(
                isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) for n in ast.walk(note)
            ):
                found.append(
                    "an annotation uses X | Y without `from __future__ import annotations`"
                )
                break
    for node in ast.walk(tree):
        if isinstance(node, ast.Match | ast.TryStar):
            found.append(f"{type(node).__name__} needs a newer Python")
        elif isinstance(node, ast.Attribute) and node.attr in {"bit_count", "pairwise"}:
            found.append(f"{node.attr} is new in 3.10")
        elif (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "zip"
        ):
            if any(k.arg == "strict" for k in node.keywords):
                found.append("zip(strict=) is new in 3.10")
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module == "itertools"
            and any(a.name in {"pairwise", "batched"} for a in node.names)
        ):
            found.append("itertools.pairwise and batched are new")
    return found


# --- the checker itself


@pytest.mark.parametrize(
    "source",
    [
        "def f(x: dict | None) -> int: return 1\n",
        "def f(x) -> list[str] | None: return None\n",
        "x: int | None = None\n",
        "import itertools\nitertools.pairwise([1])\n",
        "(5).bit_count()\n",
        "from itertools import pairwise\n",
        "list(zip([1], [2], strict=True))\n",
        "match 1:\n    case 1:\n        pass\n",
    ],
)
def test_the_checker_names_what_python_3_9_cannot_take(source):
    assert floor_problems(source) != []


@pytest.mark.parametrize(
    "source",
    [
        "from __future__ import annotations\n\n\ndef f(x: dict | None) -> list[str] | None: ...\n",
        "def f(x: 'dict | None'): ...\n",
        "from typing import Optional\n\n\ndef f(x: Optional[dict]) -> int: return 1\n",
        "a = 1 | 2\nb = {1: 2} | {3: 4}\n",
        "list(zip([1], [2]))\n",
    ],
)
def test_the_checker_lets_ordinary_3_9_code_through(source):
    assert floor_problems(source) == []


# --- the candidate


def test_the_candidate_source_has_nothing_python_3_9_cannot_take():
    assert floor_problems(RUN.read_text(encoding="utf-8")) == []


def test_the_future_import_is_there_and_comes_first_after_the_docstring():
    tree = ast.parse(RUN.read_text(encoding="utf-8"))
    assert isinstance(tree.body[0], ast.Expr)  # the docstring
    first = tree.body[1]
    assert isinstance(first, ast.ImportFrom) and first.module == "__future__"
    assert [a.name for a in first.names] == ["annotations"]


def test_the_sources_before_the_fix_would_have_been_caught():
    old = RUN.read_text(encoding="utf-8").replace("from __future__ import annotations\n\n", "")
    assert floor_problems(old) != []


def test_the_manifest_of_the_direct_candidate_declares_python_3_9(tmp_path):
    stage = DirectStage(tmp_path)
    stage.freeze()
    folder = stage.install()
    data = json.loads((folder / "scriptfy.manifest.json").read_text())
    assert data["runtime"]["min_python"] == "3.9"
    found = staging.inspect(folder, stage.frozen_record(), ("SKILL.md",))
    assert found["min_python"] == "3.9"
    assert not [p for p in found["problems"] if "runtime" in p]
