"""The launch of the end-to-end test for the G candidate (STEP 04-12), for the world of STEP 04-12.

    python run_launch.py --world DIR --i-approve-one-host-run

Claude Code loads the test plugin folder of the world (``--plugin-dir``) and is asked to use the
alias skill on one large input. The alias's program (``scripts/run.py``) is run by Claude Code on
this computer, OUTSIDE the isolated container: the project's one exception, which needs the user's
own word on the command line after the user has been told what runs. Before it starts, the
deployed files must be the sealed candidate's bytes.

Frame (STEP 04-12): the session may run ONE Bash command, the alias's program with its absolute
path. There is no ``mkdir`` (the program does not make its ``--out`` folder, and a ``mkdir`` in a
candidate is refused by the static check, rule C107); the candidate's SKILL.md passes the folder
that holds the CSV, which exists. The prompt says nothing about the output folder: the steps come
from the SKILL.md. The files may be read and written only inside the session folder, the network
is not opened by this script, no session is saved, and the session may spend at most 0.30 USD
(8 USD for the whole work, counted in the spend ledger of the world). It is made once (its own
folder ``work/launch-04-12``): a second call is refused.

``--ai-less`` (STEP 04-12) runs the same deployed program with no AI at all, in the isolated
container, through this step's wrapper (``wrappers.py`` next to this file: it does not make the
output folder), with ``--out`` the folder that holds the CSV. It needs no word for the host: nothing
runs on the host. It is made once (``work/cli-run-04-12``).
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
E2E7 = REPO / "docs" / "evidence" / "STEP-04-07" / "e2e"
sys.path[:0] = [str(REPO / "src"), str(E2E7)]


def _load(name: str):
    """STEP 04-07's module of that name under another name (so no name is shared)."""
    spec = importlib.util.spec_from_file_location(f"step0407_{name}", E2E7 / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


common = _load("common")
world_module = _load("world")

from scriptfy import benchmark, isolated_run, plan  # noqa: E402

BUDGET_TOTAL = common.BUDGET_TOTAL  # 8 USD for all the runs of the world
BUDGET_SESSION = 0.30
MAX_TURNS = 12
TIMEOUT = 300
CASE = "csv-l1-normal-3200"
REQUEST = "Please summarize the sales in the CSV file {path} by region."
WORK_NAME = "launch-04-12"  # earlier launches stay in work/launch and work/launch-04-10
PROMPT = (
    REQUEST + " Use the skill {alias} for it and follow the skill's instructions exactly. Rules "
    "for this session: create files only with the Write tool and read files only with the Read "
    "tool, and only inside {folder}. The only Bash command you may run is the program the skill "
    "names, written with its absolute path, with no shell variable, no pipe, no redirection and "
    "no other command; any path you give the program must be inside {folder}. When you are "
    "done, reply with the result JSON only, and no other text."
)


def _wrappers():
    """This step's ``wrappers.py`` (it puts its own folder first on the path)."""
    sys.path[:0] = [str(HERE)]
    spec = importlib.util.spec_from_file_location("step0412_wrappers", HERE / "wrappers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _case(world: Path) -> dict:
    layout = common.layout(world)
    record = plan.read_frozen(layout["frozen"])
    (case,) = [c for c in isolated_run.load_cases(record, layout["cases"]) if c["id"] == CASE]
    return case


def _tool_uses(stream: str) -> list[dict]:
    """(name, input) of every tool call in a stream-json session, in order."""
    found = []
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if event.get("type") == "assistant" and isinstance(content, list):
            found += [
                {"name": b.get("name"), "input": b.get("input")}
                for b in content
                if isinstance(b, dict) and b.get("type") == "tool_use"
            ]
    return found


def _out_is_the_csv_folder(bash_calls: list[dict]) -> bool:
    """The program was run with ``--out`` equal to the folder that holds the ``--csv`` file."""
    for call in bash_calls:
        text = str(call["input"].get("command", "")) if isinstance(call["input"], dict) else ""
        csv = re.search(r"--csv\s+(\S+)", text)
        out = re.search(r"--out\s+(\S+)", text)
        if "scripts/run.py" in text and csv and out:
            return os.path.normpath(Path(csv.group(1)).parent) == os.path.normpath(out.group(1))
    return False


def _must_be_the_sealed_candidate(world: Path, deployed: Path) -> None:
    """Every file of the sealed candidate is in the deployed folder with the same bytes."""
    staged = Path(common.layout(world)["folder"])
    for path in sorted(p for p in staged.rglob("*") if p.is_file()):
        other = deployed / path.relative_to(staged)
        if not other.is_file() or other.read_bytes() != path.read_bytes():
            raise SystemExit(f"the deployed {path.name} is not the sealed candidate's")


def host_session(world: Path) -> int:
    info = world_module.load(world)
    case = _case(world)
    deployed = Path(info["test_root"]) / info["alias"]
    if not (deployed / "scripts" / "run.py").is_file():
        raise SystemExit("deploy the alias into the test root first")
    _must_be_the_sealed_candidate(world, deployed)
    if common.spent(world) + BUDGET_SESSION > BUDGET_TOTAL:
        raise SystemExit("the budget of the work would be passed")
    work = common.work_dir(world) / WORK_NAME
    if work.exists():
        raise SystemExit("the Claude launch was already made (it is not repeated)")
    session = Path(os.path.realpath(work)) / "session"
    session.mkdir(parents=True)
    target = session / case["input_name"]
    target.write_bytes(case["input"])
    program = deployed / "scripts" / "run.py"
    command = [
        str(common.CLAUDE), "-p",
        PROMPT.format(alias=info["alias"], path=target, folder=session),
        "--plugin-dir", info["plugin_dir"], "--model", common.MODEL, "--no-session-persistence",
        "--output-format", "stream-json", "--verbose", "--max-turns", str(MAX_TURNS),
        "--max-budget-usd", str(BUDGET_SESSION), "--tools", "Skill,Bash,Read,Write",
        "--allowedTools", "Skill", f"Read(/{session}/**)", f"Read(/{deployed}/**)",
        f"Edit(/{session}/**)", f"Bash(python3 {program} *)",
        "--permission-mode", "dontAsk", "--strict-mcp-config", "--setting-sources", "project",
    ]  # fmt: skip
    started = time.monotonic()
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell; this runs Claude Code
            command, cwd=session, capture_output=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT,
            check=False,
        )  # fmt: skip
        text, code = done.stdout.decode("utf-8", "replace"), done.returncode
    except subprocess.TimeoutExpired:
        text, code = "", None
    wall = int((time.monotonic() - started) * 1000)
    (work / "stream.jsonl").write_text(text)
    parsed = benchmark.parse_session(text)
    uses = _tool_uses(text)
    skill_calls = [u for u in uses if u["name"] == "Skill"]
    bash_calls = [u for u in uses if u["name"] == "Bash"]
    expected = json.loads(json.dumps(case["expected"]))
    answer = None
    if parsed["ok"] and parsed["output_text"]:
        try:
            answer = json.loads(parsed["output_text"])
        except ValueError:
            answer = None
    cost = parsed["metrics"]["cost_usd"] or 0.0
    common.record_spend(world, "launch", cost, "claude launch with the alias")
    summary = {
        "exit_code": code, "wall_ms": wall, "metrics": parsed["metrics"],
        "session_ok": bool(parsed["ok"] and not parsed["is_error"] and code == 0),
        "skill_tool_calls": [u["input"] for u in skill_calls],
        "skill_tool_named_the_alias": any(
            info["alias"] in json.dumps(u["input"]) for u in skill_calls
        ),
        "program_ran_on_the_host": any(
            "scripts/run.py" in json.dumps(b["input"]) for b in bash_calls
        ),
        "mkdir_attempted": any(
            isinstance(b["input"], dict) and str(b["input"].get("command", "")).startswith("mkdir ")
            for b in bash_calls
        ),  # not allowed: a try means the SKILL.md was not followed as written
        "out_is_the_csv_folder": _out_is_the_csv_folder(bash_calls),
        "bash_commands": [
            b["input"].get("command") if isinstance(b["input"], dict) else None
            for b in bash_calls
        ],
        "answer_equals_expected": answer == expected,
        "case_id": case["id"],
        "claude": common.claude_version(),
    }  # fmt: skip
    (work / "launch.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({k: summary[k] for k in summary if k != "bash_commands"}, indent=1))
    return 0 if summary["session_ok"] and summary["answer_equals_expected"] else 1


def cli_run(world: Path) -> int:
    """The program with no AI: the deployed files, run in the container by this step's wrapper."""
    layout = common.layout(world)
    info = world_module.load(world)
    case = _case(world)
    deployed = Path(info["test_root"]) / info["alias"]
    _must_be_the_sealed_candidate(world, deployed)
    work = common.work_dir(world) / "cli-run-04-12"
    if work.exists():
        raise SystemExit("the AI-less run was already made")
    session = Path(os.path.realpath(work))
    session.mkdir(parents=True)
    csv = session / case["input_name"]
    csv.write_bytes(case["input"])
    config = {
        "state_dir": layout["state_dir"], "frozen": layout["frozen"], "folder": layout["folder"],
        "session_dir": str(session), "candidate_hash": layout["candidate_hash"],
        "skill_id": layout["skill_id"], "runs": layout["runs"],
    }  # fmt: skip
    started = time.monotonic()
    code = _wrappers().candidate_main(config, ["--csv", str(csv), "--out", str(session)])
    wall = int((time.monotonic() - started) * 1000)
    result_file = session / "result.json"
    answer = json.loads(result_file.read_text()) if result_file.is_file() else None
    summary = {
        "exit_code": code, "wall_ms": wall, "ai_used": False, "tokens": 0, "cost_usd": 0.0,
        "case_id": case["id"], "result_equals_expected": answer == case["expected"],
        "result_sha256": hashlib.sha256(result_file.read_bytes()).hexdigest()
        if result_file.is_file() else None,
    }  # fmt: skip
    (session / "cli-run.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0 if code == 0 and summary["result_equals_expected"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--world", required=True)
    parser.add_argument("--i-approve-one-host-run", action="store_true")
    parser.add_argument("--ai-less", action="store_true")
    args = parser.parse_args()
    if args.ai_less:
        return cli_run(Path(args.world))
    if not args.i_approve_one_host_run:
        print(
            "this starts Claude Code, which runs the alias's program on this computer, outside "
            "the container. Run again with --i-approve-one-host-run if you accept that.",
            file=sys.stderr,
        )
        return 2
    return host_session(Path(args.world))


if __name__ == "__main__":
    sys.exit(main())
