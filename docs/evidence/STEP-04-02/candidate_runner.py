"""Run the SEALED candidate of csv-sales-summary in a container, for the benchmark (STEP 04-02).

The candidate's SKILL.md tells the model to run ``python3 scripts/run.py --input FILE --out DIR``.
On the user's computer that would run generated code on the host, which the project forbids
(CLAUDE.md). For the measurement, that one line is replaced by a call to a small wrapper that
calls ``main`` below: it reads the same request file, runs the same ``scripts/run.py`` inside the
isolated container of STEP 03-04 (no network, read-only input, one output folder, limits), and
writes ``result.json`` into ``--out`` like the program does. The model sees the same files, the
same exit codes and the same one line on stdout. The extra cost is the container's start
(about 0.5 s), which the report states.

What it refuses (exit 3, nothing run): a path outside the session's folder, a link, a file that
is too large, a candidate that is not the sealed one named in the config, a candidate without a
passing validation record. If the container cannot be started it says so and exits 7: it never
runs the candidate on the host. Exit 2 is a bad command line.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

from scriptfy import (
    casecheck,
    isolated_run,
    plan,
    runner,
    staging,
    validation_ledger,
)

MAX_REQUEST_BYTES = 4096
MAX_CSV_BYTES = 1024 * 1024
MAX_STDOUT_SHOWN = 4096
CONFIG_KEYS = ("state_dir", "frozen", "folder", "session_dir", "candidate_hash", "skill_id", "runs")
EXIT_USAGE, EXIT_REFUSED, EXIT_NOT_RUN = 2, 3, 7
_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")


class Refused(Exception):
    """The run may not be made; the message says why."""


def _inside(base: Path, given: str, what: str, *, must_exist: bool = True) -> Path:
    """``given`` as an absolute path inside ``base`` with no link on the way."""
    path = Path(given)
    if not path.is_absolute():
        path = Path.cwd() / path
    path = Path(os.path.normpath(path))
    if base not in (path, *path.parents) or path == base:
        raise Refused(f"{what} is outside this session's folder")
    probe = path
    while probe != base:
        if probe.is_symlink():
            raise Refused(f"{what} goes through a link")
        probe = probe.parent
    if must_exist and not path.exists():
        raise Refused(f"{what} does not exist")
    return path


def _read_request(base: Path, given: str) -> tuple[str, bytes]:
    """(the CSV's name, its bytes) from the request file ``given``."""
    path = _inside(base, given, "--input")
    try:
        raw = plan.read_bytes(path, MAX_REQUEST_BYTES)
        request = json.loads(raw.decode("utf-8"))
    except (plan.PlanError, ValueError):
        raise Refused("--input is not a small JSON file") from None
    if not isinstance(request, dict) or set(request) != {"csv_path"}:
        raise Refused('the request must be {"csv_path": "<the CSV>"}')
    value = request["csv_path"]
    if not isinstance(value, str) or not value:
        raise Refused("csv_path must be a non-empty string")
    csv = _inside(base, value, "csv_path")
    if not _SAFE.match(csv.name) or csv.name == casecheck.INPUT_NAME:
        raise Refused("the CSV's file name cannot be used inside the container")
    try:
        return csv.name, plan.read_bytes(csv, MAX_CSV_BYTES)
    except plan.PlanError:
        raise Refused("csv_path is not a readable file of at most 1 MiB") from None


def _sealed_candidate(config: dict):
    """(files, manifest, record): the candidate named in the config, validated and sealed."""
    state = Path(config["state_dir"])
    store = validation_ledger.read(state)
    record = plan.read_frozen(config["frozen"])
    if store.status == "absent":
        raise Refused("this candidate has no passing validation")
    if store.status != "ok":
        raise Refused("the validation ledger cannot be trusted")
    inspected = staging.inspect(Path(config["folder"]), record, [])
    if inspected["problems_total"] or not inspected["sealed"]:
        raise Refused("the candidate is not sealed or has problems")
    if inspected["candidate_hash"] != config["candidate_hash"]:
        raise Refused("this is not the candidate that was named")
    if not any(
        r["verdict"] == "pass"
        and r["skill_id"] == config["skill_id"]
        and r["plan_hash"] == record["plan_hash"]
        and r["candidate_hash"] == config["candidate_hash"]
        for r in store.records
    ):
        raise Refused("this candidate has no passing validation")
    files, manifest = isolated_run.read_candidate(config["folder"], inspected)
    return files, manifest, record


def _run(config: dict, args: argparse.Namespace) -> int:
    base = Path(os.path.realpath(config["session_dir"]))
    name, csv = _read_request(base, args.input)
    out = _inside(base, args.out, "--out", must_exist=False)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise Refused("--out must be an empty folder")
    files, manifest, record = _sealed_candidate(config)
    _, request = casecheck.request_for(record["plan"], name)
    runtime = manifest["runtime"]
    limits = runner.Limits(
        timeout_seconds=runtime["timeout_seconds"], stdout_bytes=runtime["stdout_max_bytes"]
    )
    run = runner.execute(
        files, runner.container_command(runtime["command"], runtime["entry"]),
        {name: csv, casecheck.INPUT_NAME: request},
        base_dir=config["runs"], limits=limits, env=runner.docker_env(),
    )  # fmt: skip
    if run["infra_error"]:
        print(f"not run: {run['infra_error']}", file=sys.stderr)
        return EXIT_NOT_RUN
    out.mkdir(mode=0o700, exist_ok=True)
    result = run["out_files"].get("result.json")
    if result is not None:
        fd = os.open(
            out / "result.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(fd, "wb") as handle:
            handle.write(result)
    sys.stdout.write(run["stdout"][:MAX_STDOUT_SHOWN].decode("utf-8", "replace"))
    sys.stdout.flush()
    return run["exit_code"] if isinstance(run["exit_code"], int) else 1


def main(config: dict, argv: list[str]) -> int:
    """The wrapper's entry point. ``config`` names the session and the sealed candidate."""
    if set(config) != set(CONFIG_KEYS):
        print("the wrapper's config is wrong", file=sys.stderr)
        return EXIT_USAGE
    parser = argparse.ArgumentParser(prog="run.py", description="Summarize a sales CSV.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else 0
    try:
        return _run(config, args)
    except (Refused, isolated_run.CandidateError, plan.PlanError, runner.RunnerError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
