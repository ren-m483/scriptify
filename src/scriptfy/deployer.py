"""Putting a validated candidate in a test skill folder, atomically (STEPs 04-03, 04-04).

The files of a sealed candidate are copied into a private temporary folder next to the target
(so on the same file system), read back and hashed, the target's name is claimed with an
exclusive ``mkdir``, and the temporary folder is renamed onto that empty folder: the target is
either not there or complete. The journal (``scriptfy.deploy_ledger``) gets a ``started`` before
anything is written and a ``committed`` or ``failed`` after; a lock is held throughout. If
anything fails, what this module made is taken away again, and nothing it did not make is
touched. It starts no program and runs no candidate.

STEP 04-04 adds what comes after the first application. Every generation is also stored under
the state folder (``store_generation``), which is where a later rollback gets the previous one
from and what a hand-edited folder is compared with. ``replace`` puts a new generation over the
one in place, takes it away, or brings the previous one back: the old folder is moved aside
(not removed) and stays until the journal says ``committed``. Edits found in the folder are
copied aside first (``quarantine_copy``). If a process dies half-way, only a ``started`` is left;
``recover`` puts the folder back to what it was before, from what is on the disk and what the
journal says, and touches nothing it cannot account for.
"""

# exclusive mkdir, lstat and rename are used by name on purpose
# ruff: noqa: PTH101, PTH102, PTH104, PTH106, PTH108, PTH112, PTH116, PTH118, PTH208, S103

import contextlib
import fcntl
import hashlib
import os
import re
import stat
import uuid
from pathlib import Path

from scriptfy import declarations, deploy_ledger, deployment

LOCK_FILE = "deploy.lock"
TMP_PREFIX = ".scriptfy-"
TMP_SUFFIX = ".tmp"
OLD_SUFFIX = ".old"
GENERATIONS = "generations"
QUARANTINE = "quarantine"
MAX_FILES = 200
MAX_OBSERVED = 1000
MAX_EDIT_FILE = 1024 * 1024
_GENERATION_ID = re.compile(r"^[0-9a-f]{32}\Z")
_QUARANTINE_NAME = re.compile(r"^edited-[0-9a-f]{16}\Z")


class DeployError(Exception):
    """The application stopped; ``code`` is a key of ``scriptfy.deployment.STOPS``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class GateRefused(Exception):
    """The approval could not be used (``reason`` is a code of ``scriptfy.policy.REFUSALS``).
    Raised by the ``gate`` of ``replace`` and ``recover`` before anything is written."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def tmp_name(token: str) -> str:
    return f"{TMP_PREFIX}{token}{TMP_SUFFIX}"


def old_name(token: str) -> str:
    return f"{TMP_PREFIX}{token}{OLD_SUFFIX}"


# ------------------------------------------------------------------ looking at a root


def root_facts(path) -> dict:
    """What can be seen of a target folder, without following a link at its own name."""
    given = os.fspath(path)
    try:
        info = os.lstat(given)
    except OSError:
        return {
            "given": given, "resolved": os.path.realpath(given), "exists": False,
            "is_symlink": False, "is_dir": False, "uid": None, "mode": None,
        }  # fmt: skip
    resolved = os.path.realpath(given)
    return {
        "given": given,
        "resolved": resolved,
        "exists": True,
        "is_symlink": stat.S_ISLNK(info.st_mode),
        "is_dir": os.path.isdir(resolved),
        "uid": info.st_uid,
        "mode": stat.S_IMODE(info.st_mode)
        if not stat.S_ISLNK(info.st_mode)
        else stat.S_IMODE(os.stat(resolved).st_mode),
    }


def list_entries(root) -> list[str]:
    """Every name in the folder, hidden ones included (none if it cannot be listed)."""
    try:
        return sorted(os.listdir(root))
    except OSError:
        return []


# ------------------------------------------------------------------ the lock


@contextlib.contextmanager
def locked(state_dir):
    """Hold the application lock. Raises ``DeployError("busy")`` if another process holds it."""
    state_dir = Path(state_dir)
    try:
        declarations._ensure_directory(state_dir)  # noqa: SLF001 - the same private folder rules
        fd = os.open(
            state_dir / LOCK_FILE, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600
        )
    except (OSError, declarations.StoreError):
        raise DeployError("journal_failed") from None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise DeployError("busy") from None
        yield
    finally:
        os.close(fd)  # closing releases the lock


# ------------------------------------------------------------------ the files


def check_names(files: dict) -> None:
    if not files:
        raise ValueError("the candidate has no files")
    if len(files) > MAX_FILES:
        raise ValueError("the candidate has too many files")
    for name in files:
        parts = name.split("/") if isinstance(name, str) else [""]
        if (
            not isinstance(name, str)
            or not name
            or name.startswith("/")
            or "\\" in name
            or "\0" in name
            or any(part in ("", ".", "..") for part in parts)
        ):
            raise ValueError("an unsafe file name was given")  # a file name, not a path to open


def _write_tree(folder: Path, files: dict[str, bytes]) -> None:
    for name in sorted(files):
        path = folder / name
        parent = path.parent
        while parent != folder and not parent.exists():
            parent = parent.parent
        for part in path.parent.relative_to(parent).parts:
            parent = parent / part
            os.mkdir(parent, 0o700)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        fd = os.open(path, flags, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(files[name])
            handle.flush()
            os.fsync(handle.fileno())


def _open_up(folder: Path) -> None:
    """Give a finished copy its ordinary modes (it was private while it was being made)."""
    for current, dirs, names in os.walk(folder, followlinks=False):
        for name in names:
            os.chmod(os.path.join(current, name), 0o644)
        for name in dirs:
            os.chmod(os.path.join(current, name), 0o755)
    os.chmod(folder, 0o755)


def _claim(target: Path) -> None:
    """Take the target's name with an exclusive ``mkdir``: it fails if anything has that name."""
    try:
        os.mkdir(target, 0o700)
    except FileExistsError:
        raise DeployError("conflict_race") from None
    except OSError:
        raise DeployError("switch_failed") from None


def _switch(tmp: Path, target: Path) -> None:
    """Put the finished copy in place: a rename onto the empty folder just claimed."""
    os.rename(tmp, target)


def _move(src: Path, dst: Path) -> None:
    """Rename a folder of this module's own onto a name that is free (atomic)."""
    os.rename(src, dst)


def _remove_tree(path: Path) -> None:
    """Remove a folder this module made, without following any link."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(info.st_mode):
        os.unlink(path)
        return
    os.chmod(path, 0o700)
    with os.scandir(path) as entries:
        for entry in list(entries):
            if entry.is_dir(follow_symlinks=False):
                _remove_tree(Path(entry.path))
            else:
                os.unlink(entry.path)
    os.rmdir(path)


# ------------------------------------------------------------------ the application


def apply(
    state_dir, root, alias: str, files: dict[str, bytes], *, candidate_hash: str, verify_tree,
    begin, end, archive=None, unarchive=None,
) -> dict:  # fmt: skip
    """Put ``files`` in ``root/alias``; returns ``{"deployment": <record>, "folder": Path}``.

    ``verify_tree(folder)`` returns the candidate hash the folder's content has; it must be
    ``candidate_hash``, before the switch (on the temporary copy) and after it (on the target).
    ``begin()`` writes the journal's start and returns it; ``end(started, state, **fields)``
    writes the end. Raises ``DeployError`` (its ``code`` says which step) after taking away
    whatever it made, ``ValueError`` before anything is written for bad file names, and passes
    on ``deploy_ledger.Refused`` and ``StoreError`` of ``begin`` (nothing was written then).

    ``archive(started)`` (optional) stores the generation under the state folder once the copy
    has been read back and before it is switched in; ``unarchive(started)`` takes it away again
    if the application fails afterwards.
    """
    check_names(files)
    root = Path(root)
    with locked(state_dir):
        started = begin()
        tmp = root / tmp_name(started["work_token"])
        target = root / alias
        claimed = switched = archived = False
        passed: BaseException | None = None
        failure: DeployError | None = None
        try:
            try:
                os.mkdir(tmp, 0o700)
                _write_tree(tmp, files)
            except OSError:
                raise DeployError("copy_failed") from None
            try:
                found = verify_tree(tmp)
            except Exception:  # noqa: BLE001 - whatever went wrong reading it back
                raise DeployError("verify_failed") from None
            if found != candidate_hash:
                raise DeployError("verify_failed")
            if archive is not None:
                archived = True
                try:
                    archive(started)
                except DeployError:
                    raise
                except Exception:  # noqa: BLE001 - whatever went wrong storing it
                    raise DeployError("archive_failed") from None
            try:
                _open_up(tmp)
            except OSError:
                raise DeployError("copy_failed") from None
            _claim(target)
            claimed = True
            try:
                _switch(tmp, target)
            except OSError:
                raise DeployError("switch_failed") from None
            switched, claimed = True, False
            try:
                again = verify_tree(target)
            except Exception:  # noqa: BLE001
                raise DeployError("post_verify_failed") from None
            if again != candidate_hash:
                raise DeployError("post_verify_failed")
            try:
                done = end(started, "committed", artifact_hash=again)
            except (declarations.StoreError, deploy_ledger.Refused, ValueError, OSError):
                raise DeployError("record_failed") from None
            return {"deployment": done, "folder": target}
        except DeployError as exc:
            failure = exc
        except BaseException as exc:  # an interrupt: clean up, say so, and pass it on
            failure = DeployError("aborted")
            passed = exc
        finally:
            if failure is not None:
                _undo(target, tmp, claimed=claimed, switched=switched)
                if archived and unarchive is not None:
                    with contextlib.suppress(Exception):
                        unarchive(started)
                with contextlib.suppress(Exception):
                    end(started, "failed", reason=failure.code)
        if passed is not None:
            raise passed
        raise failure


def _undo(target: Path, tmp: Path, *, claimed: bool, switched: bool) -> None:
    """Take away what this application made, and only that."""
    if switched:
        with contextlib.suppress(OSError):
            os.rename(target, tmp)  # out of the way, atomically, to be removed
    elif claimed:
        with contextlib.suppress(OSError):
            os.rmdir(target)
    with contextlib.suppress(OSError):
        _remove_tree(tmp)


# ------------------------------------------------------------------ reading folders (STEP 04-04)


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def observe(root, alias: str, *, verify_tree, artifact_hash) -> dict:
    """What is at ``root/alias`` now, without following a link and without changing anything.

    ``kind``: ``absent``, ``other`` (something that is not a folder) or ``dir``. For a folder:
    ``listing`` (path -> sha256 of every regular file), ``unsupported`` (links and special files,
    never followed), ``oversize`` (more entries than ``MAX_OBSERVED``), ``hash`` (what
    ``verify_tree`` makes of it, ``None`` if it cannot), ``clean`` (it is exactly the generation
    with ``artifact_hash``) and ``state_hash`` (a hash of everything listed; ``None`` if absent).
    """
    target = Path(root) / alias
    try:
        info = os.lstat(target)
    except FileNotFoundError:
        return _seen("absent", {}, [], False, None, False)
    except OSError:
        return _seen("other", {}, ["."], False, None, False)
    if not stat.S_ISDIR(info.st_mode):
        return _seen("other", {}, ["."], False, None, False)
    listing: dict[str, str] = {}
    unsupported: list[str] = []
    oversize = False
    stack = [("", target)]
    count = 0
    try:
        while stack and not oversize:
            prefix, current = stack.pop()
            with os.scandir(current) as scan:
                for entry in sorted(scan, key=lambda e: e.name):
                    count += 1
                    if count > MAX_OBSERVED:
                        oversize = True
                        break
                    relative = prefix + entry.name
                    if entry.is_symlink():
                        unsupported.append(relative)
                    elif entry.is_dir(follow_symlinks=False):
                        stack.append((relative + "/", Path(entry.path)))
                    elif entry.is_file(follow_symlinks=False):
                        listing[relative] = _file_digest(Path(entry.path))
                    else:
                        unsupported.append(relative)
    except OSError:
        unsupported.append("?")
    found = None
    if not oversize and not unsupported:
        try:
            found = verify_tree(target)
        except Exception:  # noqa: BLE001 - a folder that cannot be hashed is not a clean one
            found = None
    clean = found is not None and found == artifact_hash
    return _seen("dir", listing, sorted(unsupported), oversize, found, clean)


def _seen(kind, listing, unsupported, oversize, found, clean) -> dict:
    return {
        "kind": kind,
        "listing": listing,
        "unsupported": unsupported,
        "oversize": oversize,
        "hash": found,
        "clean": clean,
        "state_hash": None if kind == "absent" else deployment.state_hash(listing, unsupported),
    }


def _read_files(folder: Path, max_files: int, max_file: int) -> dict[str, bytes]:
    """Every regular file of a folder, by relative name. ``ValueError`` for a link, a special
    file, too many files or one that is too large (nothing is followed)."""
    files: dict[str, bytes] = {}
    stack = [("", folder)]
    while stack:
        prefix, current = stack.pop()
        with os.scandir(current) as scan:
            for entry in sorted(scan, key=lambda e: e.name):
                relative = prefix + entry.name
                if entry.is_symlink():
                    raise ValueError("a link")
                if entry.is_dir(follow_symlinks=False):
                    stack.append((relative + "/", Path(entry.path)))
                elif entry.is_file(follow_symlinks=False):
                    if len(files) >= max_files:
                        raise ValueError("too many files")
                    fd = os.open(entry.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
                    with os.fdopen(fd, "rb") as handle:
                        data = handle.read(max_file + 1)
                    if len(data) > max_file:
                        raise ValueError("a file that is too large")
                    files[relative] = data
                else:
                    raise ValueError("a special file")
    return files


def savable(folder, *, max_files: int = MAX_FILES, max_file: int = MAX_EDIT_FILE) -> bool:
    """Whether everything in a folder can be saved aside (only regular files, not too many, not
    too large; nothing is followed). A path that is not a folder cannot be saved."""
    try:
        if not stat.S_ISDIR(os.lstat(folder).st_mode):
            return False
        _read_files(Path(folder), max_files, max_file)
    except (OSError, ValueError):
        return False
    return True


# ------------------------------------------------------------------ stored generations


def generation_path(state_dir, deployment_id: str) -> Path:
    return Path(state_dir) / GENERATIONS / deployment_id


def _private_folder(path: Path) -> None:
    try:
        declarations._ensure_directory(path)  # noqa: SLF001 - the same private folder rules
    except declarations.StoreError:
        raise OSError("the folder cannot be used") from None


def store_generation(
    state_dir, deployment_id: str, files: dict, *, expect_hash, verify_tree
) -> Path:
    """Store the files of a generation under the state folder (0700/0600), read back and checked
    against ``expect_hash``. Storing the same generation again is the same; a different one under
    the same id is refused. Raises ``DeployError("archive_failed")``; leaves nothing half-made."""
    final = generation_path(state_dir, deployment_id)
    tmp = final.parent / f".{deployment_id}-{uuid.uuid4().hex[:8]}.tmp"
    try:
        if not _GENERATION_ID.match(deployment_id):
            raise ValueError("a deployment id")
        check_names(files)
        _private_folder(final.parent)
        if os.path.lexists(final):
            if verify_tree(final) != expect_hash:
                raise ValueError("another generation is stored under this id")
            return final
        os.mkdir(tmp, 0o700)
        _write_tree(tmp, files)
        if verify_tree(tmp) != expect_hash:
            raise ValueError("the stored copy does not read back as the generation")
        os.rename(tmp, final)
    except Exception:  # noqa: BLE001 - any failure leaves the generation not stored
        with contextlib.suppress(OSError):
            _remove_tree(tmp)
        raise DeployError("archive_failed") from None
    return final


def read_generation(state_dir, deployment_id: str, *, expect_hash, verify_tree) -> dict[str, bytes]:
    """The files of a stored generation, if the folder is a real one and still hashes to
    ``expect_hash``. Raises ``DeployError("archive_missing")`` otherwise."""
    try:
        if not _GENERATION_ID.match(deployment_id):
            raise ValueError("a deployment id")
        path = generation_path(state_dir, deployment_id)
        if not stat.S_ISDIR(os.lstat(path).st_mode):
            raise ValueError("not a folder")
        files = _read_files(path, MAX_FILES, MAX_EDIT_FILE * 4)
        if verify_tree(path) != expect_hash:
            raise ValueError("the stored copy changed")
    except Exception:  # noqa: BLE001 - missing, linked, changed or unreadable all mean the same
        raise DeployError("archive_missing") from None
    return files


def drop_generation(state_dir, deployment_id: str) -> None:
    """Take a stored generation away (nothing happens if it is not there)."""
    if _GENERATION_ID.match(deployment_id):
        with contextlib.suppress(OSError):
            _remove_tree(generation_path(state_dir, deployment_id))


# ------------------------------------------------------------------ edits are saved aside


def quarantine_copy(
    state_dir, name: str, folder, *, max_files: int = MAX_FILES, max_file: int = MAX_EDIT_FILE
) -> Path:
    """Copy an edited folder to ``<state>/quarantine/<name>`` (0700/0600) and check the copy.

    Only regular files are copied: a link, a special file, too many files or a file that is too
    large mean the edits cannot be saved (``DeployError("edit_not_savable")``), so the caller must
    not remove the folder. The same name is the same state, so copying again is fine.
    """
    if not _QUARANTINE_NAME.match(name):
        raise ValueError("a quarantine name is edited-<16 hex digits>")
    folder = Path(folder)
    try:
        files = _read_files(folder, max_files, max_file)
    except ValueError:
        raise DeployError("edit_not_savable") from None
    except OSError:
        raise DeployError("quarantine_failed") from None
    final = Path(state_dir) / QUARANTINE / name
    tmp = final.parent / f".{name}-{uuid.uuid4().hex[:8]}.tmp"
    try:
        _private_folder(final.parent)
        if os.path.lexists(final):
            if _read_files(final, max_files, max_file) != files:
                raise ValueError("another state is kept under this name")
            return final
        os.mkdir(tmp, 0o700)
        _write_tree(tmp, files)
        if _read_files(tmp, max_files, max_file) != files:
            raise ValueError("the copy does not read back")
        os.rename(tmp, final)
    except Exception:  # noqa: BLE001 - any failure leaves nothing half-made and nothing removed
        with contextlib.suppress(OSError):
            _remove_tree(tmp)
        raise DeployError("quarantine_failed") from None
    return final


# ------------------------------------------------------------------ replacing and rolling back


def sweep(root, tokens) -> list[str]:
    """Remove the temporary folders (``.scriptfy-<token>.tmp`` and ``.old``) of the given tokens.

    The tokens are those of transactions that ended, so nothing uses these folders any more.
    Nothing else in ``root`` is touched, and a link with such a name is removed as a link."""
    removed = []
    for token in sorted(tokens):
        if not isinstance(token, str) or not deploy_ledger.TOKEN.match(token):
            continue
        for name in (tmp_name(token), old_name(token)):
            path = Path(root) / name
            if os.path.lexists(path):
                with contextlib.suppress(OSError):
                    _remove_tree(path)
                    removed.append(name)
    return removed


def _put_back(target: Path, tmp: Path, old: Path, *, moved: bool, switched: bool) -> None:
    """Undo a replacement: the new folder out of the way, the old one back."""
    if switched:
        with contextlib.suppress(OSError):
            _move(target, tmp)
    if moved:
        with contextlib.suppress(OSError):
            _move(old, target)
    with contextlib.suppress(OSError):
        _remove_tree(tmp)


def replace(
    state_dir, root, alias: str, files, *, expected_state, observe, verify_tree, candidate_hash,
    gate, begin, end, archive=None, unarchive=None, set_aside=None, sweep=None,
) -> dict:  # fmt: skip
    """Put ``files`` in place of what is at ``root/alias`` (an update, or a rollback bringing a
    previous generation back), or take it away (``files`` is ``None``). Returns
    ``{"deployment": <record>, "folder": Path | None}``.

    Under the lock: ``sweep()`` (optional); the folder must be in the state ``expected_state``
    (``DeployError("state_changed")`` if not); ``gate()`` uses the approval (it raises
    ``GateRefused``) and returns what ``begin(...)`` needs; ``begin`` writes the journal's start;
    ``set_aside()`` (optional) saves edits aside; the files are written to a private temporary
    folder and read back (``candidate_hash`` is what they must be); ``archive(started)`` stores
    the generation; the old folder is moved aside, the new one put in place and read back; the
    journal gets ``committed``; only then is the old folder removed. Anything that fails puts the
    old folder back, takes away what was made and writes ``failed``.
    """
    if files is not None:
        check_names(files)
    root = Path(root)
    with locked(state_dir):
        if sweep is not None:
            with contextlib.suppress(Exception):
                sweep()
        seen = observe()
        if seen["state_hash"] != expected_state:
            raise DeployError("state_changed")
        started = begin(gate())
        tmp = root / tmp_name(started["work_token"])
        old = root / old_name(started["work_token"])
        target = root / alias
        moved = switched = archived = False
        passed: BaseException | None = None
        failure: DeployError | None = None
        try:
            if set_aside is not None:
                try:
                    set_aside()
                except DeployError:
                    raise
                except OSError:
                    raise DeployError("quarantine_failed") from None
            if files is not None:
                try:
                    os.mkdir(tmp, 0o700)
                    _write_tree(tmp, files)
                except OSError:
                    raise DeployError("copy_failed") from None
                try:
                    found = verify_tree(tmp)
                except Exception:  # noqa: BLE001 - whatever went wrong reading it back
                    raise DeployError("verify_failed") from None
                if found != candidate_hash:
                    raise DeployError("verify_failed")
                if archive is not None:
                    archived = True
                    try:
                        archive(started)
                    except DeployError:
                        raise
                    except Exception:  # noqa: BLE001 - whatever went wrong storing it
                        raise DeployError("archive_failed") from None
                try:
                    _open_up(tmp)
                except OSError:
                    raise DeployError("copy_failed") from None
            if seen["kind"] != "absent":
                try:
                    _move(target, old)
                except OSError:
                    raise DeployError("switch_failed") from None
                moved = True
            if files is not None:
                try:
                    _move(tmp, target)
                except OSError:
                    raise DeployError("switch_failed") from None
                switched = True
                try:
                    again = verify_tree(target)
                except Exception:  # noqa: BLE001
                    raise DeployError("post_verify_failed") from None
                if again != candidate_hash:
                    raise DeployError("post_verify_failed")
            try:
                done = end(started, "committed", artifact_hash=candidate_hash)
            except (declarations.StoreError, deploy_ledger.Refused, ValueError, OSError):
                raise DeployError("record_failed") from None
            for leftover in (old, tmp):  # the old folder is needed until the journal says so
                with contextlib.suppress(OSError):
                    _remove_tree(leftover)
            return {"deployment": done, "folder": target if files is not None else None}
        except DeployError as exc:
            failure = exc
        except BaseException as exc:  # an interrupt: put things back, say so, and pass it on
            failure = DeployError("aborted")
            passed = exc
        finally:
            if failure is not None:
                _put_back(target, tmp, old, moved=moved, switched=switched)
                if archived and unarchive is not None:
                    with contextlib.suppress(Exception):
                        unarchive(started)
                if not os.path.lexists(old):  # the old folder is back: the failure is complete
                    with contextlib.suppress(Exception):
                        end(started, "failed", reason=failure.code)
        if passed is not None:
            raise passed
        raise failure


def recovery_facts(root: Path, started: dict, seen: dict, before, after, is_untouched) -> dict:
    """What an unfinished transaction left on the disk, as ``deployment.plan_recovery`` wants it."""
    kind = seen["kind"]
    if kind == "absent":
        target = "absent"
    elif kind == "dir" and not seen["listing"] and not seen["unsupported"]:
        target = "empty" if not seen["oversize"] else "dir"
    else:
        target = "dir"
    is_new = target == "absent" if after is None else (kind == "dir" and seen["hash"] == after)
    return {
        "before": before,
        "after": after,
        "untouched": bool(is_untouched(seen)),
        "target": target,
        "target_is_new": is_new,
        "old": os.path.lexists(root / old_name(started["work_token"])),
        "tmp": os.path.lexists(root / tmp_name(started["work_token"])),
    }


def recover(
    state_dir, root, alias: str, *, started: dict, expected_state, observe, before, after,
    is_untouched, gate, end, verify_tree, restore, sweep=None,
) -> dict:  # fmt: skip
    """Put the folder back to what it was before an unfinished transaction, and close its record.

    ``started`` is the unfinished ``started`` record; ``before`` is the content hash that was in
    place before it (``None`` if none), ``after`` what it was putting there (``None`` if it was
    taking everything away); ``is_untouched(seen)`` says whether the folder is exactly as it was
    when the transaction began; ``restore()`` returns the files of the generation in place, from
    its stored copy. What is on the disk is judged by ``deployment.plan_recovery``: a folder that
    is neither what was there nor what was being put there is not touched
    (``DeployError("recovery_unsafe")``). Every step can be repeated, so a recovery that stopped
    half-way is finished by running it again. Returns ``{"deployment": <record>, "steps": [...]}``.
    """
    root = Path(root)
    with locked(state_dir):
        if sweep is not None:
            with contextlib.suppress(Exception):
                sweep()
        seen = observe()
        if seen["state_hash"] != expected_state:
            raise DeployError("state_changed")
        planned = deployment.plan_recovery(
            recovery_facts(root, started, seen, before, after, is_untouched)
        )
        if planned["unsafe"] is not None:
            raise DeployError("recovery_unsafe")
        gate()
        token = started["work_token"]
        tmp, old, target = root / tmp_name(token), root / old_name(token), root / alias
        try:
            for step in planned["steps"]:
                if step == "remove_tmp":
                    _remove_tree(tmp)
                elif step == "remove_target":
                    _remove_tree(target)
                elif step == "rmdir_target":
                    os.rmdir(target)
                elif step == "restore_old":
                    _move(old, target)
                elif step == "restore_archive":
                    files = restore()
                    os.mkdir(tmp, 0o700)
                    _write_tree(tmp, files)
                    if verify_tree(tmp) != before:
                        raise DeployError("recovery_unsafe")
                    _open_up(tmp)
                    _move(tmp, target)
        except OSError:
            with contextlib.suppress(OSError):
                _remove_tree(tmp)
            raise DeployError("switch_failed") from None
        if started["action"] == "apply":
            drop_generation(state_dir, started["deployment_id"])
        closed = end(started, "failed", reason="recovered")
        return {"deployment": closed, "steps": planned["steps"]}
