"""What the scripts of the STEP 04-05 run share: the world, the spend ledger, Claude Code."""

import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

CLAUDE = Path.home() / ".local" / "bin" / "claude"
MODEL = "sonnet"
SPEND = "spend.jsonl"


def work_dir(world: Path) -> Path:
    folder = Path(world) / "work"
    folder.mkdir(exist_ok=True)
    return folder


def record_spend(world: Path, stage: str, usd: float, note: str = "") -> None:
    """Append what a stage cost (the budget of 6 USD counts all of it)."""
    row = {
        "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stage": stage, "usd": round(float(usd), 6), "note": note,
    }  # fmt: skip
    with (work_dir(world) / SPEND).open("a") as handle:
        handle.write(json.dumps(row) + "\n")


def spent(world: Path, *, without: tuple[str, ...] = ()) -> float:
    path = work_dir(world) / SPEND
    if not path.exists():
        return 0.0
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return sum(r["usd"] for r in rows if r["stage"] not in without)


def claude_version() -> str:
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [str(CLAUDE), "--version"], capture_output=True, text=True, check=False
    )  # fmt: skip
    return done.stdout.strip()


def now_ms() -> float:
    return time.monotonic() * 1000


def convert_tail(info: dict, frozen: Path) -> list[str]:
    """What follows ``convert COMMAND SKILL_ID`` for this world."""
    return [
        "--frozen", str(frozen), "--cases-root", info["cases_root"],
        "--personal-root", info["personal_root"], "--state-dir", info["state_dir"],
    ]  # fmt: skip


def layout(world: Path) -> dict:
    """The frozen plan and the sealed candidate of the world (after freeze, prepare and seal)."""
    from scriptfy import plan, staging

    info = json.loads((Path(world) / "world.json").read_text())
    frozen = sorted((Path(info["state_dir"]) / "plans").glob("*.json"))
    if len(frozen) != 1:
        raise SystemExit("one frozen plan file is needed (run plan freeze first)")
    record = plan.read_frozen(frozen[0])
    folder = staging.staging_dir(info["state_dir"], record["plan_hash"], info["alias"])
    inspected = staging.inspect(folder, record, [])
    if inspected["problems_total"] or not inspected["sealed"]:
        raise SystemExit("the candidate is not sealed or has problems")
    return {
        "convert_tail": convert_tail(info, frozen[0]), "skill_id": info["skill_id"],
        "frozen": str(frozen[0]), "cases": info["cases_root"], "folder": str(folder),
        "state_dir": info["state_dir"], "runs": str(Path(info["state_dir"]) / "runs"),
        "plan_hash": record["plan_hash"], "candidate_hash": inspected["candidate_hash"],
    }  # fmt: skip
