"""The temporary world of the STEP 04-05 end-to-end run.

    python world.py create --world DIR   # a new world (DIR must not exist)
    python world.py show   --world DIR   # what is in it, as JSON
    python world.py check  --world DIR   # the original skill is byte-for-byte what it was

The world holds a copy of the fixture skill ``csv-sales-summary`` (the user's chosen low-risk
skill: synthetic, no real data), the large-input cases, the plan, Scriptfy's state folder, and a
plugin folder whose ``skills/`` folder is the test root the alias is applied to. Nothing is
written outside DIR. This script never records a declaration or an approval: the user does that
at the terminal (``scriptfy declare``, ``scriptfy approve``).
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEP = HERE.parent
REPO = STEP.parents[2]
sys.path.insert(0, str(REPO / "src"))

from scriptfy import inventory, plan  # noqa: E402

FIXTURE_SKILL = REPO / "tests" / "fixtures" / "home" / "dot-claude" / "skills" / "csv-sales-summary"
CASES = STEP / "cases" / "csv-sales-summary"
TEMPLATE = STEP / "plan" / "csv-sales-summary-large.json"
PLUGIN_NAME = "scriptfy-e2e"


def tree(root: Path) -> dict[str, str]:
    """Every file under ``root`` and its hash (to show that nothing changed)."""
    return {
        str(p.relative_to(root)): plan.file_hash(p) for p in sorted(root.rglob("*")) if p.is_file()
    }


def refuse_place(world: Path) -> None:
    resolved = Path(os.path.realpath(world.parent)) / world.name
    home = Path.home()
    if REPO in resolved.parents or resolved == REPO:
        raise SystemExit("the world must be outside the repository")
    for forbidden in (home / "Documents", home / "Desktop", home / "Library" / "Mobile Documents"):
        if forbidden in resolved.parents:
            raise SystemExit("the world must be outside iCloud folders")
    if any(part.startswith(".claude") and part != ".claude-plugin" for part in resolved.parts):
        raise SystemExit("the world must not be inside a .claude folder")


def create(world: Path) -> dict:
    refuse_place(world)
    if world.exists():
        raise SystemExit("the world must not exist yet")
    world.mkdir(parents=True, mode=0o755)
    personal = world / "personal-skills"
    personal.mkdir(mode=0o755)
    shutil.copytree(FIXTURE_SKILL, personal / "csv-sales-summary", symlinks=True)
    cases = world / "cases-root"
    shutil.copytree(CASES, cases)
    state = world / "state"
    (world / "work").mkdir(mode=0o755)
    plugin = world / "plugin"
    (plugin / ".claude-plugin").mkdir(parents=True, mode=0o755)
    (plugin / ".claude-plugin" / "plugin.json").write_text(
        json.dumps(
            {
                "name": PLUGIN_NAME, "version": "0.0.1",
                "description": "Test root of Scriptfy's STEP 04-05 end-to-end run. Holds only "
                "what Scriptfy applied there.",
            },
            indent=1,
        )
        + "\n"
    )  # fmt: skip
    root = plugin / "skills"
    root.mkdir(mode=0o755)
    report = inventory.scan([inventory.personal_root(str(personal))])
    (found,) = [s for s in report["skills"] if s["relative_path"] == "csv-sales-summary"]
    document = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    document["source"]["skill_id"] = found["skill_id"]
    if document["source"]["source_hash"] != found["content_hash"]:
        raise SystemExit("the copy of the skill is not the skill the plan names")
    plan_file = world / "plan.json"
    plan_file.write_text(
        json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    info = {
        "world": str(world), "personal_root": str(personal), "cases_root": str(cases),
        "state_dir": str(state), "plan": str(plan_file), "skill_id": found["skill_id"],
        "plugin_dir": str(plugin), "test_root": str(root),
        "alias": document["deploy"]["alias"], "plan_hash": plan.plan_hash(document),
        "original_tree": tree(personal / "csv-sales-summary"),
    }  # fmt: skip
    (world / "world.json").write_text(json.dumps(info, indent=1) + "\n")
    return info


def load(world: Path) -> dict:
    return json.loads((world / "world.json").read_text())


def check(world: Path) -> bool:
    info = load(world)
    now = tree(Path(info["personal_root"]) / "csv-sales-summary")
    return now == info["original_tree"]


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
