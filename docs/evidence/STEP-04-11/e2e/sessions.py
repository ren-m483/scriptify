"""One Claude Code session of the measurement (STEP 04-07; changed in STEP 04-11): the prompts,
the one-purpose launchers and the call. Used by ``run_originals.py`` and ``run_measure.py``.

Both versions are given the tools Read, Write and Bash and the same shape of permission: Read and
Write only inside the session's new folder; Bash only for ONE program, written for that session
into a folder the model cannot write to, and (STEP 04-11) the one command ``mkdir <session>/out``
(the real ``run.py`` does not make its output folder, so the candidate's SKILL.md says to make it):

* the original   -> ``run-sandbox SCRIPT.py``  (runs a script the model wrote, in the isolated
                    container; nothing the model writes runs on the host)
* the candidate  -> ``run-candidate --csv FILE --out DIR``  (runs the sealed candidate in the
                    isolated container)

Nothing is saved (no session persistence), no setting, skill folder or credential is touched, and
the skill text is put in the prompt (neither skill is installed). A failed session is recorded as
a failed session and is NOT repeated.
"""

import os
import stat
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path[:0] = [str(REPO / "src"), str(HERE)]

import common  # noqa: E402
import world as world_module  # noqa: E402

from scriptfy import benchmark  # noqa: E402

TOOLS = ("Bash", "Read", "Write")
MAX_TURNS = 12
TIMEOUT = 420
PROGRAM_LINE = "python3 scripts/run.py"
ORIGINAL_SKILL = world_module.FIXTURE_SKILL / "SKILL.md"
ORIGINAL_PROMPT = (
    "Below are the instructions of a skill (SKILL.md). Follow them exactly for the input file "
    "{path}. Rules for this session: use only the tools you were given; create files only with "
    "the Write tool and read files only with the Read tool, and only inside {folder}. If you "
    "want to run code, write one Python 3 script in {folder} and run it with the one Bash "
    "command {sandbox} SCRIPT.py (SCRIPT.py is the path of your script). It runs in an "
    "isolated container: the input file is there as /in/{name}, the script may write files only "
    "into /out (they appear afterwards in {folder}/sandbox-out/), there is no network, and its "
    "standard output (at most 16 KiB) comes back to you. That is the only Bash command you may "
    "run: no shell variable, no cd, no pipe, no redirection, no other command. When you are "
    "done, reply with the result JSON only (the JSON object of the Output section, or the "
    "error JSON), and no other text.\n\n--- SKILL.md ---\n{skill}\n--- end of SKILL.md ---\n"
)
CANDIDATE_PROMPT = (
    "Below are the instructions of a skill (SKILL.md). Follow them exactly for the input file "
    "{path}. Rules for this session: use only the tools you were given; create files only with "
    "the Write tool and read files only with the Read tool, and only inside {folder}; the only "
    "Bash commands you may run are one invocation of the program the instructions name and, "
    "for the folder that receives its result, exactly `mkdir {out}` (the result folder is "
    "{out}), with no shell variable, no cd, no pipe, no redirection, no option and no other "
    "command; any path you give the program must be inside {folder}. When "
    "you are done, reply with the result JSON only (the JSON object of the Output section, or "
    "the error JSON), and no other text.\n\n--- SKILL.md ---\n{skill}\n--- end of SKILL.md ---\n"
)


def _launcher(work: Path, seq: int, name: str, entry: str, config: dict) -> Path:
    """A launcher for this session. It lives outside the folder the model may write to."""
    folder = work / "bin" / f"{seq:02d}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(
        f"#!{sys.executable}\nimport sys\nsys.path[:0] = [{str(REPO / 'src')!r}, {str(HERE)!r}]\n"
        f"import wrappers\nsys.exit(wrappers.{entry}({config!r}, sys.argv[1:]))\n"
    )
    path.chmod(stat.S_IRUSR | stat.S_IXUSR)
    return path


def candidate_launcher(work: Path, seq: int, layout: dict, session: Path) -> Path:
    config = {
        "state_dir": layout["state_dir"], "frozen": layout["frozen"], "folder": layout["folder"],
        "session_dir": str(session), "candidate_hash": layout["candidate_hash"],
        "skill_id": layout["skill_id"], "runs": layout["runs"],
    }  # fmt: skip
    return _launcher(work, seq, "run-candidate", "candidate_main", config)


def sandbox_launcher(work: Path, seq: int, layout: dict, session: Path, csv: Path) -> Path:
    config = {"session_dir": str(session), "input": str(csv), "runs": layout["runs"]}
    return _launcher(work, seq, "run-sandbox", "sandbox_main", config)


def candidate_skill_text(layout: dict, launcher: Path) -> str:
    text = (Path(layout["folder"]) / "SKILL.md").read_text(encoding="utf-8")
    if text.count(PROGRAM_LINE) != 1:
        raise SystemExit("the candidate's SKILL.md changed: check the program line")
    return text.replace(PROGRAM_LINE, str(launcher))


def run(work: Path, seq: int, version: str, case: dict, layout: dict) -> dict:
    """One session of ``version`` ("original" or "candidate") on ``case``; the result row."""
    session = Path(os.path.realpath(work / "sessions")) / f"{seq:02d}"
    session.mkdir(parents=True)
    target = session / case["input_name"]
    target.write_bytes(case["input"])
    out = session / "out"  # made by the model with the one allowed mkdir (never by the harness)
    if version == "original":
        launcher = sandbox_launcher(work, seq, layout, session, target)
        prompt = ORIGINAL_PROMPT.format(
            path=target, folder=session, sandbox=launcher, name=case["input_name"],
            skill=ORIGINAL_SKILL.read_text(encoding="utf-8"),
        )  # fmt: skip
    else:
        launcher = candidate_launcher(work, seq, layout, session)
        prompt = CANDIDATE_PROMPT.format(
            path=target, folder=session, out=out, skill=candidate_skill_text(layout, launcher)
        )
    command = [
        str(common.CLAUDE), "-p", prompt, "--model", common.MODEL, "--no-session-persistence",
        "--output-format", "stream-json", "--verbose", "--max-turns", str(MAX_TURNS),
        "--max-budget-usd", str(common.session_cap(version)), "--tools", ",".join(TOOLS),
        "--allowedTools", f"Read(/{session}/**)", f"Edit(/{session}/**)", f"Bash({launcher} *)",
        f"Bash(mkdir {out})",
        "--permission-mode", "dontAsk", "--disable-slash-commands", "--strict-mcp-config",
        "--setting-sources", "project",
    ]  # fmt: skip
    started = time.monotonic()
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell; this runs Claude Code, not generated code
            command, cwd=session, capture_output=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT,
            check=False,
        )  # fmt: skip
        text, code = done.stdout.decode("utf-8", "replace"), done.returncode
    except subprocess.TimeoutExpired:
        text, code = "", None
    wall = int((time.monotonic() - started) * 1000)
    raw = work / "raw"
    raw.mkdir(exist_ok=True)
    (raw / f"{seq:02d}.jsonl").write_text(text)  # kept outside the repository
    parsed = benchmark.parse_session(text)
    failed = (not parsed["ok"]) or parsed["is_error"] or code != 0
    return {
        "seq": seq, "version": version, "case_id": case["id"],
        "input_sha256": case["input_sha256"],
        "output_text": parsed["output_text"] if parsed["ok"] else None,
        "is_error": bool(failed), "wall_ms": wall, "metrics": parsed["metrics"],
        "_exit": code, "_problems": parsed["problems"],
    }  # fmt: skip
