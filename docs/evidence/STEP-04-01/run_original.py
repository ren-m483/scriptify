"""Run the ORIGINAL csv-sales-summary skill once on each frozen case with Claude Code (STEP 04-01).

Approved by the user on 2026-12-17: 8 runs (one per frozen case), at most 2 USD in all, in a
temporary folder, read-only, with no session saved. This script changes nothing in the
repository, in ``~/.claude`` or in any skills folder: the original SKILL.md is given to the model
as text (it is not installed), and the model may read one file, the case's input.

    python run_original.py --cases-root tests/fixtures/cases/csv-sales-summary \
        --skill-md tests/fixtures/home/dot-claude/skills/csv-sales-summary/SKILL.md \
        --work DIR --out runs.json

``runs.json`` holds, per case, what the model answered and what it cost; paths and session ids
are not kept. A run that fails is recorded as it is and is NOT repeated.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

BUDGET_TOTAL = 2.0  # USD, the user's limit for all eight runs
BUDGET_RUN = 0.5
PROMPT = (
    "Below are the instructions of a skill (SKILL.md). Follow them exactly on the input file "
    "{path} (read it with the Read tool; do not read anything else). Reply with the result "
    "JSON only: the JSON object of the Output section, or the error JSON, and no other text.\n\n"
    "--- SKILL.md ---\n{skill}\n--- end of SKILL.md ---\n"
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases-root", required=True)
    ap.add_argument("--skill-md", required=True)
    ap.add_argument("--work", required=True, help="an empty folder outside the repository")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    root, work = Path(args.cases_root), Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    skill = Path(args.skill_md).read_text(encoding="utf-8")
    index = json.loads((root / "cases.json").read_text(encoding="utf-8"))["cases"]
    runs, spent = [], 0.0
    for case in index:
        if spent >= BUDGET_TOTAL:
            print(f"stop: the budget of {BUDGET_TOTAL} USD is used", file=sys.stderr)
            break
        folder = work / case["id"]
        folder.mkdir()
        raw_input = (root / case["input"]).read_bytes()
        target = folder / Path(case["input"]).name
        target.write_bytes(raw_input)
        command = [
            "claude", "-p", PROMPT.format(path=target, skill=skill), "--model", "sonnet",
            "--no-session-persistence", "--output-format", "json", "--max-turns", "6",
            "--max-budget-usd", str(BUDGET_RUN), "--tools", "Read",
            "--allowedTools", f"Read(/{target})", "--permission-mode", "dontAsk",
            "--disable-slash-commands", "--strict-mcp-config",
        ]  # fmt: skip
        started = time.time()
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell; this runs Claude Code, not a candidate
            command, cwd=folder, capture_output=True, stdin=subprocess.DEVNULL, timeout=600,
            check=False,
        )  # fmt: skip
        wall = int((time.time() - started) * 1000)
        (folder / "stdout.json").write_bytes(done.stdout)
        try:
            data = json.loads(done.stdout.decode("utf-8"))
        except ValueError:
            data = {}
        cost = data.get("total_cost_usd")
        spent += cost if isinstance(cost, int | float) else 0.0
        usage = data.get("usage") or {}
        runs.append(
            {
                "case_id": case["id"],
                "input_sha256": "sha256:" + hashlib.sha256(raw_input).hexdigest(),
                "output_text": data.get("result") if isinstance(data.get("result"), str) else "",
                "is_error": bool(done.returncode != 0 or data.get("is_error") or not data),
                "cost_usd": cost if isinstance(cost, int | float) else None,
                "duration_ms": data["duration_ms"]
                if isinstance(data.get("duration_ms"), int)
                else wall,
                "num_turns": data.get("num_turns"),
                "exit_code": done.returncode,
                "tokens": {
                    k: usage.get(k)
                    for k in (
                        "input_tokens", "output_tokens", "cache_creation_input_tokens",
                        "cache_read_input_tokens",
                    )
                },
            }
        )  # fmt: skip
        print(f"{case['id']}: exit {done.returncode}, {wall} ms, cost {cost}", flush=True)
    Path(args.out).write_text(json.dumps({"runs": runs, "spent_usd": spent}, indent=1) + "\n")
    print(f"done: {len(runs)} runs, {spent:.3f} USD")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
