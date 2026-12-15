"""Measure the inventory time target N04 (ADR 0002 §6, AT-15-01).

The measured path is the one a user takes: a new process runs
``python -m scriptfy inventory --format json --output FILE`` on the synthetic
``gen/many-skills-100`` fixture (100 skills x 10 KiB). One warm-up run, then five
measured runs; the target is a median of at most 5.0 seconds.

Print the measurement as JSON (for the STEP evidence):
    ~/.venvs/scriptfy/bin/python -m tests.perf_inventory
"""

import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tests import fixturelib

TARGET_SECONDS = 5.0
WARMUP = 1
RUNS = 5


def measure(skills_root: Path, out_dir: Path, warmup: int = WARMUP, runs: int = RUNS) -> dict:
    times = []
    target = None
    for index in range(warmup + runs):
        target = out_dir / f"run-{index}.json"
        command = [
            sys.executable, "-m", "scriptfy", "inventory",
            "--personal-root", str(skills_root),
            "--format", "json", "--output", str(target),
        ]  # fmt: skip
        start = time.perf_counter()
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        elapsed = time.perf_counter() - start
        if result.returncode != 0:
            raise RuntimeError(f"run {index} exited {result.returncode}: {result.stderr}")
        if index >= warmup:
            times.append(elapsed)
    report = json.loads(target.read_text(encoding="utf-8"))
    statuses: dict[str, int] = {}
    for skill in report["skills"]:
        statuses[skill["status"]] = statuses.get(skill["status"], 0) + 1
    median = statistics.median(times)
    return {
        "fixture": "gen/many-skills-100",
        "command": "python -m scriptfy inventory --personal-root DIR --format json --output FILE",
        "warmup_runs": warmup,
        "runs_seconds": [round(t, 4) for t in times],
        "median_seconds": round(median, 4),
        "target_seconds": TARGET_SECONDS,
        "passed": median <= TARGET_SECONDS,
        "skills": len(report["skills"]),
        "by_status": statuses,
        "skill_md_bytes_each": 10 * 1024,
        "environment": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "executable_is_venv": sys.prefix != sys.base_prefix,
        },
    }


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="scriptfy-perf-") as work:
        base = Path(work)
        skills = fixturelib.GENERATED["gen/many-skills-100"](base / "fixture")
        out_dir = base / "out"
        out_dir.mkdir()
        print(json.dumps(measure(skills, out_dir), indent=2))


if __name__ == "__main__":
    main()
