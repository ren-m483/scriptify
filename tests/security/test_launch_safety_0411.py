"""AT-0411-03: the launch script of STEP 04-11 (the launch of the E candidate) keeps
the rules of the project. As in STEP 04-10 the session may also run ``mkdir <session>/out``
(one command, nothing else); the prompt only ALLOWS it, the steps come from the
candidate's SKILL.md.

It is read with ``ast`` and the text, and run with Claude Code and the container replaced by
fakes (the real run needs the user's word on the command line and money).
"""

import ast
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

SCRIPT = REPO_ROOT / "docs" / "evidence" / "STEP-04-11" / "e2e" / "run_launch.py"
FLAG = "--i-approve-one-host-run"


def source() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def calls() -> list[ast.Call]:
    return [n for n in ast.walk(ast.parse(source())) if isinstance(n, ast.Call)]


def dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return node.id if isinstance(node, ast.Name) else ""


@pytest.fixture
def launch():
    spec = importlib.util.spec_from_file_location("step0411_run_launch", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    yield module
    sys.modules.pop(spec.name, None)


# ---------------------------------------------------------------- the text


def test_no_shell_no_eval_and_one_program_started():
    started = []
    for call in calls():
        target = dotted(call.func)
        assert target not in {"os.system", "os.popen", "eval", "exec", "os.execv", "os.execvp"}
        for keyword in call.keywords:
            if keyword.arg == "shell":
                assert isinstance(keyword.value, ast.Constant) and keyword.value.value is False
        if target.startswith("subprocess."):
            started.append(target)
    assert started == ["subprocess.run"]  # Claude Code itself, as an argument list


def test_it_makes_no_approval_no_declaration_and_calls_no_cli():
    text = source()
    for forbidden in (
        "approvals.grant", "declarations.append", "declare_own", ".grant(", "approvals.consume",
        "policy.consume", "cli.main", "quiet_cli", "rollback", "deploy(",
    ):  # fmt: skip
        assert forbidden not in text, forbidden


def test_no_permission_bypass_and_no_real_skills_folder():
    text = source()
    for flag in ("--dangerously-skip-permissions", "bypassPermissions", "acceptEdits", "--yolo"):
        assert flag not in text
    assert '"--permission-mode", "dontAsk"' in text
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert ".claude" not in node.value.replace(".claude-plugin", ""), node.value[:60]


def test_the_budget_and_the_limits_are_the_agreed_ones(launch):
    assert launch.BUDGET_TOTAL == 8.0
    assert launch.BUDGET_SESSION == 0.30
    assert launch.MAX_TURNS == 12
    assert launch.CASE == "csv-l1-normal-3200"
    assert launch.WORK_NAME == "launch-04-11"  # a new folder: the record of STEP 04-09 stays


def test_without_the_users_word_nothing_starts(launch, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["run_launch.py", "--world", str(tmp_path)])
    monkeypatch.setattr(launch.subprocess, "run", lambda *a, **k: pytest.fail("started"))
    assert launch.main() == 2
    assert FLAG in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_the_flag_of_step_04_10_is_not_enough(launch, tmp_path, monkeypatch):
    monkeypatch.setattr(
        sys, "argv", ["run_launch.py", "--world", str(tmp_path), "--i-approve-one-more-host-run"]
    )
    monkeypatch.setattr(launch.subprocess, "run", lambda *a, **k: pytest.fail("started"))
    with pytest.raises(SystemExit):
        launch.main()  # argparse refuses an unknown flag


# ---------------------------------------------------------------- the host session, with fakes


@pytest.fixture
def fake_world(launch, tmp_path, monkeypatch):
    world = tmp_path / "world"
    staged = tmp_path / "staged"
    deployed = world / "plugin" / "skills" / "alias-x"
    for folder in (staged, deployed):
        (folder / "scripts").mkdir(parents=True)
        (folder / "scripts" / "run.py").write_text("print(1)\n")
        (folder / "SKILL.md").write_text("skill\n")
    info = {
        "test_root": str(world / "plugin" / "skills"), "alias": "alias-x",
        "plugin_dir": str(world / "plugin"),
    }  # fmt: skip
    case = {"id": launch.CASE, "input_name": "input.csv", "input": b"a,b\n", "expected": {"k": 1}}
    monkeypatch.setattr(launch.world_module, "load", lambda _w: info)
    monkeypatch.setattr(launch.common, "layout", lambda _w: {"folder": str(staged)})
    monkeypatch.setattr(launch, "_case", lambda _w: case)
    monkeypatch.setattr(launch.common, "claude_version", lambda: "fake 1.0")
    stream = json.dumps({"type": "result"})
    seen = {}

    class Done:
        stdout = stream.encode()
        returncode = 0

    def run(command, **kwargs):
        seen["command"] = command
        seen["kwargs"] = kwargs
        return Done()

    monkeypatch.setattr(launch.subprocess, "run", run)
    monkeypatch.setattr(
        launch.benchmark, "parse_session",
        lambda _t: {
            "ok": True, "is_error": False, "output_text": json.dumps({"k": 1}),
            "metrics": {"cost_usd": 0.02, "total_tokens": 10},
        },
    )  # fmt: skip
    return world, deployed, staged, seen, launch


def test_the_session_command_allows_exactly_two_bash_commands(fake_world):
    world, deployed, _staged, seen, launch = fake_world
    world.mkdir(exist_ok=True)
    assert launch.host_session(world) == 0
    command = seen["command"]
    session = (world / "work" / "launch-04-11" / "session").resolve()
    allowed = command[command.index("--allowedTools") + 1 : command.index("--permission-mode")]
    program = Path(deployed / "scripts" / "run.py")
    bash_rules = [a for a in allowed if a.startswith("Bash(")]
    assert bash_rules == [f"Bash(python3 {program} *)", f"Bash(mkdir {session}/out)"]
    for rule in bash_rules[1:]:
        assert "*" not in rule and " -p" not in rule and ";" not in rule and "&" not in rule
    assert "Bash(*)" not in command
    assert allowed[0] == "Skill"
    for rule in allowed:
        if rule.startswith(("Read(", "Edit(")):
            assert str(session) in rule or str(deployed.resolve()) in rule, rule
    assert command[command.index("--permission-mode") + 1] == "dontAsk"
    assert command[command.index("--max-budget-usd") + 1] == "0.3"
    assert command[command.index("--tools") + 1] == "Skill,Bash,Read,Write"
    assert "--no-session-persistence" in command and "--strict-mcp-config" in command
    assert command[command.index("--plugin-dir") + 1] == str(world / "plugin")
    assert "--setting-sources" in command and "project" in command
    assert Path(seen["kwargs"]["cwd"]).resolve() == session
    assert seen["kwargs"].get("shell") in (None, False)


def test_the_prompt_allows_the_one_mkdir_and_names_the_out_folder_but_does_not_order_it(
    fake_world,
):
    world, _deployed, _staged, seen, launch = fake_world
    world.mkdir(exist_ok=True)
    launch.host_session(world)
    command = seen["command"]
    prompt = command[command.index("-p") + 1]
    session = (world / "work" / "launch-04-11" / "session").resolve()
    assert f"mkdir {session}/out" in prompt  # the one command that is allowed
    assert f"{session}/out" in prompt  # which folder it is
    for order in ("first `mkdir", "first run mkdir", "you must run mkdir", "then the program"):
        assert order not in prompt, order  # the skill's own steps say what to do
    assert not (session / "out").exists()  # the script does not make it; Claude Code does


def test_nothing_in_the_prompt_says_that_the_program_makes_the_folder(fake_world):
    world, _deployed, _staged, seen, launch = fake_world
    world.mkdir(exist_ok=True)
    launch.host_session(world)
    command = seen["command"]
    prompt = command[command.index("-p") + 1]
    assert "makes its own" not in prompt and "program makes" not in prompt


def test_the_launch_is_made_once_and_its_cost_is_recorded(fake_world):
    world, _deployed, _staged, _seen, launch = fake_world
    world.mkdir(exist_ok=True)
    launch.host_session(world)
    summary = json.loads((world / "work" / "launch-04-11" / "launch.json").read_text())
    assert summary["answer_equals_expected"] is True and summary["case_id"] == launch.CASE
    assert launch.common.spent(world) == pytest.approx(0.02)
    with pytest.raises(SystemExit, match="not repeated"):
        launch.host_session(world)


def test_the_records_of_the_earlier_launches_do_not_count_as_this_launch(fake_world):
    world, _deployed, _staged, _seen, launch = fake_world
    (world / "work" / "launch").mkdir(parents=True)  # the first launch (STEP 04-09)
    (world / "work" / "launch-04-10").mkdir(parents=True)  # the second (STEP 04-10)
    assert launch.host_session(world) == 0
    assert (world / "work" / "launch-04-11" / "launch.json").is_file()


def test_the_launch_stops_when_the_budget_would_be_passed(fake_world):
    world, _deployed, _staged, _seen, launch = fake_world
    work = world / "work"
    work.mkdir(parents=True)
    (work / "spend.jsonl").write_text(json.dumps({"stage": "x", "usd": 7.8}) + "\n")
    with pytest.raises(SystemExit, match="budget"):
        launch.host_session(world)
    assert not (work / "launch-04-11").exists()


def test_the_launch_needs_the_alias_deployed_first(fake_world):
    world, deployed, _staged, _seen, launch = fake_world
    (deployed / "scripts" / "run.py").unlink()
    with pytest.raises(SystemExit, match="deploy"):
        launch.host_session(world)


def test_the_launch_refuses_files_that_are_not_the_sealed_candidates(fake_world):
    world, deployed, _staged, seen, launch = fake_world
    world.mkdir(exist_ok=True)
    (deployed / "scripts" / "run.py").write_text("print(2)\n")  # changed after sealing
    with pytest.raises(SystemExit, match="not the sealed candidate"):
        launch.host_session(world)
    assert "command" not in seen  # nothing started
    assert not (world / "work" / "launch-04-11").exists()


def test_a_missing_deployed_file_is_also_refused(fake_world):
    world, deployed, _staged, seen, launch = fake_world
    world.mkdir(exist_ok=True)
    (deployed / "SKILL.md").unlink()
    with pytest.raises(SystemExit, match="not the sealed candidate"):
        launch.host_session(world)
    assert "command" not in seen


def test_a_wrong_answer_is_reported_as_wrong_not_changed(fake_world, monkeypatch):
    world, _deployed, _staged, _seen, launch = fake_world
    world.mkdir(exist_ok=True)
    monkeypatch.setattr(
        launch.benchmark, "parse_session",
        lambda _t: {
            "ok": True, "is_error": False, "output_text": json.dumps({"k": 2}),
            "metrics": {"cost_usd": 0.02, "total_tokens": 10},
        },
    )  # fmt: skip
    assert launch.host_session(world) == 1
    summary = json.loads((world / "work" / "launch-04-11" / "launch.json").read_text())
    assert summary["answer_equals_expected"] is False


def test_the_tool_uses_are_read_from_the_stream(launch):
    stream = "\n".join(
        [
            "not json",
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {"type": "text", "text": "x"},
                            {"type": "tool_use", "name": "Skill", "input": {"skill": "a"}},
                            {"type": "tool_use", "name": "Bash", "input": {"command": "c"}},
                        ]
                    },
                }
            ),
        ]
    )
    assert launch._tool_uses(stream) == [
        {"name": "Skill", "input": {"skill": "a"}},
        {"name": "Bash", "input": {"command": "c"}},
    ]


def test_the_summary_says_whether_the_mkdir_was_used(fake_world, monkeypatch):
    world, _deployed, _staged, _seen, launch = fake_world
    world.mkdir(exist_ok=True)
    monkeypatch.setattr(
        launch,
        "_tool_uses",
        lambda _t: [
            {"name": "Skill", "input": {"skill": "scriptfy-e2e:alias-x"}},
            {"name": "Bash", "input": {"command": "mkdir /s/out"}},
            {
                "name": "Bash",
                "input": {"command": "python3 /d/scripts/run.py --csv a --out /s/out"},
            },
        ],
    )
    launch.host_session(world)
    summary = json.loads((world / "work" / "launch-04-11" / "launch.json").read_text())
    assert summary["mkdir_used"] is True
    assert summary["program_ran_on_the_host"] is True
    assert summary["skill_tool_named_the_alias"] is True
