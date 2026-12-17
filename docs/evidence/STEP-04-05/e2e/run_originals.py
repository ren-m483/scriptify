"""Run the ORIGINAL csv-sales-summary skill once on each case of the plan with Claude Code
(STEP 04-05), to give ``scriptfy convert validate`` its ``--original-results``.

    python run_originals.py --world DIR

Needs the frozen plan. The original SKILL.md is given as text (it is not installed); the model
may read the one input file of the case and nothing else, in a new folder, with no session
saved. A run that fails is recorded as it is and is NOT repeated. The cost is added to the
spend ledger of the world; the whole STEP may spend 6 USD (the user's limit).
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path[:0] = [str(REPO / "src"), str(HERE)]

import common  # noqa: E402
import world as world_module  # noqa: E402

from scriptfy import isolated_run, plan  # noqa: E402

BUDGET_TOTAL = 6.0  # USD, the user's limit for the whole STEP
BUDGET_SESSION = 0.30
MAX_TURNS = 8
SKILL_MD = world_module.FIXTURE_SKILL / "SKILL.md"
PROMPT = (
    "Below are the instructions of a skill (SKILL.md). Follow them exactly on the input file "
    "{path} (read it with the Read tool; read nothing else). Reply with the result JSON only: "
    "the JSON object of the Output section, or the error JSON, and no other text.\n\n"
    "--- SKILL.md ---\n{skill}\n--- end of SKILL.md ---\n"
)


def one(work: Path, case: dict, skill: str) -> dict:
    folder = work / case["id"]
    folder.mkdir(parents=True)
    target = folder / case["input_name"]
    target.write_bytes(case["input"])
    command = [
        str(common.CLAUDE), "-p", PROMPT.format(path=target, skill=skill), "--model", common.MODEL,
        "--no-session-persistence", "--output-format", "json", "--max-turns", str(MAX_TURNS),
        "--max-budget-usd", str(BUDGET_SESSION), "--tools", "Read",
        "--allowedTools", f"Read(/{target})", "--permission-mode", "dontAsk",
        "--disable-slash-commands", "--strict-mcp-config", "--setting-sources", "project",
    ]  # fmt: skip
    started = time.monotonic()
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell; this runs Claude Code
        command, cwd=folder, capture_output=True, stdin=subprocess.DEVNULL, timeout=600,
        check=False,
    )  # fmt: skip
    wall = int((time.monotonic() - started) * 1000)
    try:
        data = json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        data = {}
    cost = data.get("total_cost_usd")
    usage = data.get("usage") or {}
    return {
        "case_id": case["id"],
        "input_sha256": case["input_sha256"],
        "output_text": data.get("result") if isinstance(data.get("result"), str) else "",
        "is_error": bool(done.returncode != 0 or data.get("is_error") or not data),
        "cost_usd": cost if isinstance(cost, int | float) else None,
        "duration_ms": data["duration_ms"] if isinstance(data.get("duration_ms"), int) else wall,
        "wall_ms": wall,
        "num_turns": data.get("num_turns"),
        "exit_code": done.returncode,
        "tokens": {
            k: usage.get(k)
            for k in (
                "input_tokens", "output_tokens", "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
        },
    }  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--world", required=True)
    args = parser.parse_args()
    world = Path(args.world)
    info = world_module.load(world)
    frozen = sorted((Path(info["state_dir"]) / "plans").glob("*.json"))
    if len(frozen) != 1:
        raise SystemExit("freeze the plan first (one frozen plan file is needed)")
    record = plan.read_frozen(frozen[0])
    cases = isolated_run.load_cases(record, info["cases_root"])
    work = common.work_dir(world) / "originals"
    if work.exists():
        raise SystemExit("the original runs were already made (they are not repeated)")
    work.mkdir()
    skill = SKILL_MD.read_text(encoding="utf-8")
    runs = []
    for case in cases:
        if common.spent(world) + BUDGET_SESSION > BUDGET_TOTAL:
            print(f"stop: the budget of {BUDGET_TOTAL} USD would be passed", file=sys.stderr)
            return 2
        row = one(work, case, skill)
        runs.append(row)
        common.record_spend(world, "originals", row["cost_usd"] or 0.0, case["id"])
        print(
            f"{case['id']}: error={row['is_error']} turns={row['num_turns']} "
            f"cost={row['cost_usd']} wall={row['wall_ms']} ms (spent {common.spent(world):.3f})",
            flush=True,
        )
    (work / "original-runs.json").write_text(json.dumps({"runs": runs}, indent=1) + "\n")
    keys = ("case_id", "input_sha256", "output_text", "is_error", "cost_usd", "duration_ms")
    body = {
        "schema_version": 1,
        "plan_hash": record["plan_hash"],
        "source_hash": record["plan"]["source"]["source_hash"],
        "executed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": f"claude-code {common.claude_version().split()[0]}",
        "model": common.MODEL,
        "runs": [{k: r[k] for k in keys} for r in runs],
    }  # fmt: skip
    results = common.work_dir(world) / "original-results.json"
    results.write_text(json.dumps(body))
    print(f"wrote {results.name} ({len(runs)} runs, sha256 "
          f"{hashlib.sha256(results.read_bytes()).hexdigest()[:16]})")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
