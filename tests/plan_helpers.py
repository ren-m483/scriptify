"""Helpers for the conversion-plan tests (STEP 03-01).

The first plan is ``docs/examples/plan/csv-sales-summary.json``. It names its skill as
``personal:<ROOT>/csv-sales-summary`` because the root's ID depends on where a test lays out
the fixtures; ``example()`` puts a real ID in. The cases are copied from the frozen fixtures
into a temporary folder first (never read in place, never written).
"""

import copy
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scriptfy import approvals, declarations, policy
from tests.conftest import REPO_ROOT
from tests.fixturelib import FIXTURES_DIR
from tests.provenance_helpers import Layout

EXAMPLE_PATH = REPO_ROOT / "docs" / "examples" / "plan" / "csv-sales-summary.json"
CASES_SOURCE = FIXTURES_DIR / "cases" / "csv-sales-summary"
SKILL_REL = "csv-sales-summary"


def example(skill_id: str | None = None) -> dict:
    """The example plan, optionally naming the real skill ID of a test layout."""
    document = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
    if skill_id is not None:
        document["source"]["skill_id"] = skill_id
    return copy.deepcopy(document)


def copy_cases(base: Path) -> Path:
    """The csv-sales-summary cases (input, expected, cases.json), copied under ``base``."""
    target = base / "cases-root"
    shutil.copytree(CASES_SOURCE, target)
    return target


def write_plan(path: Path, document: dict) -> Path:
    path.write_text(json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


class Env:
    """A layout with the csv skill declared as the user's own, the cases and a plan file."""

    def __init__(self, base: Path) -> None:
        from tests.rights_helpers import declare_own

        self.layout = Layout(base)
        self.skill_id = declare_own(self.layout, "personal", SKILL_REL)
        self.cases = copy_cases(base)
        self.document = example(self.skill_id)
        self.plan_path = write_plan(base / "plan.json", self.document)
        self.base = base

    def rewrite(self, document: dict) -> Path:
        self.document = document
        return write_plan(self.plan_path, document)

    def check_args(self, *extra: str) -> list[str]:
        return ["plan", "check", str(self.plan_path), "--cases-root", str(self.cases), *extra]

    def freeze_args(self, *extra: str) -> list[str]:
        return [
            "plan", "freeze", str(self.plan_path), "--cases-root", str(self.cases),
            *self.layout.args(), "--state-dir", str(self.layout.state), *extra,
        ]  # fmt: skip

    def verify_args(self, frozen: Path | str, *extra: str) -> list[str]:
        return ["plan", "verify", str(frozen), "--cases-root", str(self.cases), *extra]

    def record(self) -> dict:
        report = self.layout.scan()
        declared = declarations.read(self.layout.state)
        given = approvals.read(self.layout.state)
        now = datetime.now(UTC)
        (rec,) = policy.build(report, declared, given, now, {self.skill_id})["skills"]
        return rec

    def grant(
        self,
        plan_hash: str | None,
        *,
        minutes: int = 60,
        ago: int = 0,
        operation: str = "plan",
        candidate_hash: str | None = None,
        binding_hash: str | None = None,
    ) -> dict:
        """Record an approval the way ``approve`` does (the terminal dialog is tested apart)."""
        rec = self.record()
        now = datetime.now(UTC) - timedelta(minutes=ago)
        return approvals.grant(
            self.layout.state,
            skill_id=self.skill_id,
            operation=operation,
            source_hash=rec["source_hash"],
            plan_hash=plan_hash,
            candidate_hash=candidate_hash,
            basis_hash=rec["basis_hash"],
            expires_at=now + timedelta(minutes=minutes),
            now=now,
            binding_hash=binding_hash,
        )

    def frozen_files(self) -> list[Path]:
        folder = self.layout.state / "plans"
        return sorted(folder.glob("*.json")) if folder.is_dir() else []
