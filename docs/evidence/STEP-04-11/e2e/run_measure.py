"""Measure the original skill (with Bash through the isolated sandbox) and the sealed direct-
argument candidate with Claude Code on the large inputs (STEP 04-07). The user's limits:
7 cases x 3 sessions x 2 versions = 42 sessions, at most 0.50 USD per original session and 0.30
USD per candidate session, 8 USD for the whole STEP (the originals run for the validation
included).

    python run_measure.py measure --world DIR            # the sessions (can be resumed)
    python run_measure.py judge   --world DIR --out DIR  # results file + convert benchmark

Needs the world after: plan freeze, convert prepare, the candidate in staging and sealed, and
convert validate (VALIDATED). Nothing here changes the repository, any skills folder or any
setting: the skill texts are put in the prompt, each session works in its own new folder, no
session is saved. What the original's model writes and the sealed candidate run only in the
isolated container (``wrappers.py``); nothing generated runs on the host. A failed session is
recorded as a failed session and is NOT repeated.
"""

import argparse
import contextlib
import hashlib
import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path[:0] = [str(REPO / "src"), str(HERE)]

import common  # noqa: E402
import sessions  # noqa: E402

from scriptfy import cli, isolated_run, plan, runner  # noqa: E402

REPS = 3


def quiet_cli(args: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(args)
    return code, out.getvalue()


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
        if common.spent(world) + common.session_cap(version) > common.BUDGET_TOTAL:
            print(f"stop: the budget of {common.BUDGET_TOTAL} USD would be passed at session {seq}")
            return 2
        row = sessions.run(work, seq, version, case, layout)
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
    clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    body = {
        "schema_version": 1,
        "plan_hash": record["plan_hash"],
        "source_hash": record["plan"]["source"]["source_hash"],
        "candidate_hash": layout["candidate_hash"],
        "executed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": f"claude-code {version.split()[0] if version else 'unknown'}",
        "model": common.MODEL,
        "conditions": {
            "tools": sorted(sessions.TOOLS), "permission_mode": "dontAsk",
            "session_persistence": False, "same_prompt": True,
        },  # fmt: skip
        "optimization_cost": None,
        "sessions": clean,
    }  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    results = out / "benchmark-results.json"
    results.write_text(json.dumps(body, indent=1) + "\n")
    print(
        f"results written ({len(clean)} sessions, sha256 "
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
