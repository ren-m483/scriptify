"""Run the ORIGINAL csv-sales-summary skill once on each case of the plan with Claude Code, WITH
Bash through the isolated sandbox (STEP 04-07), to give ``scriptfy convert validate`` its
``--original-results``.

    python run_originals.py --world DIR

Needs the frozen plan. A run that fails is recorded as it is and is NOT repeated. The cost is
added to the spend ledger of the world; the whole STEP may spend 8 USD (the user's limit), a
session at most 0.50 USD.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path[:0] = [str(REPO / "src"), str(HERE)]

import common  # noqa: E402
import sessions  # noqa: E402
import world as world_module  # noqa: E402

from scriptfy import isolated_run, plan, runner  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--world", required=True)
    world = Path(parser.parse_args().world)
    info = world_module.load(world)
    frozen = sorted((Path(info["state_dir"]) / "plans").glob("*.json"))
    if len(frozen) != 1:
        raise SystemExit("freeze the plan first (one frozen plan file is needed)")
    record = plan.read_frozen(frozen[0])
    cases = isolated_run.load_cases(record, info["cases_root"])
    layout = {"runs": str(Path(info["state_dir"]) / "runs")}
    env = runner.docker_env()
    runner.cleanup_stale(env)
    found = runner.check_environment(env, Path(layout["runs"]))
    if not found["ready"]:
        print("the isolated environment is not ready: " + "; ".join(found["blocked"]))
        return 1
    work = common.work_dir(world) / "originals"
    if work.exists():
        raise SystemExit("the original runs were already made (they are not repeated)")
    work.mkdir()
    rows = []
    for seq, case in enumerate(cases, start=1):
        if common.spent(world) + common.session_cap("original") > common.BUDGET_TOTAL:
            print(f"stop: the budget of {common.BUDGET_TOTAL} USD would be passed", file=sys.stderr)
            return 2
        row = sessions.run(work, seq, "original", case, layout)
        rows.append(row)
        cost = row["metrics"]["cost_usd"] or 0.0
        common.record_spend(world, "originals", cost, case["id"])
        print(
            f"{case['id']}: error={row['is_error']} turns={row['metrics']['num_turns']} "
            f"tools={row['metrics']['tool_calls']} total={row['metrics']['total_tokens']} "
            f"cost={cost:.4f} wall={row['wall_ms']} ms (spent {common.spent(world):.3f})",
            flush=True,
        )  # fmt: skip
    clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    (work / "original-runs.json").write_text(json.dumps({"runs": clean}, indent=1) + "\n")
    body = {
        "schema_version": 1,
        "plan_hash": record["plan_hash"],
        "source_hash": record["plan"]["source"]["source_hash"],
        "executed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": f"claude-code {common.claude_version().split()[0]}",
        "model": common.MODEL,
        "runs": [
            {
                "case_id": r["case_id"], "input_sha256": r["input_sha256"],
                "output_text": r["output_text"] or "", "is_error": r["is_error"],
                "cost_usd": r["metrics"]["cost_usd"], "duration_ms": r["wall_ms"],
            }
            for r in rows
        ],
    }  # fmt: skip
    results = common.work_dir(world) / "original-results.json"
    results.write_text(json.dumps(body))
    print(
        f"wrote {results.name} ({len(rows)} runs, sha256 "
        f"{hashlib.sha256(results.read_bytes()).hexdigest()[:16]})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
