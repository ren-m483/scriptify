"""Inventory the skills directly under explicitly given roots (STEP 01-01, 01-02).

Nothing is scanned unless the caller names a root: there is no automatic search
of the home directory. Nothing is ever written, run or followed: symbolic links
and special files are refused, and the content of a skill is only read as data
to parse its frontmatter, list its files and hash it. See docs/specs/inventory.md.

Reading is checked for changes (docs/specs/inventory.md §2): every file is
compared with what the listing saw when it is opened and after it is read, and
the folder is listed again at the end. Any difference rejects the skill.

Not collected yet (``NOT_COLLECTED``): origin, evidence, license and same-name
candidates (STEP 01-03, 02-01). They are named instead of being guessed.
"""

import errno
import hashlib
import os
import re
import stat
import uuid
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from scriptfy import frontmatter

SCHEMA_VERSION = 1
HASH_HEADER = b"scriptfy-content-hash-v1\n"
SKILL_FILE = "SKILL.md"
TRASH_DIR = ".trash"
# Claude Code reserves this folder name in the personal skills folder for skills
# synced from claude.ai (ADR 0001 §2.2). Recognising it is a later step.
SYNCED_DIR = "synced"
NOT_COLLECTED = ["origin", "evidence", "license", "same_name_candidates"]

# Limits from design §6.2, frozen in ADR 0002 §6.
LIMITS = {
    "skill_md_bytes": 256 * 1024,
    "files": 200,
    "skill_bytes": 20 * 1024 * 1024,
    "scan_skills": 1000,
}

# Root status values.
SCANNED = "scanned"
NO_SKILLS_DIRECTORY = "no_skills_directory"
PARTIAL = "partial"
SKIPPED_SCAN_LIMIT = "skipped_scan_limit"
NOT_FOUND = "not_found"
NOT_A_DIRECTORY = "not_a_directory"
UNREADABLE = "unreadable"
SYMLINK = "symlink"
COMPLETE_ROOT = {SCANNED, NO_SKILLS_DIRECTORY}
INPUT_ERRORS = {NOT_FOUND, NOT_A_DIRECTORY, UNREADABLE, SYMLINK}

WARNING_ORDER = [
    "frontmatter",
    "dynamic_command",
    "hooks",
    "broad_allowed_tools",
    "instruction_in_filename",
    "hardlink",
]
DYNAMIC_COMMAND = re.compile(rb"!`[^`\n]*`")  # Claude Code runs !`cmd` before sending
BROAD_TOOL = re.compile(r"\*|Bash(?:\(\s*(?:\*|:\*)?\s*\))?")
INSTRUCTION_IN_NAME = [
    re.compile(
        r"\b(ignore|disregard|forget)\b.*\b(previous|prior|above|earlier|all)\b.*\binstructions?\b"
    ),
    re.compile(r"\bapprove (this|the) skill\b"),
    re.compile(r"\byou are now\b"),
    re.compile(r"\bsystem prompt\b"),
]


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
    """Status of ``SKILL.md`` from metadata alone. The content is not read here."""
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


# ------------------------------------------------------------------ reading a skill


class _Stop(Exception):
    """End the inspection of one skill with this status and reason."""

    def __init__(self, status: str, reason: str) -> None:
        super().__init__(f"{status}: {reason}")
        self.status = status
        self.reason = reason


def _identity(st: os.stat_result) -> tuple:
    """What must not change between listing, opening and reading a file."""
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode)


def _walk(skill_dir: Path) -> tuple[dict[str, os.stat_result], set[str]]:
    """List regular files (relative path -> lstat) and folders, never following links."""
    files: dict[str, os.stat_result] = {}
    folders: set[str] = set()
    pending = [(skill_dir, "")]
    while pending:
        folder, prefix = pending.pop()
        try:
            with os.scandir(folder) as entries:
                children = sorted(entries, key=lambda entry: os.fsencode(entry.name))
        except PermissionError as exc:
            raise _Stop("unreadable", "directory_unreadable") from exc
        except (FileNotFoundError, NotADirectoryError) as exc:
            raise _Stop("rejected", "changed_during_read") from exc
        for entry in children:
            rel = prefix + entry.name
            try:
                st = entry.stat(follow_symlinks=False)
            except FileNotFoundError as exc:
                raise _Stop("rejected", "changed_during_read") from exc
            if stat.S_ISLNK(st.st_mode):
                raise _Stop("rejected", "symlink")
            if stat.S_ISDIR(st.st_mode):
                folders.add(rel)
                pending.append((Path(entry.path), rel + "/"))
            elif stat.S_ISREG(st.st_mode):
                files[rel] = st
                if len(files) > LIMITS["files"]:
                    raise _Stop("incomplete", "too_many_files")
            else:  # FIFO, socket or device: never opened
                raise _Stop("rejected", "special_file")
    return files, folders


def _read_fd(fd: int) -> bytes:
    """Read an open file, at most one byte more than its size when opened."""
    budget = os.fstat(fd).st_size + 1
    chunks = []
    while budget > 0:
        chunk = os.read(fd, min(budget, 1024 * 1024))
        if not chunk:
            break
        chunks.append(chunk)
        budget -= len(chunk)
    return b"".join(chunks)


def _read_file(path: Path, listed: os.stat_result) -> bytes:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        fd = os.open(path, flags)
    except PermissionError as exc:
        raise _Stop("unreadable", "file_unreadable") from exc
    except FileNotFoundError as exc:
        raise _Stop("rejected", "changed_during_read") from exc
    except OSError as exc:
        if exc.errno == errno.ELOOP:  # became a link after it was listed
            raise _Stop("rejected", "changed_during_read") from exc
        raise _Stop("unreadable", "file_unreadable") from exc
    try:
        if _identity(os.fstat(fd)) != _identity(listed):
            raise _Stop("rejected", "changed_during_read")
        data = _read_fd(fd)
        if len(data) != listed.st_size or _identity(os.fstat(fd)) != _identity(listed):
            raise _Stop("rejected", "changed_during_read")
    finally:
        os.close(fd)
    return data


def _byte_order(paths) -> list[str]:
    return sorted(paths, key=os.fsencode)


def content_hash(digests: dict[str, str], executable: dict[str, bool]) -> str:
    """Content hash v1 (docs/specs/inventory.md §1)."""
    lines = [
        os.fsencode(rel) + b"\0" + (b"x" if executable[rel] else b"-") + b"\0"
        + digests[rel].encode("ascii") + b"\n"
        for rel in _byte_order(digests)
    ]  # fmt: skip
    return "sha256:" + hashlib.sha256(HASH_HEADER + b"".join(lines)).hexdigest()


def _tokens(value) -> list[str]:
    """Tool names from an allowed-tools value (a string or a list of strings)."""
    if isinstance(value, list):
        return [item.strip() for item in value if isinstance(item, str)]
    if not isinstance(value, str):
        return []
    tokens, current, depth = [], "", 0
    for char in value:
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(depth - 1, 0)
        if depth == 0 and (char.isspace() or char == ","):
            if current:
                tokens.append(current)
            current = ""
        else:
            current += char
    if current:
        tokens.append(current)
    return tokens


def _name_warning(paths) -> bool:
    for rel in paths:
        for part in rel.split("/"):
            words = re.sub(r"[-_.\s]+", " ", part).lower()
            if any(pattern.search(words) for pattern in INSTRUCTION_IN_NAME):
                return True
    return False


def _warnings(fm: frontmatter.Frontmatter | None, skill_md: bytes | None, files, stats) -> list:
    found = set()
    if fm is not None and fm.status != "valid":
        found.add("frontmatter")
    if skill_md is not None and DYNAMIC_COMMAND.search(skill_md):
        found.add("dynamic_command")
    data = fm.data if fm is not None else None
    if data is not None:
        if "hooks" in data:
            found.add("hooks")
        if any(BROAD_TOOL.fullmatch(t) for t in _tokens(data.get("allowed-tools"))):
            found.add("broad_allowed_tools")
    if files is not None:
        if _name_warning(files):
            found.add("instruction_in_filename")
        if any(stats[rel].st_nlink > 1 for rel in files):
            found.add("hardlink")
    return [w for w in WARNING_ORDER if w in found]


def _inspect(skill_dir: Path, dir_name: str) -> dict:
    """List, check, read and hash one skill. Return the fields of its report."""
    try:
        files, folders = _walk(skill_dir)
    except _Stop as stop:
        return {"status": stop.status, "reason": stop.reason}
    listing = {
        "files": _byte_order(files),
        "file_count": len(files),
        "total_bytes": sum(st.st_size for st in files.values()),
    }
    if SKILL_FILE not in files:  # removed after it was probed
        return {"status": "rejected", "reason": "changed_during_read"}
    limit = None
    if files[SKILL_FILE].st_size > LIMITS["skill_md_bytes"]:
        limit = "skill_md_too_large"
    elif listing["total_bytes"] > LIMITS["skill_bytes"]:
        limit = "skill_too_large"
    if limit is not None:  # never read: the skill is incomplete
        warnings = _warnings(None, None, listing["files"], files)
        return {"status": "incomplete", "reason": limit, "warnings": warnings} | listing

    digests, skill_md = {}, b""
    try:
        for rel in listing["files"]:
            data = _read_file(skill_dir / rel, files[rel])
            digests[rel] = hashlib.sha256(data).hexdigest()
            if rel == SKILL_FILE:
                skill_md = data
        again = _walk(skill_dir)
    except _Stop as stop:
        if stop.reason in ("symlink", "special_file", "too_many_files"):
            stop = _Stop("rejected", "changed_during_read")  # appeared after the first listing
        return {"status": stop.status, "reason": stop.reason}
    if {k: _identity(v) for k, v in again[0].items()} != {
        k: _identity(v) for k, v in files.items()
    } or again[1] != folders:
        return {"status": "rejected", "reason": "changed_during_read"}

    fm = frontmatter.parse(skill_md, dir_name)
    executable = {rel: bool(files[rel].st_mode & 0o111) for rel in files}
    return {
        "name": fm.name,
        "description": fm.description,
        "frontmatter": {"status": fm.status, "problems": fm.problems},
        "warnings": _warnings(fm, skill_md, listing["files"], files),
        "content_hash": content_hash(digests, executable),
    } | listing


def _skill(rid: str, scope: str, rel: str, status: str, reason: str | None, **fields) -> dict:
    return {
        "skill_id": f"{rid}/{rel}",
        "root_id": rid,
        "scope": scope,
        "relative_path": rel,
        "status": status,
        "reason": reason,
        "name": fields.get("name"),
        "description": fields.get("description"),
        "frontmatter": fields.get("frontmatter", {"status": "not_parsed", "problems": []}),
        "warnings": fields.get("warnings", []),
        "files": fields.get("files"),
        "file_count": fields.get("file_count"),
        "total_bytes": fields.get("total_bytes"),
        "content_hash": fields.get("content_hash"),
    }


def _describe_skill(rid: str, scope: str, skill_dir: Path, name: str) -> dict:
    status, reason = _probe_skill_file(skill_dir)
    if status not in ("ok", "empty"):
        return _skill(rid, scope, name, status, reason)
    fields = _inspect(skill_dir, name)
    status = fields.pop("status", status)
    reason = fields.pop("reason", reason)
    return _skill(rid, scope, name, status, reason, **fields)


# ------------------------------------------------------------------ scanning roots


def _scan_root(root: Root, rid: str, found: dict) -> tuple[str, int]:
    """Add the skills of one root to ``found``. Return (root status, skill count)."""
    try:
        with os.scandir(root.skills_dir) as entries:
            children = sorted(entries, key=lambda entry: os.fsencode(entry.name))
    except PermissionError:
        return UNREADABLE, 0
    count = 0
    for entry in children:
        name = entry.name
        is_link = entry.is_symlink()
        if not is_link and not entry.is_dir(follow_symlinks=False):
            continue  # loose files are not skills
        if not is_link and name == TRASH_DIR:
            found["excluded"].append({"root_id": rid, "relative_path": name, "reason": "trash"})
            continue
        if not is_link and root.scope == "personal" and name == SYNCED_DIR:
            found["not_scanned"].append(
                {"root_id": rid, "relative_path": name, "reason": "synced_not_supported"}
            )
            continue
        if not is_link and name.startswith("."):
            found["not_scanned"].append(
                {"root_id": rid, "relative_path": name, "reason": "hidden_directory"}
            )
            continue
        if len(found["skills"]) >= LIMITS["scan_skills"]:
            found["not_scanned"].append(
                {"root_id": rid, "relative_path": None, "reason": "scan_limit"}
            )
            return PARTIAL, count
        if is_link:
            found["skills"].append(_skill(rid, root.scope, name, "rejected", "symlink"))
        else:
            found["skills"].append(_describe_skill(rid, root.scope, Path(entry.path), name))
        count += 1
    return SCANNED, count


def scan(roots: list[Root]) -> dict:
    """Inventory the given roots. Return the report as a JSON-ready dict."""
    found: dict = {"skills": [], "excluded": [], "not_scanned": []}
    root_reports = []
    limit_reached = False
    for root in roots:
        rid = root_id(root)
        count: int | None = None
        if limit_reached:
            status = SKIPPED_SCAN_LIMIT
        else:
            status = _check_root(root)
            if status == SCANNED:
                status, count = _scan_root(root, rid, found)
                if status == UNREADABLE:
                    count = None
                limit_reached = status == PARTIAL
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
        all(r["status"] in COMPLETE_ROOT for r in root_reports)
        and not found["not_scanned"]
        and not any(s["status"] in ("unreadable", "incomplete") for s in found["skills"])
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
    """Roots that could not be scanned because of how they were given (exit code 2)."""
    return [r for r in report["roots"] if r["status"] in INPUT_ERRORS]
