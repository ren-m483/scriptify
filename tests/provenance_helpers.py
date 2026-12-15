"""Shared helpers for the STEP 02-01 provenance tests (docs/evidence/STEP-02-01/acceptance.md)."""

import hashlib
import json
import os
import pty
import select
import sys
import tempfile
import time
from pathlib import Path

import pytest

from scriptfy import cli, declarations, inventory
from tests import fixturelib

PROMPT_END = " > "  # every question the dialog asks ends with this; nothing else contains it


def fake_skill(rel: str = "some-skill", scope: str = "personal", **fields) -> dict:
    """An inventory-shaped skill record with the keys provenance reads."""
    root_id = fields.pop("root_id", f"{scope}:aaaaaaaaaaaa")
    base = {
        "skill_id": f"{root_id}/{rel}",
        "root_id": root_id,
        "scope": scope,
        "relative_path": rel,
        "status": "ok",
        "reason": None,
        "name": rel,
        "description": "Synthetic.",
        "frontmatter": {"status": "valid", "problems": []},
        "warnings": [],
        "content_hash": "sha256:" + hashlib.sha256(rel.encode()).hexdigest(),
        "invocation_name": rel,
        "same_name_candidates": [],
        "evidence": [],
        "generated": None,
        "conversion_exclusion": None,
    }
    return base | fields


def fake_report(skills: list[dict], plugin_names: dict[str, str] | None = None) -> dict:
    """An inventory-shaped report holding ``skills``. ``plugin_names``: root_id -> plugin name."""
    plugin_names = plugin_names or {}
    roots = []
    for skill in skills:
        if all(r["root_id"] != skill["root_id"] for r in roots):
            roots.append(
                {
                    "root_id": skill["root_id"],
                    "scope": skill["scope"],
                    "option": "--personal-root",
                    "status": "scanned",
                    "skill_count": 1,
                    "parent_root_id": None,
                    "plugin_name": plugin_names.get(skill["root_id"]),
                    "manifest_status": None,
                }
            )
    return {
        "schema_version": 1,
        "scan_id": "0" * 32,
        "tool": {"name": "scriptfy", "version": "0"},
        "roots": roots,
        "coverage": {"status": "complete", "not_scanned": [], "scopes_not_checked": []},
        "skills": skills,
        "conflicts": [],
        "excluded": [],
        "not_collected": [],
    }


def stored(skill: dict, origin: str, overridden=(), **fields) -> dict:
    """A declaration record as the store keeps it (the chain fields are not checked here)."""
    record = {
        "declaration_id": hashlib.sha256((skill["skill_id"] + origin).encode()).hexdigest()[:32],
        "skill_id": skill["skill_id"],
        "source_hash": skill["content_hash"],
        "origin": origin,
        "name": skill["relative_path"],
        "scope": skill["scope"],
        "evidence_overridden": list(overridden),
        "declared_at": "2026-12-15T00:00:00Z",
        "method": "interactive_terminal",
        "prev": None,
        "hash": "sha256:" + "0" * 64,
    }
    return record | fields


def ok_store(*records: dict) -> declarations.Store:
    return declarations.Store("ok", None, list(records))


def holders(*names: str) -> dict:
    return {"kind": "license_file", "file": "LICENSE", "copyright_holders": list(names)}


def manifest(source: str) -> dict:
    return {"kind": "synced_manifest", "source": source}


def plugin_author(name: str) -> dict:
    return {"kind": "plugin_manifest", "author": name}


def by_id(provenance_report: dict) -> dict[str, dict]:
    return {s["skill_id"]: s for s in provenance_report["skills"]}


def by_rel(provenance_report: dict, scope: str) -> dict[str, dict]:
    return {
        s["relative_path"]: s for s in provenance_report["skills"] if s["storage"]["scope"] == scope
    }


# --- fixtures laid out in a temporary folder


class Layout:
    """The synthetic home, project and plugin copied under ``base`` (never under tests/fixtures)."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.home = fixturelib.build_home(base)
        self.personal = self.home / ".claude" / "skills"
        self.project = fixturelib.build_project(base)
        self.plugin = fixturelib.build_plugins(base) / "example-plugin"
        self.state = base / "state"

    def roots(self) -> list[inventory.Root]:
        return [
            inventory.personal_root(str(self.personal)),
            inventory.project_root(str(self.project)),
            inventory.plugin_root(str(self.plugin)),
        ]

    def args(self) -> list[str]:
        return [
            "--personal-root", str(self.personal),
            "--project-root", str(self.project),
            "--plugin-root", str(self.plugin),
        ]  # fmt: skip

    def scan(self) -> dict:
        return inventory.scan(self.roots())

    @property
    def bucket(self) -> Path:
        return self.personal / "synced" / fixturelib.SYNCED_BUCKET

    def skill_id(self, scope: str, rel: str) -> str:
        report = self.scan()
        (found,) = [
            s for s in report["skills"] if s["scope"] == scope and s["relative_path"] == rel
        ]
        return found["skill_id"]


def run_command(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    """Run ``scriptfy ARGS`` in-process. Return (exit code, stdout, stderr)."""
    try:
        code = cli.main(list(args))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    out, err = capsys.readouterr()
    return code, out, err


def run_json(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, dict | None, str]:
    code, out, err = run_command(capsys, *args, "--format", "json")
    return code, (json.loads(out) if out.strip() else None), err


# --- a controlling terminal for the interactive ``declare`` command


def run_in_terminal(
    args: list[str], answers: list[str], timeout: float = 30.0, before_answer=None
) -> tuple[int, str, str, str]:
    """Run ``python -m scriptfy ARGS`` with a controlling terminal, typing ``answers``.

    stdout and stderr go to files, so the terminal text (the questions and the typed
    answers) is kept apart from them. ``before_answer(index)`` runs after question
    ``index`` appeared and before its answer is typed. Returns (exit code, terminal,
    stdout, stderr).
    """
    with tempfile.TemporaryFile() as out_file, tempfile.TemporaryFile() as err_file:
        pid, master = pty.fork()
        if pid == 0:  # child: its stdin, stdout and stderr start as the terminal
            try:
                os.dup2(out_file.fileno(), 1)
                os.dup2(err_file.fileno(), 2)
                os.execve(sys.executable, [sys.executable, "-m", "scriptfy", *args], os.environ)  # noqa: S606
            finally:
                os._exit(127)
        terminal = ""
        sent = 0
        deadline = time.monotonic() + timeout
        status = None
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.1)
            if ready:
                try:
                    chunk = os.read(master, 4096)
                except OSError:  # the child closed its side
                    chunk = b""
                if chunk:
                    terminal += chunk.decode("utf-8", "replace")
                    while sent < len(answers) and terminal.count(PROMPT_END) > sent:
                        if before_answer is not None:
                            before_answer(sent)
                        os.write(master, (answers[sent] + "\n").encode())
                        sent += 1
                    continue
            done, raw = os.waitpid(pid, os.WNOHANG)
            if done:
                status = raw
                break
        if status is None:
            os.kill(pid, 9)
            _, status = os.waitpid(pid, 0)
            raise AssertionError(f"declare did not finish in {timeout} s; terminal: {terminal!r}")
        os.close(master)
        out_file.seek(0)
        err_file.seek(0)
        return (
            os.waitstatus_to_exitcode(status),
            terminal,
            out_file.read().decode("utf-8", "replace"),
            err_file.read().decode("utf-8", "replace"),
        )


def declare_args(layout: Layout, skill_id: str, origin: str, *extra: str) -> list[str]:
    return [
        "declare", skill_id, "--as", origin,
        *layout.args(), "--state-dir", str(layout.state), *extra,
    ]  # fmt: skip
