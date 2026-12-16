"""Helpers for the candidate tests (STEP 03-02).

``Stage`` is a layout (``tests/plan_helpers.Env``) whose plan has been frozen. A candidate is
built from the first candidate (``docs/examples/candidate/csv-sales-summary-scriptfy/``): its
files are copied under the staging folder and the manifest is made from the plan, the way the
brief asks Claude to make it. Nothing here runs a candidate.
"""

import contextlib
import copy
import io
import json
import os
import shutil
from pathlib import Path

from scriptfy import cli, plan, staging
from tests.conftest import REPO_ROOT
from tests.plan_helpers import Env

CANDIDATE_SOURCE = REPO_ROOT / "docs" / "examples" / "candidate" / "csv-sales-summary-scriptfy"
FILES = (
    "SKILL.md",
    "scripts/run.py",
    "input.schema.json",
    "output.schema.json",
    "result.schema.json",
)
MANIFEST = "scriptfy.manifest.json"


def quiet(args: list[str]) -> int:
    """Run ``scriptfy ARGS`` in-process, with its output thrown away; the exit code."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return cli.main(args)


def read(folder: Path, relative: str) -> str:
    return (folder / relative).read_text(encoding="utf-8")


def write(folder: Path, relative: str, text: str | bytes) -> Path:
    target = folder / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        target.unlink()
    if isinstance(text, str):
        text = text.encode("utf-8")
    target.write_bytes(text)
    return target


def manifest_for(document: dict, folder: Path, **change) -> dict:
    """The manifest Claude writes from the brief, for the files now in ``folder``."""
    names = sorted(
        str(p.relative_to(folder))
        for p in folder.rglob("*")
        if p.is_file() and p.name != MANIFEST and not p.is_symlink()
    )
    data = {
        "schema_version": 1,
        "generated_by": "scriptfy",
        "source_id": document["source"]["skill_id"],
        "source_hash": document["source"]["source_hash"],
        "plan_hash": plan.plan_hash(document),
        "candidate_hash": None,
        "generated_name": document["deploy"]["alias"],
        "runtime": {
            "language": "python",
            "version": document["contract"]["dependencies"]["runtime"],
            "entry": "scripts/run.py",
            "command": ["python3", "scripts/run.py", "--input", "{input}", "--out", "{output_dir}"],
            "timeout_seconds": 60,
            "stdout_max_bytes": 16384,
        },
        "dependencies": {"packages": list(document["contract"]["dependencies"]["packages"])},
        "provenance": {"derived_from": document["source"]["skill_id"]},
        "files": names,
    }
    return copy.deepcopy(data | change)


def put_manifest(folder: Path, data: dict) -> None:
    write(folder, MANIFEST, json.dumps(data, ensure_ascii=False, indent=1) + "\n")


class Stage(Env):
    """A layout with a frozen plan; ``prepare`` makes the staging folder, ``install`` fills it."""

    def __init__(self, base: Path) -> None:
        super().__init__(base)
        self.frozen: Path | None = None

    # --- the frozen plan
    def freeze(self) -> Path:
        digest = plan.plan_hash(self.document)
        self.grant(digest)
        assert quiet(self.freeze_args("--format", "json")) == 0
        (self.frozen,) = self.frozen_files()
        return self.frozen

    def frozen_record(self) -> dict:  # (``Env.record`` is the policy record)
        assert self.frozen is not None, "freeze first"
        return plan.read_frozen(self.frozen)

    @property
    def digest(self) -> str:
        return plan.plan_hash(self.document)

    @property
    def alias(self) -> str:
        return self.document["deploy"]["alias"]

    @property
    def folder(self) -> Path:
        return staging.staging_dir(self.layout.state, self.digest, self.alias)

    # --- the staging folder
    def prepare(self) -> Path:
        return staging.prepare(self.layout.state, self.digest, self.alias)

    def install(self, *, manifest: dict | bool = True, skip: tuple = ()) -> Path:
        """Copy the first candidate's files into the staging folder (made if needed)."""
        folder = self.folder
        if not folder.exists():
            self.prepare()
        for name in FILES:
            if name not in skip:
                write(folder, name, (CANDIDATE_SOURCE / name).read_bytes())
        if manifest is not False:
            data = manifest if isinstance(manifest, dict) else manifest_for(self.document, folder)
            put_manifest(folder, data)
        return folder

    def fresh_manifest(self, **change) -> dict:
        return manifest_for(self.document, self.folder, **change)

    # --- CLI arguments
    def convert_args(self, command: str, *extra: str) -> list[str]:
        assert self.frozen is not None, "freeze first"
        return [
            "convert", command, self.skill_id, "--frozen", str(self.frozen),
            "--cases-root", str(self.cases), *self.layout.args(),
            "--state-dir", str(self.layout.state), *extra,
        ]  # fmt: skip

    def grant_convert(self, **kw) -> dict:
        return self.grant(self.digest, operation="convert", **kw)

    def original_tree(self) -> dict[str, str]:
        """Every file under the original skill folder and its hash (to show nothing changed)."""
        root = self.layout.personal / SKILL_REL
        return {
            str(p.relative_to(root)): plan.file_hash(p)
            for p in sorted(root.rglob("*"))
            if p.is_file()
        }


SKILL_REL = "csv-sales-summary"


def make_fifo(path: Path) -> None:
    os.mkfifo(path)


def copy_tree(source: Path, target: Path) -> None:
    shutil.copytree(source, target, symlinks=True)
