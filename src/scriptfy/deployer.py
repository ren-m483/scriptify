"""Putting a validated candidate in a test skill folder, atomically (STEP 04-03).

The files of a sealed candidate are copied into a private temporary folder next to the target
(so on the same file system), read back and hashed, the target's name is claimed with an
exclusive ``mkdir``, and the temporary folder is renamed onto that empty folder: the target is
either not there or complete. The journal (``scriptfy.deploy_ledger``) gets a ``started`` before
anything is written and a ``committed`` or ``failed`` after; a lock is held throughout. If
anything fails, what this module made is taken away again, and nothing it did not make is
touched. It starts no program and runs no candidate.
"""

# exclusive mkdir, lstat and rename are used by name on purpose
# ruff: noqa: PTH101, PTH102, PTH104, PTH106, PTH108, PTH112, PTH116, PTH118, PTH208, S103

import contextlib
import fcntl
import os
import stat
import uuid
from pathlib import Path

from scriptfy import declarations, deploy_ledger

LOCK_FILE = "deploy.lock"
TMP_PREFIX = ".scriptfy-"
TMP_SUFFIX = ".tmp"
MAX_FILES = 200


class DeployError(Exception):
    """The application stopped; ``code`` is a key of ``scriptfy.deployment.STOPS``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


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
    begin, end,
) -> dict:  # fmt: skip
    """Put ``files`` in ``root/alias``; returns ``{"deployment": <record>, "folder": Path}``.

    ``verify_tree(folder)`` returns the candidate hash the folder's content has; it must be
    ``candidate_hash``, before the switch (on the temporary copy) and after it (on the target).
    ``begin()`` writes the journal's start and returns it; ``end(started, state, **fields)``
    writes the end. Raises ``DeployError`` (its ``code`` says which step) after taking away
    whatever it made, ``ValueError`` before anything is written for bad file names, and passes
    on ``deploy_ledger.Refused`` and ``StoreError`` of ``begin`` (nothing was written then).
    """
    check_names(files)
    root = Path(root)
    with locked(state_dir):
        started = begin()
        tmp = root / f"{TMP_PREFIX}{uuid.uuid4().hex[:16]}{TMP_SUFFIX}"
        target = root / alias
        claimed = switched = False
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
