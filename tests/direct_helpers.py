"""Helpers for the direct-argument candidate (STEP 04-07): the plan of STEP 04-07, the 04-05 cases
and the candidate in ``docs/examples/candidate-direct/``. Nothing here runs a candidate."""

import json
import shutil
from pathlib import Path

from tests.conftest import REPO_ROOT
from tests.staging_helpers import FILES, Stage, manifest_for, put_manifest, write

STEP5 = REPO_ROOT / "docs" / "evidence" / "STEP-04-05"
STEP7 = REPO_ROOT / "docs" / "evidence" / "STEP-04-07"
CASES = STEP5 / "cases" / "csv-sales-summary"
PLAN = STEP7 / "plan" / "csv-sales-summary-direct.json"
CANDIDATE = REPO_ROOT / "docs" / "examples" / "candidate-direct" / "csv-sales-summary-scriptfy"
INLINE_CANDIDATE = (
    REPO_ROOT / "docs" / "examples" / "candidate-inline" / "csv-sales-summary-scriptfy"
)
MAKER = STEP7 / "e2e" / "make_plan.py"
COMMAND = ["python3", "scripts/run.py", "--csv", "{input_path}", "--out", "{output_dir}"]
MIN_PYTHON = "3.9"  # the oldest Python the candidate was run on for real (STEP 04-09)


def direct_manifest(document: dict, folder: Path) -> dict:
    data = manifest_for(document, folder)
    data["runtime"] = data["runtime"] | {"command": list(COMMAND), "min_python": MIN_PYTHON}
    return data


class DirectStage(Stage):
    """A layout whose plan is the plan of STEP 04-07 and whose cases are the 04-05 cases."""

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
            data = (
                manifest if isinstance(manifest, dict) else direct_manifest(self.document, folder)
            )
            put_manifest(folder, data)
        return folder
