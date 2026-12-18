"""The two one-purpose programs a measurement session may run (STEP 04-07; changed in STEPs
04-11 and 04-12).

``candidate_main``  runs the SEALED candidate of the direct-argument kind in the isolated
                    container: ``run-candidate --csv FILE --out DIR`` (the CSV's path is given
                    to the program as ``--csv /in/<name>``; there is no request file). Like the
                    real ``run.py`` it does NOT make DIR (STEP 04-11; the earlier wrapper made
                    it, which hid the failure of STEP 04-09): if DIR is missing it prints the
                    program's own error line and exits 2, without running anything. STEP 04-12:
                    DIR may be any EXISTING folder inside the session, also the session's own
                    folder and one that is not empty (the real program asks for neither); a
                    ``result.json`` that is already there is replaced (the program opens it
                    with "w"); a link is never followed.
``sandbox_main``    runs ONE Python script that the original's model wrote, in the same kind of
                    container: ``run-sandbox SCRIPT.py``. This is how the original skill is given
                    "Bash" without anything the model writes ever running on the host
                    (ADR 0006 amendment 1, ADR 0010 proposal 2).

Both are used through a small launcher the harness writes for each session, outside the folder the
model may write to. Neither can start a program itself: they call ``runner.execute`` only.

What they refuse (exit 3, nothing run): a path outside the session's folder, a link, a file that
is too large or has the wrong kind of name, a candidate that is not the sealed, validated one
named in the config. If the container cannot be started they say so and exit 7: they never run
anything on the host. Exit 2 is a bad command line or a wrong config.

The sandbox: ``/in/<csv name>`` (read-only) holds the one input file of the session; the script
runs as ``python3 -I`` in a container with no network, a read-only file system, a user that is
not root, 512 MiB, 64 processes, 60 seconds. It may write only to ``/out``; what it wrote there
(a few small files) is copied to ``<session>/sandbox-out/`` for the model to read. Its standard
output (at most 16 KiB) is printed. The container is removed afterwards.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path[:0] = [str(REPO / "docs" / "evidence" / "STEP-04-02")]

import candidate_runner as base  # noqa: E402

from scriptfy import casecheck, plan, runner  # noqa: E402

EXIT_USAGE, EXIT_REFUSED, EXIT_NOT_RUN = base.EXIT_USAGE, base.EXIT_REFUSED, base.EXIT_NOT_RUN
EXIT_PROGRAM_ERROR = 2  # the exit code of ``run.py`` for an error result or an unwritable result
OUT_MISSING = {
    "schema_version": 1, "status": "error", "summary": "the result file cannot be written",
    "artifacts": [], "warnings": [], "needs_ai": False,
}  # fmt: skip
Refused = base.Refused
MAX_SCRIPT_BYTES = 64 * 1024
MAX_CSV_BYTES = base.MAX_CSV_BYTES
MAX_STDOUT_SHOWN = 16 * 1024
MAX_STDERR_SHOWN = 2048
CANDIDATE_KEYS = base.CONFIG_KEYS
SANDBOX_KEYS = ("session_dir", "input", "runs")
SANDBOX_OUT = "sandbox-out"
SCRIPT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.py\Z")
SCRIPT_IN_CONTAINER = "scripts/run.py"
SANDBOX_LIMITS = runner.Limits(timeout_seconds=60, stdout_bytes=MAX_STDOUT_SHOWN)


def _csv(session: Path, given: str, what: str) -> tuple[str, bytes]:
    path = base._inside(session, given, what)
    if not base._SAFE.match(path.name) or path.name == casecheck.INPUT_NAME:
        raise Refused("the CSV's file name cannot be used inside the container")
    try:
        return path.name, plan.read_bytes(path, MAX_CSV_BYTES)
    except plan.PlanError:
        raise Refused(f"{what} is not a readable file of at most 1 MiB") from None


def _exit(run: dict) -> int:
    return run["exit_code"] if isinstance(run["exit_code"], int) else 1


# ------------------------------------------------------------------ the candidate


def _out_folder(session: Path, given: str) -> Path:
    """``--out`` as an absolute path: the session's folder or one inside it, no link on the way.

    It need not exist (the caller says what the program says) and need not be empty: the real
    ``run.py`` asks for neither. A parent of the session, or anything outside it, is refused.
    """
    path = Path(given)
    if not path.is_absolute():
        path = Path.cwd() / path
    path = Path(os.path.normpath(path))
    if session not in (path, *path.parents):
        raise Refused("--out is outside this session's folder")
    probe = path
    while probe != session:
        if probe.is_symlink():
            raise Refused("--out goes through a link")
        probe = probe.parent
    if path.exists() and not path.is_dir():
        raise Refused("--out is not a folder")
    return path


def _write_result(out: Path, result: bytes) -> None:
    """Write ``result.json`` into ``out`` as the program does (``"w"``): replace a file of that
    name. A link of that name is refused and never followed."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
    try:
        fd = os.open(out / "result.json", flags, 0o600)
    except OSError:
        raise Refused("result.json cannot be written here (a link or not writable)") from None
    with os.fdopen(fd, "wb") as handle:
        handle.write(result)


def _run_candidate(config: dict, args: argparse.Namespace) -> int:
    session = Path(os.path.realpath(config["session_dir"]))
    name, data = _csv(session, args.csv, "--csv")
    out = _out_folder(session, args.out)
    files, manifest, _ = base._sealed_candidate(config)
    runtime = manifest["runtime"]
    if "{input_path}" not in runtime["command"]:
        raise Refused("this candidate does not take the CSV path as an argument")
    if not out.is_dir():
        # ``run.py`` does not make its --out folder (a ``mkdir`` in a candidate is refused by the
        # static check, rule C107); this wrapper does not make it either, and says what the
        # program says (nothing is run in the container).
        print(json.dumps(OUT_MISSING))
        return EXIT_PROGRAM_ERROR
    command = runner.container_command(runtime["command"], runtime["entry"], name)
    limits = runner.Limits(
        timeout_seconds=runtime["timeout_seconds"], stdout_bytes=runtime["stdout_max_bytes"]
    )
    run = runner.execute(
        files, command, {name: data}, base_dir=config["runs"], limits=limits,
        env=runner.docker_env(),
    )  # fmt: skip
    if run["infra_error"]:
        print(f"not run: {run['infra_error']}", file=sys.stderr)
        return EXIT_NOT_RUN
    result = run["out_files"].get("result.json")
    if result is not None:
        _write_result(out, result)
    sys.stdout.write(run["stdout"][: base.MAX_STDOUT_SHOWN].decode("utf-8", "replace"))
    sys.stdout.flush()
    return _exit(run)


def candidate_main(config: dict, argv: list[str]) -> int:
    """The entry point of ``run-candidate``. ``config`` names the session and the candidate."""
    if set(config) != set(CANDIDATE_KEYS):
        print("the wrapper's config is wrong", file=sys.stderr)
        return EXIT_USAGE
    parser = argparse.ArgumentParser(prog="run.py", description="Summarize a sales CSV.")
    parser.add_argument("--csv", required=True)
    parser.add_argument("--out", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else 0
    try:
        return _run_candidate(config, args)
    except (Refused, base.isolated_run.CandidateError, plan.PlanError, runner.RunnerError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED


# ------------------------------------------------------------------ the sandbox


def _clear_sandbox_out(folder: Path) -> None:
    """Make ``sandbox-out`` an empty real folder (what an earlier run left is removed)."""
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise Refused("sandbox-out is not a plain folder")
    folder.mkdir(mode=0o700, exist_ok=True)
    for entry in folder.iterdir():
        if entry.is_symlink() or not entry.is_file():
            raise Refused("sandbox-out holds something that is not a plain file")
        entry.unlink()


def _write_outputs(folder: Path, out_files: dict[str, bytes]) -> None:
    for name, content in out_files.items():
        if not runner.SAFE_NAME.match(name):
            continue
        fd = os.open(folder / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)


def _run_sandbox(config: dict, args: argparse.Namespace) -> int:
    session = Path(os.path.realpath(config["session_dir"]))
    script = base._inside(session, args.script, "the script")
    if not SCRIPT_NAME.match(script.name):
        raise Refused("the script must be a .py file with a plain name")
    try:
        code = plan.read_bytes(script, MAX_SCRIPT_BYTES)
        code.decode("utf-8")
    except plan.PlanError:
        raise Refused("the script is not a readable file of at most 64 KiB") from None
    except UnicodeDecodeError:
        raise Refused("the script is not UTF-8 text") from None
    name, data = _csv(session, config["input"], "the input")
    folder = session / SANDBOX_OUT
    _clear_sandbox_out(folder)
    run = runner.execute(
        {SCRIPT_IN_CONTAINER: code}, ["python3", "-I", SCRIPT_IN_CONTAINER], {name: data},
        base_dir=config["runs"], limits=SANDBOX_LIMITS, env=runner.docker_env(),
    )  # fmt: skip
    if run["infra_error"]:
        print(f"not run: {run['infra_error']}", file=sys.stderr)
        return EXIT_NOT_RUN
    _write_outputs(folder, run["out_files"])
    sys.stdout.write(run["stdout"][:MAX_STDOUT_SHOWN].decode("utf-8", "replace"))
    sys.stdout.flush()
    note = run["stderr"][:MAX_STDERR_SHOWN].decode("utf-8", "replace")
    if note:
        sys.stderr.write(note)
    if run["killed_reason"]:
        print(f"stopped: {run['killed_reason']}", file=sys.stderr)
    return _exit(run)


def sandbox_main(config: dict, argv: list[str]) -> int:
    """The entry point of ``run-sandbox``. ``config`` names the session and its one input file."""
    if set(config) != set(SANDBOX_KEYS):
        print("the sandbox's config is wrong", file=sys.stderr)
        return EXIT_USAGE
    parser = argparse.ArgumentParser(prog="run-sandbox", description="Run one Python script.")
    parser.add_argument("script")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else 0
    try:
        return _run_sandbox(config, args)
    except (Refused, plan.PlanError, runner.RunnerError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
