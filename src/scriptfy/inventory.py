"""Find skills directly under explicitly given roots (STEP 01-01).

This module only looks at directory entries and file metadata. It never reads
the content of a skill, never runs anything from it, never follows a symbolic
link inside a root and never writes anywhere. Nothing is scanned unless the
caller names a root: there is no automatic search of the home directory.

Not collected yet (see ``NOT_COLLECTED``): frontmatter (name, description),
the files inside a skill, content hashes and size limits. They are reported as
not collected instead of being guessed.
"""

import errno
import hashlib
import os
import stat
import uuid
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

SCHEMA_VERSION = 1
SKILL_FILE = "SKILL.md"
TRASH_DIR = ".trash"
# Claude Code reserves this folder name in the personal skills folder for skills
# synced from claude.ai (ADR 0001 §2.2). Recognising it is a later step.
SYNCED_DIR = "synced"
NOT_COLLECTED = ["name", "description", "frontmatter", "files", "content_hash"]

# Root status values.
SCANNED = "scanned"
NO_SKILLS_DIRECTORY = "no_skills_directory"
NOT_FOUND = "not_found"
NOT_A_DIRECTORY = "not_a_directory"
UNREADABLE = "unreadable"
SYMLINK = "symlink"
SCANNABLE = {SCANNED, NO_SKILLS_DIRECTORY}


@dataclass(frozen=True)
class Root:
    """A folder the user named. ``skills_dir`` is the folder whose children are skills."""

    scope: str  # "personal" or "project"
    option: str  # the command-line option that named it
    given: Path  # the path as given
    skills_dir: Path


def personal_root(path: str) -> Root:
    given = Path(path)
    return Root("personal", "--personal-root", given, given)


def project_root(path: str) -> Root:
    given = Path(path)
    return Root("project", "--project-root", given, given / ".claude" / "skills")


def root_id(root: Root) -> str:
    """Scope plus a short hash of the real path: stable, and no path in reports."""
    real = root.skills_dir.resolve()  # absolute, links resolved; works if missing
    return f"{root.scope}:{hashlib.sha256(os.fsencode(real)).hexdigest()[:12]}"


def _check_root(root: Root) -> str:
    """Return the status of the root before scanning it."""
    given = root.given
    try:
        st = given.stat()  # the user named this path, so a link here is followed
    except FileNotFoundError:
        return NOT_FOUND
    except PermissionError:
        return UNREADABLE
    if not stat.S_ISDIR(st.st_mode):
        return NOT_A_DIRECTORY
    if root.skills_dir == given:
        return SCANNED
    # Project: walk .claude/skills without following links Scriptfy was not given.
    current = given
    for part in (".claude", "skills"):
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            return NO_SKILLS_DIRECTORY
        except PermissionError:
            return UNREADABLE
        if stat.S_ISLNK(st.st_mode):
            return SYMLINK
        if not stat.S_ISDIR(st.st_mode):
            return NO_SKILLS_DIRECTORY
    return SCANNED


def _probe_skill_file(skill_dir: Path) -> tuple[str, str | None]:
    """Status of ``SKILL.md`` from metadata alone. The content is never read."""
    path = skill_dir / SKILL_FILE
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "missing", None
    except PermissionError:
        return "unreadable", None
    if stat.S_ISLNK(st.st_mode):
        return "rejected", "symlink"
    if not stat.S_ISREG(st.st_mode):
        return "rejected", "special_file"
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        fd = os.open(path, flags)  # proves readability; nothing is read
    except PermissionError:
        return "unreadable", None
    except OSError as exc:
        if exc.errno == errno.ELOOP:  # replaced by a link after lstat
            return "rejected", "symlink"
        return "unreadable", None
    try:
        st = os.fstat(fd)
    finally:
        os.close(fd)
    if not stat.S_ISREG(st.st_mode):
        return "rejected", "special_file"
    if st.st_size == 0:
        return "empty", None
    return "ok", None


def _scan_root(root: Root, rid: str, result: dict) -> int | None:
    """Add the skills of one root to ``result``. Return the skill count, or None if unscanned."""
    try:
        with os.scandir(root.skills_dir) as entries:
            children = sorted(entries, key=lambda entry: os.fsencode(entry.name))
    except PermissionError:
        return None
    count = 0
    for entry in children:
        name = entry.name
        if entry.is_symlink():
            result["skills"].append(_skill(rid, root.scope, name, "rejected", "symlink"))
            count += 1
            continue
        if not entry.is_dir(follow_symlinks=False):
            continue  # loose files are not skills
        if name == TRASH_DIR:
            result["excluded"].append({"root_id": rid, "relative_path": name, "reason": "trash"})
            continue
        if root.scope == "personal" and name == SYNCED_DIR:
            result["not_scanned"].append(
                {"root_id": rid, "relative_path": name, "reason": "synced_not_supported"}
            )
            continue
        if name.startswith("."):
            result["not_scanned"].append(
                {"root_id": rid, "relative_path": name, "reason": "hidden_directory"}
            )
            continue
        status, reason = _probe_skill_file(Path(entry.path))
        result["skills"].append(_skill(rid, root.scope, name, status, reason))
        count += 1
    return count


def _skill(rid: str, scope: str, rel: str, status: str, reason: str | None) -> dict:
    return {
        "skill_id": f"{rid}/{rel}",
        "root_id": rid,
        "scope": scope,
        "relative_path": rel,
        "status": status,
        "reason": reason,
    }


def scan(roots: list[Root]) -> dict:
    """Inventory the given roots. Return the report as a JSON-ready dict."""
    found: dict = {"skills": [], "excluded": [], "not_scanned": []}
    root_reports = []
    for root in roots:
        rid = root_id(root)
        status = _check_root(root)
        count: int | None = None
        if status == SCANNED:
            count = _scan_root(root, rid, found)
            if count is None:
                status = UNREADABLE
        elif status == NO_SKILLS_DIRECTORY:
            count = 0
        root_reports.append(
            {
                "root_id": rid,
                "scope": root.scope,
                "option": root.option,
                "status": status,
                "skill_count": count,
            }
        )

    complete = (
        all(r["status"] in SCANNABLE for r in root_reports)
        and not found["not_scanned"]
        and not any(s["status"] == "unreadable" for s in found["skills"])
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "scan_id": uuid.uuid4().hex,
        "tool": {"name": "scriptfy", "version": version("scriptfy")},
        "roots": root_reports,
        "coverage": {
            "status": "complete" if complete else "incomplete",
            "not_scanned": found["not_scanned"],
        },
        "skills": found["skills"],
        "excluded": found["excluded"],
        "not_collected": list(NOT_COLLECTED),
    }


def unscanned_roots(report: dict) -> list[dict]:
    return [r for r in report["roots"] if r["status"] not in SCANNABLE]
