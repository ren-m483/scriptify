"""The temporary world of the STEP 04-07 measurement (a new one; the world of STEP 04-05 stays).

    python world.py create --world DIR   # a new world (DIR must not exist)
    python world.py show   --world DIR   # what is in it, as JSON
    python world.py check  --world DIR   # the original skill is byte-for-byte what it was

Same as STEP 04-05's world (a copy of the fixture skill ``csv-sales-summary``, the large cases,
Scriptfy's state folder, a plugin folder whose ``skills/`` folder is the test root) with the plan
of STEP 04-07. Nothing is written outside DIR. It never records a declaration or an approval:
the user does that at the terminal.
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEP = HERE.parent
REPO = STEP.parents[2]
sys.path[:0] = [str(REPO / "src")]


def _load():
    """STEP 04-05's world.py under another name (this file is also ``world``)."""
    path = REPO / "docs" / "evidence" / "STEP-04-05" / "e2e" / "world.py"
    spec = importlib.util.spec_from_file_location("step0405_world", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


base = _load()

TEMPLATE = STEP / "plan" / "csv-sales-summary-direct.json"
FIXTURE_SKILL = base.FIXTURE_SKILL
load = base.load
check = base.check
tree = base.tree


def create(world: Path) -> dict:
    base.TEMPLATE = TEMPLATE
    return base.create(world)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("action", choices=["create", "show", "check"])
    parser.add_argument("--world", required=True)
    args = parser.parse_args()
    world = Path(args.world)
    if args.action == "create":
        print(json.dumps(create(world), indent=1))
        return 0
    if args.action == "show":
        print(json.dumps(load(world), indent=1))
        return 0
    same = check(world)
    print("the original skill is unchanged" if same else "THE ORIGINAL SKILL CHANGED")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
