"""Helpers for the inline-result candidate (STEP 04-06): the new plan, the 04-05 cases, and the
candidate in ``docs/examples/candidate-inline/``. Nothing here runs a candidate."""

import json
import shutil
from pathlib import Path

from tests.conftest import REPO_ROOT
from tests.staging_helpers import FILES, Stage, manifest_for, put_manifest, write

STEP5 = REPO_ROOT / "docs" / "evidence" / "STEP-04-05"
STEP6 = REPO_ROOT / "docs" / "evidence" / "STEP-04-06"
CASES = STEP5 / "cases" / "csv-sales-summary"
PLAN = STEP6 / "plan" / "csv-sales-summary-inline.json"
CANDIDATE = REPO_ROOT / "docs" / "examples" / "candidate-inline" / "csv-sales-summary-scriptfy"
FIRST_CANDIDATE = REPO_ROOT / "docs" / "examples" / "candidate" / "csv-sales-summary-scriptfy"
MAKER = STEP6 / "e2e" / "make_plan.py"


class InlineStage(Stage):
    """A layout whose plan is the inline-result plan and whose cases are the 04-05 cases."""

    def __init__(self, base: Path) -> None:
        super().__init__(base)
        shutil.rmtree(self.cases)
        shutil.copytree(CASES, self.cases)
        document = json.loads(PLAN.read_text(encoding="utf-8"))
        document["source"]["skill_id"] = self.skill_id
        self.rewrite(document)

    def install(self, *, manifest: dict | bool = True, skip: tuple = ()) -> Path:
        folder = self.folder
        if not folder.exists():
            self.prepare()
        for name in FILES:
            if name not in skip:
                write(folder, name, (CANDIDATE / name).read_bytes())
        if manifest is not False:
            data = manifest if isinstance(manifest, dict) else manifest_for(self.document, folder)
            put_manifest(folder, data)
        return folder
