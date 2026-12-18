"""The version of the ``python3`` of this computer (STEP 04-09, ADR 0010 section 12.3 B).

An applied skill's program is started by Claude Code with the ``python3`` it finds on the PATH.
Before an alias is applied, Scriptfy asks that ``python3`` for its version, to compare it with the
oldest Python the candidate says it needs. This is the only place besides ``runner.py`` that
starts a program, and it starts exactly one thing: ``python3 -I -c <print the version>``. It never
runs a candidate or an input file, the environment holds only PATH, and a relative PATH entry is
never used. Whatever cannot be read gives ``{"found": None, "reason": ...}``, never an error.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

CODE = "import sys; print('%d.%d.%d' % sys.version_info[:3])"
MAX_OUTPUT = 4096
_VERSION = re.compile(r"^\d{1,2}\.\d{1,3}\.\d{1,3}\Z")


def probe(path: str | None = None, timeout: float = 10.0) -> dict:
    """``{"found": "3.9.6", "reason": None}`` or ``{"found": None, "reason": <why not>}``."""
    search = os.environ.get("PATH", "") if path is None else path
    folders = [f for f in search.split(os.pathsep) if f and Path(f).is_absolute()]
    joined = os.pathsep.join(folders)
    located = shutil.which("python3", path=joined) if folders else None
    if located is None:
        return {"found": None, "reason": "no python3 was found on the PATH"}
    try:
        done = subprocess.run(  # noqa: S603 - an argument list; it only asks for a version
            [str(Path(located).absolute()), "-I", "-c", CODE],
            env={"PATH": joined}, capture_output=True, timeout=timeout, check=False,
            stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return {"found": None, "reason": "python3 timed out"}
    except OSError:
        return {"found": None, "reason": "python3 could not be started"}
    if done.returncode != 0:
        return {"found": None, "reason": "python3 failed when asked for its version"}
    version = done.stdout[:MAX_OUTPUT].decode("utf-8", "replace").strip()
    if not _VERSION.match(version):
        return {"found": None, "reason": "python3 gave an answer that is not a version"}
    return {"found": version, "reason": None}
