"""The two last runs of the end-to-end test (after ``convert deploy``), for the world of STEP 04-07.

    python run_launch.py claude --world DIR --i-approve-one-host-run   # Claude Code uses the alias
    python run_launch.py cli    --world DIR                            # the program, without any AI

``claude`` starts ONE Claude Code session that loads the test plugin folder of the world
(``--plugin-dir``) and is asked to use the alias skill on one large input. The alias's program
(``scripts/run.py``) is run by Claude Code on this computer, OUTSIDE the isolated container: that
is the one exception to the project's rule that generated code runs only in the container, and it
needs the user's own word on the command line (``--i-approve-one-host-run``) after the user has
been told what runs. The Bash tool is allowed for that one program only, files may be read and
written only inside the session folder, the network is not opened by this script, no session is
saved, and the session may spend at most 0.30 USD (the limit for the whole work is 8 USD, counted
in the spend ledger of the world). It is made once: a second call is refused.

``cli`` runs the same program with no AI at all, in the isolated container (no network, read-only
input, limits), through the wrapper of STEP 04-07, after checking that the deployed files are the
sealed candidate's bytes.
"""

import argparse
import hashlib
import importlib.util
import json
import os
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
PROMPT = (
    REQUEST + " Use the skill {alias} for it and follow the skill's instructions exactly. Rules "
    "for this session: create files only with the Write tool and read files only with the Read "
    "tool, and only inside {folder}; the only Bash command you may run is the program the skill "
    "names, written with its absolute path, with no shell variable, no pipe, no redirection and "
    "no other command; any path you give the program must be inside {folder}. When you are "
    "done, reply with the result JSON only, and no other text."
)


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


def host_session(world: Path) -> int:
    info = world_module.load(world)
    case = _case(world)
    deployed = Path(info["test_root"]) / info["alias"]
    if not (deployed / "scripts" / "run.py").is_file():
        raise SystemExit("deploy the alias into the test root first")
    if common.spent(world) + BUDGET_SESSION > BUDGET_TOTAL:
        raise SystemExit("the budget of the work would be passed")
    work = common.work_dir(world) / "launch"
    if work.exists():
        raise SystemExit("the Claude launch was already made (it is not repeated)")
    session = Path(os.path.realpath(work)) / "session"
    session.mkdir(parents=True)
    target = session / case["input_name"]
    target.write_bytes(case["input"])
    program = deployed / "scripts" / "run.py"
    command = [
        str(common.CLAUDE), "-p", PROMPT.format(alias=info["alias"], path=target, folder=session),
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
    """The program with no AI: the deployed files, run in the container by the wrapper."""
    import wrappers

    layout = common.layout(world)
    info = world_module.load(world)
    case = _case(world)
    deployed = Path(info["test_root"]) / info["alias"]
    staged = Path(layout["folder"])
    for path in sorted(p for p in staged.rglob("*") if p.is_file()):
        other = deployed / path.relative_to(staged)
        if not other.is_file() or other.read_bytes() != path.read_bytes():
            raise SystemExit(f"the deployed {path.name} is not the sealed candidate's")
    work = common.work_dir(world) / "cli-run"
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
    code = wrappers.candidate_main(config, ["--csv", str(csv), "--out", str(session / "out")])
    wall = int((time.monotonic() - started) * 1000)
    result_file = session / "out" / "result.json"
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
    parser.add_argument("phase", choices=["claude", "cli"])
    parser.add_argument("--world", required=True)
    parser.add_argument("--i-approve-one-host-run", action="store_true")
    args = parser.parse_args()
    world = Path(args.world)
    if args.phase == "cli":
        return cli_run(world)
    if not args.i_approve_one_host_run:
        print(
            "this starts Claude Code, which runs the alias's program on this computer, outside "
            "the container. Run again with --i-approve-one-host-run if you accept that.",
            file=sys.stderr,
        )
        return 2
    return host_session(world)


if __name__ == "__main__":
    sys.exit(main())
