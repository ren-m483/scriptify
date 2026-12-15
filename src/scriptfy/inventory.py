"""Inventory the skills directly under explicitly given roots (STEP 01-01 to 01-04).

Nothing is scanned unless the caller names a root: there is no automatic search
of the home directory. Nothing is ever written, run or followed: symbolic links
and special files are refused, and the content of a skill is only read as data
to parse its frontmatter, list its files and hash it. See docs/specs/inventory.md.

Reading is checked for changes (docs/specs/inventory.md §2): every file is
compared with what the listing saw when it is opened and after it is read, and
the folder is listed again at the end. Any difference rejects the skill.

Scopes (STEP 01-03): personal (with the claude.ai synced buckets inside it),
project, added directories (``--add-dir``) and named plugin roots. Same-name skills
are reported as conflicts with Claude Code's documented precedence; nothing is
silently picked. Scopes that are not checked are listed, never reported as empty.

Skills that Scriptfy generated (STEP 01-04) carry ``scriptfy.manifest.json`` in their
folder. They are marked ``generated`` and excluded from conversion, even when the
manifest is broken: excluding is the safe side. A name ending in ``-scriptfy`` without
that file only warns.

Evidence of where a skill came from (STEP 02-01) is gathered from the bytes already read
for the hash: the synced manifest's ``source``, a plugin manifest's ``author`` and the
copyright holders in a top-level LICENSE or NOTICE file. The origin itself is decided by
``scriptfy.provenance``, not here.

The terms of those license files are read the same way (STEP 02-02): which well-known license
each is, and which restrictions it states (``license_terms``). What they mean for the user is
decided by ``scriptfy.rights``.

Not collected (``NOT_COLLECTED``): the origin (see ``scriptfy provenance``), Git remotes and
the metadata of installed plugins. They are named instead of being guessed.
"""

import errno
import hashlib
import json
import os
import re
import stat
import unicodedata
import uuid
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from scriptfy import frontmatter, provenance, rights

SCHEMA_VERSION = 1
HASH_HEADER = b"scriptfy-content-hash-v1\n"
SKILL_FILE = "SKILL.md"
TRASH_DIR = ".trash"
# Claude Code reserves this folder name, in any capitalization, in the personal skills
# folder for skills synced from claude.ai. Inside it, one folder per bucket (ADR 0001 §2.2).
SYNCED_DIR = "synced"
STAGING_DIR = ".staging"
SYNCED_PREFIX = "anthropic-skills"
MANIFEST_FILE = "manifest.json"
PLUGIN_MANIFEST = (".claude-plugin", "plugin.json")
MANIFEST_MAX_BYTES = 1024 * 1024  # not in ADR 0002 §6; proposed in STEP 01-03
# Written by Scriptfy into every skill it generates (design §16 "manifest", STEP 01-04).
GENERATED_MANIFEST = "scriptfy.manifest.json"
GENERATED_SUFFIX = "-scriptfy"  # design §9.1 derived names: <name>-scriptfy
NOT_COLLECTED = ["origin", "git_remote", "installed_plugin_metadata"]

SCOPE_ORDER = ["personal", "synced", "project", "added", "plugin"]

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
INVALID_PLUGIN = "invalid_plugin"
COMPLETE_ROOT = {SCANNED, NO_SKILLS_DIRECTORY}
INPUT_ERRORS = {NOT_FOUND, NOT_A_DIRECTORY, UNREADABLE, SYMLINK}

WARNING_ORDER = [
    "frontmatter",
    "dynamic_command",
    "hooks",
    "broad_allowed_tools",
    "instruction_in_filename",
    "hardlink",
    "scriptfy_suffix_without_manifest",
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


# Plugin names: "non-empty, with no spaces, @, :, path separators, control characters,
# or bidirectional-formatting characters" (Claude Code plugins reference).
PLUGIN_NAME_FORBIDDEN = set("@:/\\") | {
    "\u061c", "\u200e", "\u200f", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
    "\u2066", "\u2067", "\u2068", "\u2069",
}  # fmt: skip
# Frontmatter problems after which Claude Code's reading of `name` is not known.
UNREADABLE_FRONTMATTER = {
    "invalid_encoding",
    "invalid_yaml",
    "duplicate_key",
    "nesting_too_deep",
    "not_a_mapping",
    "invalid_name",
    "name_too_long",
}
# Skills that Claude Code may load, and so may hold a name (``missing`` and
# ``unreadable`` skills cannot be loaded).
NAMED_STATUSES = {"ok", "empty", "incomplete", "rejected"}


@dataclass(frozen=True)
class Root:
    """A folder to scan. ``skills_dir`` is the folder whose children are skills."""

    scope: str  # personal, synced, project, added or plugin
    option: str  # the command-line option that named it (or the parent root's)
    given: Path  # the path as given
    skills_dir: Path
    parent_root_id: str | None = None  # synced buckets: the personal root they were found in


def personal_root(path: str) -> Root:
    given = Path(path)
    return Root("personal", "--personal-root", given, given)


def project_root(path: str) -> Root:
    given = Path(path)
    return Root("project", "--project-root", given, given / ".claude" / "skills")


def added_root(path: str) -> Root:
    """A directory added with ``--add-dir``: its ``.claude/skills`` is scanned."""
    given = Path(path)
    return Root("added", "--add-dir", given, given / ".claude" / "skills")


def plugin_root(path: str) -> Root:
    """A plugin folder named with ``--plugin-root``: its ``skills`` folder is scanned."""
    given = Path(path)
    return Root("plugin", "--plugin-root", given, given / "skills")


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
    # Walk .claude/skills (or skills) without following links Scriptfy was not given.
    current = given
    for part in root.skills_dir.relative_to(given).parts:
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


def _warnings(
    fm: frontmatter.Frontmatter | None, skill_md: bytes | None, files, stats, names
) -> list:
    """Warnings for one skill. ``names`` are its folder name and the name it is called by."""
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
        if GENERATED_MANIFEST not in files and any(
            n is not None and n.endswith(GENERATED_SUFFIX) for n in names
        ):
            found.add("scriptfy_suffix_without_manifest")
    return [w for w in WARNING_ORDER if w in found]


def _generated(files, manifest: bytes | None) -> dict | None:
    """``{"by": "scriptfy", "manifest_status": ...}`` for a generated skill, else None.

    ``manifest`` is the content read for the hash, or None when the skill was not read.
    """
    if GENERATED_MANIFEST not in files:
        return None
    if manifest is None:
        status = "not_read"
    elif len(manifest) > MANIFEST_MAX_BYTES:
        status = "too_large"
    else:
        parsed, value = _parse_json(manifest)
        ok = parsed == "ok" and isinstance(value, dict) and value.get("generated_by") == "scriptfy"
        status = "ok" if ok else "invalid"
    return {"by": "scriptfy", "manifest_status": status}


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
        warnings = _warnings(None, None, listing["files"], files, [dir_name])
        generated = _generated(files, None)
        return {
            "status": "incomplete",
            "reason": limit,
            "warnings": warnings,
            "generated": generated,
        } | listing

    digests, skill_md, manifest, licenses = {}, b"", None, {}
    try:
        for rel in listing["files"]:
            data = _read_file(skill_dir / rel, files[rel])
            digests[rel] = hashlib.sha256(data).hexdigest()
            if rel == SKILL_FILE:
                skill_md = data
            elif rel == GENERATED_MANIFEST:
                manifest = data
            elif provenance.is_license_name(rel):
                licenses[rel] = data[: provenance.LICENSE_READ_BYTES + 1]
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
    base = _declared_name(fm, dir_name)
    return {
        "_base": base,
        "name": fm.name,
        "description": fm.description,
        "frontmatter": {"status": fm.status, "problems": fm.problems},
        "warnings": _warnings(fm, skill_md, listing["files"], files, [dir_name, base]),
        "content_hash": content_hash(digests, executable),
        "generated": _generated(files, manifest),
        "evidence": provenance.license_evidence(licenses),
        "license_terms": rights.license_terms(licenses),
    } | listing


def _declared_name(fm: frontmatter.Frontmatter, dir_name: str) -> str | None:
    """The name Claude Code gives the skill, or None when it cannot be known.

    "The directory name, or the frontmatter ``name`` when you set one, becomes the
    command you type" (Claude Code skills documentation).
    """
    if fm.status == "missing_frontmatter":
        return dir_name
    if UNREADABLE_FRONTMATTER & set(fm.problems):
        return None
    if fm.name is not None:
        return fm.name
    if fm.data is not None and "name" not in fm.data:
        return dir_name
    return None  # an empty or non-string name: not guessed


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
        "invocation_name": fields.get("invocation_name"),
        "same_name_candidates": [],
        "evidence": fields.get("evidence", []),
        "license_terms": fields.get("license_terms", []),
        "generated": fields.get("generated"),
        "conversion_exclusion": "generated" if fields.get("generated") else None,
    }


def _describe_skill(rid: str, scope: str, skill_dir: Path, name: str) -> dict:
    status, reason = _probe_skill_file(skill_dir)
    if status not in ("ok", "empty"):
        return _skill(rid, scope, name, status, reason)
    fields = _inspect(skill_dir, name)
    status = fields.pop("status", status)
    reason = fields.pop("reason", reason)
    base = fields.pop("_base", None)
    fields["invocation_name"] = base if status == "ok" else None
    return _skill(rid, scope, name, status, reason, **fields)


# ------------------------------------------------------------------ small metadata files


def _no_duplicates(pairs: list) -> dict:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def _reject_constant(name: str):
    raise ValueError(f"not JSON: {name}")


def _read_json(path: Path) -> tuple[str, object]:
    """Read a small JSON file without following links. Return (status, value)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "missing", None
    except PermissionError:
        return "unreadable", None
    except NotADirectoryError:
        return "rejected", None
    if not stat.S_ISREG(st.st_mode):
        return "rejected", None  # a link, folder, FIFO or device: never opened
    if st.st_size > MANIFEST_MAX_BYTES:
        return "too_large", None
    try:
        raw = _read_file(path, st)
    except _Stop as stop:
        return ("unreadable" if stop.status == "unreadable" else "rejected"), None
    return _parse_json(raw)


def _parse_json(raw: bytes) -> tuple[str, object]:
    """Parse UTF-8 JSON with no duplicate keys and no NaN/Infinity. Return (status, value)."""
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_no_duplicates,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, ValueError, RecursionError):
        return "invalid", None
    return "ok", value


def _synced_sources(bucket: Path) -> tuple[str, dict[str, str]]:
    """Read the bucket manifest. Return (manifest status, folder name -> source)."""
    status, value = _read_json(bucket / MANIFEST_FILE)
    if status != "ok":
        return status, {}
    if not isinstance(value, dict) or not isinstance(value.get("skills"), list):
        return "invalid", {}
    entries: dict[str, list] = {}
    for item in value["skills"]:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            entries.setdefault(item["name"], []).append(item.get("source"))
    sources = {
        name: found[0]
        for name, found in entries.items()
        if len(found) == 1 and isinstance(found[0], str)
    }
    return "ok", sources


def valid_plugin_name(name: object) -> bool:
    return (
        isinstance(name, str)
        and name != ""
        and not any(
            char.isspace() or char in PLUGIN_NAME_FORBIDDEN or unicodedata.category(char) == "Cc"
            for char in name
        )
    )


def _plugin_manifest(root: Root) -> tuple[str, str | None, bool, str | None]:
    """Return (manifest status, plugin name or None if invalid, has a ``skills`` key, author)."""
    folder = root.given / PLUGIN_MANIFEST[0]
    try:
        st = os.lstat(folder)
    except FileNotFoundError:
        st = None
    except PermissionError:
        return "unreadable", None, False, None
    if st is None:
        name = root.given.resolve().name  # no manifest: the folder name, as with --plugin-dir
        return "missing", (name if valid_plugin_name(name) else None), False, None
    if not stat.S_ISDIR(st.st_mode):
        return "rejected", None, False, None
    status, value = _read_json(folder / PLUGIN_MANIFEST[1])
    if status == "missing":
        name = root.given.resolve().name
        return "missing", (name if valid_plugin_name(name) else None), False, None
    if status != "ok":
        return status, None, False, None
    if not isinstance(value, dict) or not valid_plugin_name(value.get("name")):
        return "invalid", None, False, None
    return "ok", value["name"], "skills" in value, provenance.plugin_author(value.get("author"))


# ------------------------------------------------------------------ scanning roots


def _is_synced_folder(name: str) -> bool:
    return name.lower() == SYNCED_DIR


def _scan_root(root: Root, rid: str, found: dict) -> tuple[str, int, Path | None]:
    """Add the skills of one root to ``found``.

    Return (root status, skill count, the synced folder of a personal root or None).
    """
    try:
        with os.scandir(root.skills_dir) as entries:
            children = sorted(entries, key=lambda entry: os.fsencode(entry.name))
    except PermissionError:
        return UNREADABLE, 0, None
    count = 0
    synced = None
    for entry in children:
        name = entry.name
        is_link = entry.is_symlink()
        if not is_link and not entry.is_dir(follow_symlinks=False):
            continue  # loose files are not skills
        if root.scope == "personal" and _is_synced_folder(name):
            if is_link:
                found["not_scanned"].append(
                    {"root_id": rid, "relative_path": name, "reason": "symlink"}
                )
            else:
                synced = Path(entry.path)
            continue
        if not is_link and name == TRASH_DIR:
            found["excluded"].append({"root_id": rid, "relative_path": name, "reason": "trash"})
            continue
        if not is_link and root.scope == "synced" and name == STAGING_DIR:
            found["excluded"].append({"root_id": rid, "relative_path": name, "reason": "staging"})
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
            return PARTIAL, count, None
        if is_link:
            found["skills"].append(_skill(rid, root.scope, name, "rejected", "symlink"))
        else:
            found["skills"].append(_describe_skill(rid, root.scope, Path(entry.path), name))
        count += 1
    return SCANNED, count, synced


def _synced_buckets(folder: Path, parent: Root, parent_id: str, found: dict) -> list[Root]:
    """The buckets inside a personal root's synced folder, as roots of their own."""
    rel = folder.name
    try:
        with os.scandir(folder) as entries:
            children = sorted(entries, key=lambda entry: os.fsencode(entry.name))
    except PermissionError:
        found["not_scanned"].append(
            {"root_id": parent_id, "relative_path": rel, "reason": "directory_unreadable"}
        )
        return []
    buckets = []
    for entry in children:
        where = f"{rel}/{entry.name}"
        if entry.is_symlink():
            found["not_scanned"].append(
                {"root_id": parent_id, "relative_path": where, "reason": "symlink"}
            )
        elif not entry.is_dir(follow_symlinks=False):
            continue  # marker files such as .bucket-<id>
        elif entry.name.startswith("."):
            found["not_scanned"].append(
                {"root_id": parent_id, "relative_path": where, "reason": "hidden_directory"}
            )
        else:
            path = Path(entry.path)
            buckets.append(Root("synced", parent.option, path, path, parent_id))
    return buckets


def _legacy_commands(root: Root, rid: str, found: dict) -> None:
    """Record a ``.claude/commands`` folder next to the skills, without reading it."""
    try:
        if stat.S_ISLNK(os.lstat(root.given / ".claude").st_mode):
            return
        os.lstat(root.given / ".claude" / "commands")
    except OSError:
        return
    found["not_scanned"].append(
        {"root_id": rid, "relative_path": None, "reason": "legacy_commands_not_supported"}
    )


def _root_report(root: Root, rid: str, status: str, count: int | None, **extra) -> dict:
    return {
        "root_id": rid,
        "scope": root.scope,
        "option": root.option,
        "status": status,
        "skill_count": count,
        "parent_root_id": root.parent_root_id,
        "plugin_name": extra.get("plugin_name"),
        "manifest_status": extra.get("manifest_status"),
    }


class _Scan:
    """One inventory run: the roots, in order, and everything found in them."""

    def __init__(self) -> None:
        self.found: dict = {"skills": [], "excluded": [], "not_scanned": []}
        self.roots: list[dict] = []
        self.root_objects: dict[str, Root] = {}
        self.limit_reached = False

    def _skipped(self, root: Root, rid: str, **extra) -> None:
        self.roots.append(_root_report(root, rid, SKIPPED_SCAN_LIMIT, None, **extra))

    def scan_skills(self, root: Root, rid: str, **extra) -> Path | None:
        if self.limit_reached:
            self._skipped(root, rid, **extra)
            return None
        status, count, synced = _scan_root(root, rid, self.found)
        self.limit_reached = status == PARTIAL
        self.roots.append(
            _root_report(root, rid, status, None if status == UNREADABLE else count, **extra)
        )
        return synced

    def add(self, root: Root) -> None:
        rid = root_id(root)
        self.root_objects[rid] = root
        if self.limit_reached:
            self._skipped(root, rid)
            return
        status = _check_root(root)
        if root.scope == "plugin" and status not in INPUT_ERRORS:
            self.add_plugin(root, rid, status)
            return
        if root.scope in ("project", "added") and status in COMPLETE_ROOT:
            _legacy_commands(root, rid, self.found)
        if status != SCANNED:
            count = 0 if status == NO_SKILLS_DIRECTORY else None
            self.roots.append(_root_report(root, rid, status, count))
            return
        synced = self.scan_skills(root, rid)
        if synced is not None:
            for bucket in _synced_buckets(synced, root, rid, self.found):
                self.add_bucket(bucket)

    def add_bucket(self, bucket: Root) -> None:
        rid = root_id(bucket)
        self.root_objects[rid] = bucket
        manifest, sources = _synced_sources(bucket.skills_dir)
        first = len(self.found["skills"])
        self.scan_skills(bucket, rid, manifest_status=manifest)
        for skill in self.found["skills"][first:]:
            source = sources.get(skill["relative_path"])
            if source is not None:
                skill["evidence"] = [
                    {"kind": "synced_manifest", "source": source},
                    *skill["evidence"],
                ]
            if skill["invocation_name"] is not None:
                skill["invocation_name"] = f"{SYNCED_PREFIX}:{skill['invocation_name']}"

    def add_plugin(self, root: Root, rid: str, status: str) -> None:
        manifest, name, custom_paths, author = _plugin_manifest(root)
        if name is None:
            self.roots.append(
                _root_report(root, rid, INVALID_PLUGIN, None, manifest_status=manifest)
            )
            return
        if custom_paths:
            self.found["not_scanned"].append(
                {
                    "root_id": rid,
                    "relative_path": None,
                    "reason": "custom_skill_paths_not_supported",
                }
            )
        extra = {"plugin_name": name, "manifest_status": manifest}
        if status != SCANNED:
            if not custom_paths and _exists(root.given / SKILL_FILE):
                self.found["not_scanned"].append(
                    {
                        "root_id": rid,
                        "relative_path": None,
                        "reason": "single_skill_plugin_not_supported",
                    }
                )
            self.roots.append(_root_report(root, rid, status, 0, **extra))
            return
        first = len(self.found["skills"])
        self.scan_skills(root, rid, **extra)
        for skill in self.found["skills"][first:]:
            if author is not None:
                skill["evidence"] = [
                    {"kind": "plugin_manifest", "author": author},
                    *skill["evidence"],
                ]
            if skill["invocation_name"] is not None:
                skill["invocation_name"] = f"{name}:{skill['invocation_name']}"


def _exists(path: Path) -> bool:
    try:
        os.lstat(path)
    except OSError:
        return False
    return True


# ------------------------------------------------------------------ same-name conflicts


def _plain_names(skill: dict) -> set[str]:
    """Short names a skill may answer to: its declared name and its folder name."""
    if skill["status"] not in NAMED_STATUSES:
        return set()
    names = {skill["relative_path"]}
    invocation = skill["invocation_name"]
    if invocation is not None:
        names.add(
            invocation.split(":", 1)[1] if skill["scope"] in ("synced", "plugin") else invocation
        )
    return names


def _conflict_keys(skill: dict, plugin_names: dict[str, str]) -> set[str]:
    names = _plain_names(skill)
    if skill["scope"] == "plugin":
        plugin = plugin_names.get(skill["root_id"])
        return {f"{plugin}:{name}" for name in names} if plugin else set()
    return names


def _resolve(members: list[dict], plugin_scope: bool, order: dict, added_names: dict) -> tuple:
    """Return (winner skill_id or None, {skill_id: resolution}) for one shared name."""
    result = {m["skill_id"]: "unknown" for m in members}
    if plugin_scope:
        return None, result
    by_scope: dict[str, list[dict]] = {}
    for member in members:
        by_scope.setdefault(member["scope"], []).append(member)
    top = next((scope for scope in ("personal", "project", "added") if scope in by_scope), None)
    if top is None:  # only synced skills share the name
        return None, result
    contenders = by_scope[top]
    if top == "added":
        first_root = min(order[m["root_id"]] for m in contenders)
        contenders = [m for m in contenders if order[m["root_id"]] == first_root]
    winner = contenders[0]["skill_id"] if len(contenders) == 1 else None
    if winner is not None:
        result[winner] = "runs"
    per_root: dict[str, int] = {}
    for member in by_scope.get("added", []):
        per_root[member["root_id"]] = per_root.get(member["root_id"], 0) + 1
    for member in members:
        sid = member["skill_id"]
        if sid == winner or member in contenders:
            continue
        if member["scope"] == "project":
            result[sid] = "shadowed"
        elif member["scope"] == "synced":
            result[sid] = "full_name_only"
        elif member["scope"] == "added":
            folder = added_names[member["root_id"]]
            unique_folder = list(added_names.values()).count(folder) == 1
            if unique_folder and per_root[member["root_id"]] == 1:
                result[sid] = "prefixed"
    return winner, result


def _conflicts(scan: _Scan) -> list[dict]:
    skills = scan.found["skills"]
    order = {r["root_id"]: index for index, r in enumerate(scan.roots)}
    plugin_names = {r["root_id"]: r["plugin_name"] for r in scan.roots if r["plugin_name"]}
    added_names = {
        rid: root.given.resolve().name
        for rid, root in scan.root_objects.items()
        if root.scope == "added"
    }
    groups: dict[str, list[dict]] = {}
    for skill in skills:
        for key in _conflict_keys(skill, plugin_names):
            groups.setdefault(key, []).append(skill)
    conflicts = []
    for key in sorted(groups, key=lambda name: name.encode("utf-8")):
        members = groups[key]
        if len(members) < 2:
            continue
        winner, resolution = _resolve(members, members[0]["scope"] == "plugin", order, added_names)
        conflicts.append(
            {
                "name": key,
                "winner": winner,
                "members": [
                    {
                        "skill_id": m["skill_id"],
                        "scope": m["scope"],
                        "resolution": resolution[m["skill_id"]],
                    }
                    for m in members
                ],
            }
        )
        for member in members:
            for other in members:
                candidates = member["same_name_candidates"]
                if other is not member and other["skill_id"] not in candidates:
                    candidates.append(other["skill_id"])
    position = {s["skill_id"]: index for index, s in enumerate(skills)}
    for skill in skills:
        skill["same_name_candidates"].sort(key=position.__getitem__)
    return conflicts


# ------------------------------------------------------------------ the report


def _scopes_not_checked(roots: list[Root]) -> list[dict]:
    given = {root.scope for root in roots}
    entries = [
        {"scope": scope, "reason": "not_requested"}
        for scope in ("personal", "project", "added")
        if scope not in given
    ]
    entries.append(
        {
            "scope": "plugin",
            "reason": "only_named_plugin_roots" if "plugin" in given else "not_requested",
        }
    )
    entries += [
        {"scope": "enterprise", "reason": "path_unconfirmed"},
        {"scope": "project_parent_directories", "reason": "not_supported"},
        {"scope": "nested", "reason": "not_supported"},
        {"scope": "bundled", "reason": "not_listable"},
        {"scope": "mcp", "reason": "not_supported"},
        {"scope": "legacy_commands", "reason": "not_supported"},
    ]
    return entries


def scan(roots: list[Root]) -> dict:
    """Inventory the given roots. Return the report as a JSON-ready dict."""
    ordered = sorted(roots, key=lambda root: SCOPE_ORDER.index(root.scope))
    run = _Scan()
    for root in ordered:
        run.add(root)
    conflicts = _conflicts(run)
    found = run.found
    complete = (
        all(r["status"] in COMPLETE_ROOT for r in run.roots)
        and not found["not_scanned"]
        and not any(s["status"] in ("unreadable", "incomplete") for s in found["skills"])
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "scan_id": uuid.uuid4().hex,
        "tool": {"name": "scriptfy", "version": version("scriptfy")},
        "roots": run.roots,
        "coverage": {
            "status": "complete" if complete else "incomplete",
            "not_scanned": found["not_scanned"],
            "scopes_not_checked": _scopes_not_checked(ordered),
        },
        "skills": found["skills"],
        "conflicts": conflicts,
        "excluded": found["excluded"],
        "not_collected": list(NOT_COLLECTED),
    }


def unscanned_roots(report: dict) -> list[dict]:
    """Roots that could not be scanned because of how they were given (exit code 2)."""
    return [r for r in report["roots"] if r["status"] in INPUT_ERRORS]


def scanned_folders(roots: list[Root]) -> list[Path]:
    """Folders whose contents a scan reads: nothing may be written inside them."""
    return [root.given if root.scope == "plugin" else root.skills_dir for root in roots]


def inside_scanned(path: Path | str, roots: list[Root]) -> bool:
    """True if ``path`` is, or lies inside, a folder whose contents a scan reads."""
    real = Path(os.path.realpath(path))
    for folder in scanned_folders(roots):
        base = Path(os.path.realpath(folder))
        if real == base or base in real.parents:
            return True
    return False
