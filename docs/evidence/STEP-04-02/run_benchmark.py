"""Measure the original csv-sales-summary skill and its candidate with Claude Code (STEP 04-02).

Approved by the user on 2026-12-17: the 8 frozen cases, 3 fresh sessions per version (48), one
model (sonnet), at most 4 USD in all, and the candidate's program run only by the container
wrapper (``candidate_runner.py``). Nothing here changes the repository, ``~/.claude``, any skills
folder or any setting: the skill texts are put in the prompt (neither is installed), each session
works in its own new folder, and no session is saved.

    python run_benchmark.py prepare --work DIR     # a temporary layout, the candidate VALIDATED
    python run_benchmark.py measure --work DIR     # the sessions (can be resumed)
    python run_benchmark.py judge   --work DIR --out EVIDENCE_DIR

``prepare`` makes the same temporary world as the tests (``tests/staging_helpers.Stage``), seals
the candidate and runs ``scriptfy convert validate`` in a container with the real recorded runs of
the original (STEP 04-01), so that the benchmark rests on a real ``VALIDATED`` record. ``measure``
runs the sessions strictly alternating (original, candidate, original, ...) and appends each to
``sessions.jsonl``; a failed session is recorded as a failed session and is NOT repeated.
``judge`` writes ``benchmark-results.json`` and runs ``scriptfy convert benchmark`` on it.
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path[:0] = [str(REPO), str(HERE)]

from tests.staging_helpers import Stage  # noqa: E402

from scriptfy import benchmark, cli, isolated_run, runner  # noqa: E402

CLAUDE = Path.home() / ".local" / "bin" / "claude"
MODEL = "sonnet"
TOOLS = ("Bash", "Read", "Write")
BUDGET_TOTAL = 4.0  # USD, the user's limit for everything, trial sessions included
BUDGET_SESSION = 0.30
REPS = 3
TIMEOUT = 300
PROGRAM_LINE = "python3 scripts/run.py"
ORIGINAL_SKILL = (
    REPO
    / "tests"
    / "fixtures"
    / "home"
    / "dot-claude"
    / "skills"
    / "csv-sales-summary"
    / "SKILL.md"
)
RECORDED_ORIGINAL = REPO / "docs" / "evidence" / "STEP-04-01" / "original-runs.json"
PROMPT = (
    "Below are the instructions of a skill (SKILL.md). Follow them exactly for the input file "
    "{path}. Rules for this session: use only the tools you were given; create files only with "
    "the Write tool and read files only with the Read tool, and only inside {folder}; the only "
    "Bash command you may run is one invocation of the program the instructions name, with no "
    "shell variable, no cd, no pipe, no redirection and no other command; any path you give "
    "the program must be inside {folder}, and the program makes its own output folder. When "
    "you are done, reply with the result JSON only (the JSON object of the Output section, or "
    "the error JSON), and no other text.\n\n--- SKILL.md ---\n{skill}\n--- end of SKILL.md ---\n"
)


def claude_version() -> str:
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [str(CLAUDE), "--version"], capture_output=True, text=True, check=False
    )  # fmt: skip
    return done.stdout.strip()


def quiet_cli(args: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(args)
    return code, out.getvalue()


# ------------------------------------------------------------------ prepare


def _original_results(stage: Stage, path: Path) -> None:
    data = json.loads(RECORDED_ORIGINAL.read_text())
    keys = ("case_id", "input_sha256", "output_text", "is_error", "cost_usd", "duration_ms")
    record = stage.frozen_record()
    body = {
        "schema_version": 1,
        "plan_hash": record["plan_hash"],
        "source_hash": record["plan"]["source"]["source_hash"],
        "executed_at": "2026-12-17T01:02:03Z",
        "tool": "claude-code 2.1.333",
        "model": MODEL,
        "runs": [{k: r[k] for k in keys} for r in data["runs"]],
    }
    path.write_text(json.dumps(body))


def prepare(work: Path) -> int:
    from scriptfy import staging

    work.mkdir(parents=True, exist_ok=True)
    stage = Stage(work / "stage")
    stage.freeze()
    stage.install()
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    inspected = staging.inspect(stage.folder, record, [])
    if not inspected["sealed"] or inspected["problems_total"]:
        raise SystemExit("the candidate could not be sealed")
    candidate = inspected["candidate_hash"]
    stage.grant(stage.digest, operation="validate", candidate_hash=candidate)
    original = work / "original-results.json"
    _original_results(stage, original)
    code, text = quiet_cli(
        stage.convert_args("validate", "--original-results", str(original), "--format", "json")
    )
    verdict = json.loads(text)
    print(f"validate: exit {code}, verdict {verdict.get('verdict')}, state {verdict.get('state')}")
    if code != 0 or verdict.get("state") != "VALIDATED":
        return 1
    layout = {
        "convert_tail": stage.convert_args("X")[3:],  # what follows `convert COMMAND SKILL_ID`
        "skill_id": stage.skill_id,
        "frozen": str(stage.frozen),
        "cases": str(stage.cases),
        "folder": str(stage.folder),
        "state_dir": str(stage.layout.state),
        "runs": str(stage.layout.state / "runs"),
        "plan_hash": stage.digest,
        "candidate_hash": candidate,
    }
    (work / "layout.json").write_text(json.dumps(layout, indent=1))
    print(f"layout written: {work / 'layout.json'}")
    return 0


# ------------------------------------------------------------------ measure


def _wrapper(work: Path, seq: int, layout: dict, session: Path) -> Path:
    """A one-purpose program for this session: it can only run the sealed candidate in a
    container for this session's folder. It lives outside the folder the model may write to."""
    config = {
        "state_dir": layout["state_dir"], "frozen": layout["frozen"], "folder": layout["folder"],
        "session_dir": str(session), "candidate_hash": layout["candidate_hash"],
        "skill_id": layout["skill_id"], "runs": layout["runs"],
    }  # fmt: skip
    folder = work / "bin" / f"{seq:02d}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "run-candidate"
    path.write_text(
        f"#!{sys.executable}\nimport sys\nsys.path[:0] = [{str(REPO)!r}, {str(HERE)!r}]\n"
        f"import candidate_runner\nsys.exit(candidate_runner.main({config!r}, sys.argv[1:]))\n"
    )
    path.chmod(stat.S_IRUSR | stat.S_IXUSR)
    return path


def _skill_text(version: str, layout: dict, wrapper: Path) -> str:
    if version == "original":
        return ORIGINAL_SKILL.read_text(encoding="utf-8")
    text = (Path(layout["folder"]) / "SKILL.md").read_text(encoding="utf-8")
    if text.count(PROGRAM_LINE) != 1:
        raise SystemExit("the candidate's SKILL.md changed: check the program line")
    return text.replace(PROGRAM_LINE, str(wrapper))


def _session(work: Path, seq: int, version: str, case: dict, layout: dict) -> dict:
    session = Path(os.path.realpath(work / "sessions")) / f"{seq:02d}"
    session.mkdir(parents=True)
    target = session / case["input_name"]
    target.write_bytes(case["input"])
    wrapper = _wrapper(work, seq, layout, session)
    prompt = PROMPT.format(path=target, folder=session, skill=_skill_text(version, layout, wrapper))
    command = [
        str(CLAUDE), "-p", prompt, "--model", MODEL, "--no-session-persistence",
        "--output-format", "stream-json", "--verbose", "--max-turns", "10",
        "--max-budget-usd", str(BUDGET_SESSION), "--tools", ",".join(TOOLS),
        "--allowedTools", f"Read(/{session}/**)", f"Edit(/{session}/**)", f"Bash({wrapper} *)",
        "--permission-mode", "dontAsk", "--disable-slash-commands", "--strict-mcp-config",
        "--setting-sources", "project",
    ]  # fmt: skip
    started = time.monotonic()
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell; this runs Claude Code, not a candidate
            command, cwd=session, capture_output=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT,
            check=False,
        )  # fmt: skip
        text, code = done.stdout.decode("utf-8", "replace"), done.returncode
    except subprocess.TimeoutExpired:
        text, code = "", None
    wall = int((time.monotonic() - started) * 1000)
    raw = work / "raw"
    raw.mkdir(exist_ok=True)
    (raw / f"{seq:02d}.jsonl").write_text(text)  # kept outside the repository, for me to read
    parsed = benchmark.parse_session(text)
    failed = (not parsed["ok"]) or parsed["is_error"] or code != 0
    return {
        "seq": seq, "version": version, "case_id": case["id"],
        "input_sha256": case["input_sha256"],
        "output_text": parsed["output_text"] if parsed["ok"] else None,
        "is_error": bool(failed), "wall_ms": wall, "metrics": parsed["metrics"],
        "_exit": code, "_problems": parsed["problems"],
    }  # fmt: skip


def plan_order(cases: list[dict]) -> list[tuple[int, str, dict]]:
    order = []
    for _ in range(REPS):
        for case in cases:
            for version in ("original", "candidate"):
                order.append((len(order) + 1, version, case))
    return order


def measure(work: Path, only: int | None) -> int:
    layout = json.loads((work / "layout.json").read_text())
    record = json.loads(Path(layout["frozen"]).read_text())
    cases = isolated_run.load_cases(record, layout["cases"])
    env = runner.docker_env()
    runner.cleanup_stale(env)
    found = runner.check_environment(env, Path(layout["runs"]))
    if not found["ready"]:
        print("the isolated environment is not ready: " + "; ".join(found["blocked"]))
        return 1
    log = work / "sessions.jsonl"
    done = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    spent = sum(s["metrics"]["cost_usd"] or 0.0 for s in done) + float(
        (work / "trial-spend.txt").read_text() if (work / "trial-spend.txt").exists() else 0.0
    )
    print(f"already done: {len(done)} sessions, spent {spent:.3f} USD; claude {claude_version()}")
    for seq, version, case in plan_order(cases):
        if only is not None and seq != only:
            continue
        if any(s["seq"] == seq for s in done):
            continue
        if spent + BUDGET_SESSION > BUDGET_TOTAL:
            print(f"stop: the budget of {BUDGET_TOTAL} USD would be passed at session {seq}")
            return 2
        row = _session(work, seq, version, case, layout)
        cost = row["metrics"]["cost_usd"] or 0.0
        spent += cost
        with log.open("a") as handle:
            handle.write(json.dumps(row) + "\n")
        print(
            f"{seq:02d} {version:9} {case['id']:34} error={row['is_error']!s:5} "
            f"wall={row['wall_ms']:6} ms "
            f"total={row['metrics']['total_tokens']} turns={row['metrics']['num_turns']} "
            f"tools={row['metrics']['tool_calls']} cost={cost:.4f} (spent {spent:.3f})",
            flush=True,
        )  # fmt: skip
    return 0


def discard(work: Path) -> int:
    """Set aside the sessions so far (a trial of the harness); keep their cost in the budget."""
    log = work / "sessions.jsonl"
    if not log.exists():
        return 0
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    spent = sum(r["metrics"]["cost_usd"] or 0.0 for r in rows)
    note = work / "trial-spend.txt"
    before = float(note.read_text()) if note.exists() else 0.0
    note.write_text(str(before + spent))
    stamp = int(time.time())
    log.rename(work / f"sessions.discarded.{stamp}.jsonl")
    for name in ("sessions", "raw", "bin"):  # set aside, not deleted
        if (work / name).exists():
            (work / name).rename(work / f"{name}.discarded.{stamp}")
    print(f"set aside {len(rows)} sessions; {before + spent:.4f} USD of trials counted")
    return 0


# ------------------------------------------------------------------ judge


def judge(work: Path, out: Path, optimization: int | None) -> int:
    layout = json.loads((work / "layout.json").read_text())
    rows = [json.loads(line) for line in (work / "sessions.jsonl").read_text().splitlines()]
    rows.sort(key=lambda r: r["seq"])
    record = json.loads(Path(layout["frozen"]).read_text())
    version = claude_version()
    sessions = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    body = {
        "schema_version": 1,
        "plan_hash": record["plan_hash"],
        "source_hash": record["plan"]["source"]["source_hash"],
        "candidate_hash": layout["candidate_hash"],
        "executed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": f"claude-code {version.split()[0] if version else 'unknown'}",
        "model": MODEL,
        "conditions": {
            "tools": sorted(TOOLS), "permission_mode": "dontAsk",
            "session_persistence": False, "same_prompt": True,
        },  # fmt: skip
        "optimization_cost": (
            {"tokens": optimization, "kind": "estimated"} if optimization else None
        ),
        "sessions": sessions,
    }  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    results = out / "benchmark-results.json"
    results.write_text(json.dumps(body, indent=1) + "\n")
    print(
        f"results written: {results} ({len(sessions)} sessions, sha256 "
        f"{hashlib.sha256(results.read_bytes()).hexdigest()[:16]})"
    )
    args = [
        "convert", "benchmark", layout["skill_id"], *layout["convert_tail"],
        "--results", str(results), "--report-dir", str(out / "report"),
    ]  # fmt: skip
    code, text = quiet_cli(args)
    (out / "benchmark-answer.txt").write_text(text)
    for name in ("validations.json", "benchmarks.json"):
        source = Path(layout["state_dir"]) / name
        if source.exists():
            (out / name).write_text(source.read_text())
    print(text)
    print(f"convert benchmark: exit {code}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("phase", choices=["prepare", "measure", "judge"])
    parser.add_argument("--work", required=True)
    parser.add_argument("--out")
    parser.add_argument("--only", type=int)
    parser.add_argument(
        "--discard-trial",
        action="store_true",
        help="forget the sessions so far (their cost stays counted against the budget)",
    )
    parser.add_argument("--optimization-tokens", type=int)
    args = parser.parse_args()
    work = Path(args.work)
    if args.phase == "prepare":
        if work.exists() and any(work.iterdir()):
            parser.error("--work must be new or empty")
        return prepare(work)
    if args.phase == "measure":
        if args.discard_trial:
            return discard(work)
        return measure(work, args.only)
    return judge(work, Path(args.out), args.optimization_tokens)


if __name__ == "__main__":
    raise SystemExit(main())
