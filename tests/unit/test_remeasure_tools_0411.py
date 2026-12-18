"""AT-0411-02: the session builder of the STEP 04-11 measurement, with the Claude call replaced."""

import importlib.util
import json
import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT

FOLDER = REPO_ROOT / "docs" / "evidence" / "STEP-04-11" / "e2e"


def load(name: str):
    sys.path[:0] = [str(FOLDER), str(REPO_ROOT / "src")]
    try:
        for stale in ("common", "world", "sessions", "wrappers"):
            sys.modules.pop(stale, None)
        spec = importlib.util.spec_from_file_location(f"t0411_{name}", FOLDER / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        del sys.path[:2]


@pytest.fixture(scope="module")
def sessions():
    return load("sessions")


@pytest.fixture(scope="module")
def measure():
    return load("run_measure")


CASE = {"id": "c1", "input_name": "input.csv", "input": b"a,b\n", "input_sha256": "0" * 64}


def layout(tmp_path) -> dict:
    folder = tmp_path / "staging"
    folder.mkdir()
    (folder / "SKILL.md").write_text("Run `python3 scripts/run.py --csv X --out Y`.\n")
    return {
        "state_dir": str(tmp_path / "state"), "frozen": str(tmp_path / "f.json"),
        "folder": str(folder), "candidate_hash": "sha256:" + "a" * 64,
        "skill_id": "personal:x/y", "runs": str(tmp_path / "runs"),
    }  # fmt: skip


class Fake:
    def __init__(self) -> None:
        self.argv: list[str] = []
        self.cwd = None

    def __call__(self, argv, **kwargs):
        self.argv, self.cwd = argv, kwargs.get("cwd")
        assert kwargs.get("shell") is not True and kwargs["stdin"] == subprocess.DEVNULL
        return subprocess.CompletedProcess(argv, 0, stdout=b"", stderr=b"")


def run(sessions, monkeypatch, tmp_path, version):
    fake = Fake()
    monkeypatch.setattr(sessions.subprocess, "run", fake)
    work = tmp_path / "work"
    work.mkdir()
    row = sessions.run(work, 1, version, CASE, layout(tmp_path))
    return fake, row, work


@pytest.mark.parametrize("version", ["original", "candidate"])
def test_both_versions_get_the_same_tools_and_a_session_of_their_own(
    sessions, monkeypatch, tmp_path, version
):
    fake, row, work = run(sessions, monkeypatch, tmp_path, version)
    argv = fake.argv
    assert argv[argv.index("--tools") + 1] == "Bash,Read,Write"
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert "--no-session-persistence" in argv and "--plugin-dir" not in argv
    assert argv[argv.index("--setting-sources") + 1] == "project"
    session = work / "sessions" / "01"
    assert fake.cwd == session.resolve() or str(fake.cwd) == str(session.resolve())
    assert (session / "input.csv").read_bytes() == b"a,b\n"
    assert row["is_error"] is True  # an empty answer is a failed session, not a pass


@pytest.mark.parametrize(("version", "cap"), [("original", "0.5"), ("candidate", "0.3")])
def test_each_version_has_its_own_session_cap(sessions, monkeypatch, tmp_path, version, cap):
    fake, _, _ = run(sessions, monkeypatch, tmp_path, version)
    assert float(fake.argv[fake.argv.index("--max-budget-usd") + 1]) == float(cap)


@pytest.mark.parametrize(
    ("version", "program"), [("original", "run-sandbox"), ("candidate", "run-candidate")]
)
def test_bash_is_allowed_for_one_launcher_and_one_mkdir_and_both_versions_alike(
    sessions, monkeypatch, tmp_path, version, program
):
    fake, _, work = run(sessions, monkeypatch, tmp_path, version)
    start = fake.argv.index("--allowedTools") + 1
    allowed = []
    for part in fake.argv[start:]:
        if part.startswith("--"):
            break
        allowed.append(part)
    session = str((work / "sessions" / "01").resolve())
    rules = [r for r in allowed if r.startswith("Bash(")]
    assert len(rules) == 2, rules
    assert rules[0].endswith(f"/bin/01/{program} *)")
    assert rules[1] == f"Bash(mkdir {session}/out)"  # exactly this command, no option, no star
    launcher = work / "bin" / "01" / program
    assert launcher.is_file() and not str(launcher).startswith(session)
    assert not launcher.stat().st_mode & 0o222  # nobody can write it
    assert f"Read(/{session}/**)" in allowed and f"Edit(/{session}/**)" in allowed
    assert all(r.startswith(("Bash(", "Read(", "Edit(")) for r in allowed)


def test_the_original_is_told_how_to_use_the_sandbox_and_the_candidate_gets_the_launcher(
    sessions, monkeypatch, tmp_path
):
    fake, _, work = run(sessions, monkeypatch, tmp_path, "original")
    prompt = fake.argv[fake.argv.index("-p") + 1]
    assert "/in/input.csv" in prompt and "/out" in prompt and "sandbox-out" in prompt
    assert "no network" in prompt and "isolated container" in prompt
    assert f"{work}/bin/01/run-sandbox SCRIPT.py" in prompt


def test_the_candidates_program_line_is_replaced_by_its_launcher_once(
    sessions, monkeypatch, tmp_path
):
    fake, _, work = run(sessions, monkeypatch, tmp_path, "candidate")
    prompt = fake.argv[fake.argv.index("-p") + 1]
    assert prompt.count("python3 scripts/run.py") == 0
    assert f"{work}/bin/01/run-candidate --csv X --out Y" in prompt


def test_the_launchers_hold_only_a_config_and_a_call_to_the_wrapper(sessions, tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    path = sessions.sandbox_launcher(
        work, 3, {"runs": "/r"}, tmp_path / "s", tmp_path / "s" / "i.csv"
    )
    lines = path.read_text().splitlines()
    assert lines[0].startswith("#!") and lines[-1].startswith("sys.exit(wrappers.sandbox_main(")
    config = json.loads(
        lines[-1].split("sandbox_main(", 1)[1].rsplit(", sys.argv", 1)[0].replace("'", '"')
    )
    assert set(config) == {"session_dir", "input", "runs"}


def test_the_plan_of_sessions_is_42_alternating_and_balanced(measure):
    cases = [{"id": f"c{i}"} for i in range(7)]
    order = measure.plan_order(cases)
    assert len(order) == 42 and [s for s, _, _ in order] == list(range(1, 43))
    assert [v for _, v, _ in order] == ["original", "candidate"] * 21
    for case in cases:
        assert sorted(v for _, v, c in order if c is case) == ["candidate"] * 3 + ["original"] * 3


def test_the_candidate_is_not_told_that_the_program_makes_its_output_folder(
    sessions, monkeypatch, tmp_path
):
    fake, _, work = run(sessions, monkeypatch, tmp_path, "candidate")
    prompt = fake.argv[fake.argv.index("-p") + 1]
    session = (work / "sessions" / "01").resolve()
    assert "makes its own output folder" not in prompt
    assert "makes its own" not in prompt
    assert f"mkdir {session}/out" in prompt  # the one command that may make it
    assert f"{session}/out" in prompt  # which folder it is
    assert "must be inside" in prompt


def test_the_candidate_prompt_allows_the_mkdir_but_does_not_order_it(
    sessions, monkeypatch, tmp_path
):
    """The steps are the skill's (its SKILL.md); the prompt only says what is allowed."""
    fake, _, _ = run(sessions, monkeypatch, tmp_path, "candidate")
    prompt = fake.argv[fake.argv.index("-p") + 1].split("--- SKILL.md ---")[0]
    for order in ("first run mkdir", "you must run mkdir", "run `mkdir", "then run the program"):
        assert order not in prompt, order


def test_the_original_prompt_is_the_one_of_step_04_07(sessions):
    assert "sandbox-out" in sessions.ORIGINAL_PROMPT and "mkdir" not in sessions.ORIGINAL_PROMPT


def test_both_versions_have_the_same_budget_and_turns_as_before(sessions):
    assert sessions.MAX_TURNS == 12 and sessions.TIMEOUT == 420
