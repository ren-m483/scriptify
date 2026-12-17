"""What the scripts of the STEP 04-07 run share: the budget, the world, the spend ledger, Claude
Code. The world and the spend ledger are those of STEP 04-05's helpers (same code, a new world)."""

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
E2E5 = REPO / "docs" / "evidence" / "STEP-04-05" / "e2e"
sys.path[:0] = [str(REPO / "src")]


def _load(name: str):
    """STEP 04-05's module of the same name, under another name (this file is also ``common``)."""
    spec = importlib.util.spec_from_file_location(f"step0405_{name}", E2E5 / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


base = _load("common")

CLAUDE = base.CLAUDE
MODEL = base.MODEL
BUDGET_TOTAL = 8.0  # USD, the user's limit for the whole STEP (all runs together)
BUDGET_SESSION = {"original": 0.50, "candidate": 0.30}
claude_version = base.claude_version
record_spend = base.record_spend
spent = base.spent
work_dir = base.work_dir
layout = base.layout
convert_tail = base.convert_tail


def session_cap(version: str) -> float:
    return BUDGET_SESSION[version]
