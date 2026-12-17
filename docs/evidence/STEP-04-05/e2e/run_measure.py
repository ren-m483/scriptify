"""Measure the original skill and the sealed candidate with Claude Code on the large inputs
(STEP 04-05). The user's limits: 7 cases x 3 sessions x 2 versions = 42 sessions, 0.30 USD per
session, 6 USD for the whole STEP (the sizing probe and the original runs included).

    python run_measure.py measure --world DIR            # the sessions (can be resumed)
    python run_measure.py judge   --world DIR --out DIR  # results file + convert benchmark

Needs the world after: plan freeze, convert prepare, the candidate in staging and sealed, and
convert validate (VALIDATED). Nothing here changes the repository, any skills folder or any
setting: the skill texts are put in the prompt, each session works in its own new folder, no
session is saved. The candidate's program line is replaced by a one-purpose wrapper that runs the
sealed candidate in the isolated container (``STEP-04-02/candidate_runner.py``); it never runs
on the host. A failed session is recorded as a failed session and is NOT repeated.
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
REPO = HERE.parents[3]
sys.path[:0] = [str(REPO / "src"), str(HERE), str(REPO / "docs" / "evidence" / "STEP-04-02")]

import common  # noqa: E402
import world as world_module  # noqa: E402

from scriptfy import benchmark, cli, isolated_run, plan, runner  # noqa: E402

TOOLS = ("Bash", "Read", "Write")
BUDGET_TOTAL = 6.0  # USD, the user's limit for the whole STEP
BUDGET_SESSION = 0.30
MAX_TURNS = 10
REPS = 3
TIMEOUT = 300
PROGRAM_LINE = "python3 scripts/run.py"
ORIGINAL_SKILL = world_module.FIXTURE_SKILL / "SKILL.md"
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


def quiet_cli(args: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(args)
    return code, out.getvalue()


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
    old = REPO / "docs" / "evidence" / "STEP-04-02"
    path.write_text(
        f"#!{sys.executable}\nimport sys\nsys.path[:0] = [{str(REPO / 'src')!r}, {str(old)!r}]\n"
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
        str(common.CLAUDE), "-p", prompt, "--model", common.MODEL, "--no-session-persistence",
        "--output-format", "stream-json", "--verbose", "--max-turns", str(MAX_TURNS),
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
    (raw / f"{seq:02d}.jsonl").write_text(text)  # kept outside the repository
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
    """Original and candidate alternate on each case; each round goes over all the cases."""
    order = []
    for _ in range(REPS):
        for case in cases:
            for version in ("original", "candidate"):
                order.append((len(order) + 1, version, case))
    return order


def measure(world: Path, only: int | None) -> int:
    layout = common.layout(world)
    record = plan.read_frozen(layout["frozen"])
    cases = isolated_run.load_cases(record, layout["cases"])
    env = runner.docker_env()
    runner.cleanup_stale(env)
    found = runner.check_environment(env, Path(layout["runs"]))
    if not found["ready"]:
        print("the isolated environment is not ready: " + "; ".join(found["blocked"]))
        return 1
    work = common.work_dir(world) / "benchmark"
    work.mkdir(exist_ok=True)
    log = work / "sessions.jsonl"
    done = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    print(
        f"already done: {len(done)} sessions; the STEP has spent "
        f"{common.spent(world):.3f} USD; claude {common.claude_version()}"
    )
    for seq, version, case in plan_order(cases):
        if only is not None and seq != only:
            continue
        if any(s["seq"] == seq for s in done):
            continue
        if common.spent(world) + BUDGET_SESSION > BUDGET_TOTAL:
            print(f"stop: the budget of {BUDGET_TOTAL} USD would be passed at session {seq}")
            return 2
        row = _session(work, seq, version, case, layout)
        cost = row["metrics"]["cost_usd"] or 0.0
        common.record_spend(world, "benchmark", cost, f"{seq:02d} {version} {case['id']}")
        with log.open("a") as handle:
            handle.write(json.dumps(row) + "\n")
        print(
            f"{seq:02d} {version:9} {case['id']:38} error={row['is_error']!s:5} "
            f"wall={row['wall_ms']:6} ms total={row['metrics']['total_tokens']} "
            f"turns={row['metrics']['num_turns']} tools={row['metrics']['tool_calls']} "
            f"cost={cost:.4f} (spent {common.spent(world):.3f})",
            flush=True,
        )  # fmt: skip
    return 0


def judge(world: Path, out: Path) -> int:
    layout = common.layout(world)
    work = common.work_dir(world) / "benchmark"
    rows = [json.loads(line) for line in (work / "sessions.jsonl").read_text().splitlines()]
    rows.sort(key=lambda r: r["seq"])
    record = plan.read_frozen(layout["frozen"])
    version = common.claude_version()
    sessions = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    body = {
        "schema_version": 1,
        "plan_hash": record["plan_hash"],
        "source_hash": record["plan"]["source"]["source_hash"],
        "candidate_hash": layout["candidate_hash"],
        "executed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": f"claude-code {version.split()[0] if version else 'unknown'}",
        "model": common.MODEL,
        "conditions": {
            "tools": sorted(TOOLS), "permission_mode": "dontAsk",
            "session_persistence": False, "same_prompt": True,
        },  # fmt: skip
        "optimization_cost": None,
        "sessions": sessions,
    }  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    results = out / "benchmark-results.json"
    results.write_text(json.dumps(body, indent=1) + "\n")
    print(
        f"results written ({len(sessions)} sessions, sha256 "
        f"{hashlib.sha256(results.read_bytes()).hexdigest()[:16]})"
    )
    args = [
        "convert", "benchmark", layout["skill_id"], *layout["convert_tail"],
        "--results", str(results), "--report-dir", str(out / "report"),
    ]  # fmt: skip
    code, text = quiet_cli(args)
    (out / "benchmark-answer.txt").write_text(text)
    print(text)
    print(f"convert benchmark: exit {code}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("phase", choices=["measure", "judge"])
    parser.add_argument("--world", required=True)
    parser.add_argument("--out")
    parser.add_argument("--only", type=int)
    args = parser.parse_args()
    world = Path(args.world)
    if args.phase == "measure":
        return measure(world, args.only)
    if not args.out:
        parser.error("judge needs --out")
    return judge(world, Path(args.out))


if __name__ == "__main__":
    sys.exit(main())
