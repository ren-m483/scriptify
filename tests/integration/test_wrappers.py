# ruff: noqa: E501
"""AT-0407-09, 10: the one-purpose programs a measurement session may run (STEP 04-07).

Refusals are tried with ``runner.execute`` replaced by a function that fails the test: a refused
call never reaches the container (and there is no other way to run anything). The tests marked
``docker`` run a real script and the real candidate in the real container.
"""

import ast
import importlib.util
import json
import sys

import pytest

from scriptfy import isolated_run, runner, staging, validation_ledger
from tests.conftest import REPO_ROOT
from tests.direct_helpers import DirectStage

E2E = REPO_ROOT / "docs" / "evidence" / "STEP-04-07" / "e2e"
SPEC = importlib.util.spec_from_file_location("wrappers_0407", E2E / "wrappers.py")
wrappers = importlib.util.module_from_spec(SPEC)
sys.modules["wrappers_0407"] = wrappers
SPEC.loader.exec_module(wrappers)


# ------------------------------------------------------------------ the sandbox (no docker)


@pytest.fixture
def never_runs(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("a refused call must not reach the container")

    monkeypatch.setattr(runner, "execute", forbidden)


class Box:
    """One session folder with an input CSV and the sandbox's config."""

    def __init__(self, base) -> None:
        self.dir = (base / "session").resolve()
        self.dir.mkdir()
        self.csv = self.dir / "input.csv"
        self.csv.write_text("date,region,product,quantity,unit_price\n2026-01-01,East,P,2,1.50\n")
        self.config = {
            "session_dir": str(self.dir), "input": str(self.csv), "runs": str(base / "runs"),
        }  # fmt: skip

    def script(self, text: str = "print(1)\n", name: str = "go.py"):
        path = self.dir / name
        path.write_text(text)
        return path

    def call(self, capsys, *argv: str):
        code = wrappers.sandbox_main(self.config, list(argv))
        out, err = capsys.readouterr()
        return code, out, err


@pytest.fixture
def box(tmp_path) -> Box:
    return Box(tmp_path)


def test_a_script_outside_the_session_is_refused(capsys, box, never_runs, tmp_path):
    other = tmp_path / "x.py"
    other.write_text("print(1)\n")
    code, out, err = box.call(capsys, str(other))
    assert code == 3 and "outside" in err and out == ""


def test_a_dotdot_script_is_refused(capsys, box, never_runs):
    assert box.call(capsys, str(box.dir / ".." / "x.py"))[0] == 3


def test_a_script_that_is_a_link_is_refused(capsys, box, never_runs, tmp_path):
    other = tmp_path / "x.py"
    other.write_text("print(1)\n")
    (box.dir / "linked.py").symlink_to(other)
    code, _, err = box.call(capsys, str(box.dir / "linked.py"))
    assert code == 3 and "link" in err


def test_a_script_that_is_not_there_is_refused(capsys, box, never_runs):
    code, _, err = box.call(capsys, str(box.dir / "none.py"))
    assert code == 3 and "does not exist" in err


@pytest.mark.parametrize(
    "name", ["go.sh", "go", "go.py.txt", "-x.py", ".hidden.py", "a b.py", "é.py"]
)
def test_a_script_with_another_kind_of_name_is_refused(capsys, box, never_runs, name):
    path = box.dir / name
    path.write_text("print(1)\n")
    assert box.call(capsys, str(path))[0] == 3


def test_a_script_over_64_kib_is_refused(capsys, box, never_runs):
    path = box.script("#" * (64 * 1024 + 1))
    code, _, err = box.call(capsys, str(path))
    assert code == 3 and "64 KiB" in err


def test_a_script_that_is_not_text_is_refused(capsys, box, never_runs):
    path = box.dir / "bad.py"
    path.write_bytes(b"\xff\xfe\x00")
    code, _, err = box.call(capsys, str(path))
    assert code == 3 and "UTF-8" in err


def test_an_input_outside_the_session_is_refused(capsys, box, never_runs, tmp_path):
    other = tmp_path / "other.csv"
    other.write_text("x")
    box.config["input"] = str(other)
    path = box.script()
    assert box.call(capsys, str(path))[0] == 3


def test_an_input_over_1_mib_is_refused(capsys, box, never_runs):
    box.csv.write_bytes(b"x" * (1024 * 1024 + 1))
    path = box.script()
    assert box.call(capsys, str(path))[0] == 3


def test_a_sandbox_out_that_is_a_link_is_refused(capsys, box, never_runs, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (box.dir / "sandbox-out").symlink_to(elsewhere)
    path = box.script()
    code, _, err = box.call(capsys, str(path))
    assert code == 3 and "sandbox-out" in err
    assert list(elsewhere.iterdir()) == []


def test_the_sandbox_has_the_limits_the_plan_names():
    limits = wrappers.SANDBOX_LIMITS
    assert limits.timeout_seconds == 60 and limits.stdout_bytes == 16 * 1024
    default = runner.Limits()
    for field in ("memory", "pids", "cpus", "tmp_size", "out_total_bytes", "out_file_bytes"):
        assert getattr(limits, field) == getattr(default, field), field


def test_a_usage_error_and_a_wrong_config_are_exit_2(capsys, box, never_runs):
    assert box.call(capsys)[0] == 2
    assert box.call(capsys, "a.py", "b.py")[0] == 2
    box.config["extra"] = 1
    assert box.call(capsys, "a.py")[0] == 2


def test_without_docker_it_says_so_and_never_runs_on_the_host(capsys, box, monkeypatch):
    monkeypatch.setattr(runner, "docker_binary", lambda env: None)
    path = box.script()
    code, out, err = box.call(capsys, str(path))
    assert code == 7 and "not run" in err and out == ""


def test_the_wrappers_have_no_way_to_start_a_program_themselves():
    tree = ast.parse((E2E / "wrappers.py").read_text(encoding="utf-8"))
    imported = {
        a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    } | {
        n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module
    }
    assert not imported & {"subprocess", "shlex", "pty", "ctypes", "multiprocessing", "socket"}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not names & {"exec", "eval", "compile", "__import__"}
    calls = {
        f"{n.func.value.id}.{n.func.attr}"
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and isinstance(n.func.value, ast.Name)
    }
    assert not calls & {"os.system", "os.popen", "os.execv", "os.spawnv", "os.fork"}
    assert "runner.execute" in calls


# ------------------------------------------------------------------ the sandbox (docker)

SCRIPT = """
import json, os, sys
rows = open("/in/input.csv", encoding="utf-8").read().splitlines()
open("/out/answer.json", "w").write(json.dumps({"rows": len(rows), "user": os.getuid()}))
print(json.dumps({"rows": len(rows)}))
"""


@pytest.mark.docker
def test_a_script_reads_the_input_and_writes_to_out(capsys, box):
    path = box.script(SCRIPT)
    code, out, err = box.call(capsys, str(path))
    assert code == 0, err
    assert json.loads(out) == {"rows": 2}
    written = json.loads((box.dir / "sandbox-out" / "answer.json").read_text())
    assert written["rows"] == 2 and written["user"] == 65534  # not root


@pytest.mark.docker
def test_the_output_of_an_earlier_run_is_replaced(capsys, box):
    box.call(capsys, str(box.script(SCRIPT)))
    other = box.script('open("/out/second.txt", "w").write("x")\n', "two.py")
    assert box.call(capsys, str(other))[0] == 0
    assert sorted(p.name for p in (box.dir / "sandbox-out").iterdir()) == ["second.txt"]


@pytest.mark.docker
@pytest.mark.parametrize(
    "body",
    [
        'open("/in/input.csv", "w").write("x")',
        'open("/work/x", "w").write("x")',
        'open("/etc/x", "w").write("x")',
        'open("/in/new.csv", "w").write("x")',
    ],
)
def test_it_can_write_nowhere_but_out_and_tmp(capsys, box, body):
    path = box.script(body + "\n")
    code, _, err = box.call(capsys, str(path))
    assert code != 0 and ("Read-only" in err or "Permission" in err or "denied" in err), err
    assert box.csv.read_text().startswith("date,region")


@pytest.mark.docker
def test_it_has_no_network(capsys, box):
    path = box.script(
        "import socket\ns = socket.socket()\ns.settimeout(3)\n"
        "try:\n    s.connect(('1.1.1.1', 80))\n    print('CONNECTED')\n"
        "except OSError as e:\n    print('NONET', type(e).__name__)\n"
    )
    code, out, _ = box.call(capsys, str(path))
    assert "CONNECTED" not in out and "NONET" in out


@pytest.mark.docker
def test_it_cannot_see_the_host(capsys, box):
    path = box.script(
        "import os\nprint(sorted(os.listdir('/in')), os.path.exists('/Users'), os.path.exists('/etc/hostname'))\n"
    )
    code, out, _ = box.call(capsys, str(path))
    assert code == 0 and "['input.csv']" in out and "False" in out.split("]", 1)[1].split()[0]


@pytest.mark.docker
def test_an_error_in_the_script_is_returned_with_its_exit_code(capsys, box):
    path = box.script("raise SystemExit(5)\n")
    assert box.call(capsys, str(path))[0] == 5
    path = box.script("1/0\n", "boom.py")
    code, _, err = box.call(capsys, str(path))
    assert code == 1 and "ZeroDivisionError" in err


@pytest.mark.docker
def test_output_over_16_kib_is_cut_and_the_container_stopped(capsys, box):
    path = box.script("while True:\n    print('x' * 1000)\n")
    code, out, err = box.call(capsys, str(path))
    assert len(out) <= 16 * 1024 and "stopped: stdout_limit" in err


@pytest.mark.docker
def test_a_forever_script_is_killed_and_no_container_is_left(capsys, box, monkeypatch):
    monkeypatch.setattr(
        wrappers, "SANDBOX_LIMITS", runner.Limits(timeout_seconds=2, stdout_bytes=1000)
    )
    path = box.script("import time\ntime.sleep(60)\n")
    code, _, err = box.call(capsys, str(path))
    assert "stopped: timeout" in err
    env = runner.docker_env()
    _, listed, _ = runner.docker_call(
        runner.docker_binary(env), env, ["ps", "-aq", "--filter", "label=scriptfy.run"]
    )
    assert listed.strip() == ""


# ------------------------------------------------------------------ the candidate (direct)


@pytest.fixture
def stage(tmp_path) -> DirectStage:
    s = DirectStage(tmp_path)
    s.freeze()
    s.install()
    return s


def seal(stage) -> str:
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    return staging.inspect(stage.folder, record, [])["candidate_hash"]


def validated(stage, candidate: str) -> None:
    validation_ledger.record(
        stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest,
        candidate_hash=candidate, verdict="pass", gates_failed=[], cases_passed=7,
        cases_total=7, original_hash=None, evaluation_hash="sha256:" + "e" * 64,
    )  # fmt: skip


class Session:
    def __init__(self, stage, candidate: str, case_id: str | None = None) -> None:
        self.stage = stage
        self.dir = (stage.base / "session").resolve()
        self.dir.mkdir()
        record = stage.frozen_record()
        cases = isolated_run.load_cases(record, stage.cases)
        self.case = next(c for c in cases if case_id is None or c["id"] == case_id)
        self.csv = self.dir / "input.csv"
        self.csv.write_bytes(self.case["input"])
        self.config = {
            "state_dir": str(stage.layout.state), "frozen": str(stage.frozen),
            "folder": str(stage.folder), "session_dir": str(self.dir),
            "candidate_hash": candidate, "skill_id": stage.skill_id,
            "runs": str(stage.layout.state / "runs"),
        }  # fmt: skip

    def call(self, capsys, *argv: str):
        args = list(argv) or ["--csv", str(self.csv), "--out", str(self.dir / "out")]
        code = wrappers.candidate_main(self.config, args)
        out, err = capsys.readouterr()
        return code, out, err


@pytest.fixture
def session(stage) -> Session:
    candidate = seal(stage)
    validated(stage, candidate)
    return Session(stage, candidate)


def test_a_csv_outside_the_session_is_refused_by_the_candidate_wrapper(
    capsys, session, never_runs, tmp_path
):
    other = tmp_path / "x.csv"
    other.write_text("x")
    code, out, err = session.call(capsys, "--csv", str(other), "--out", str(session.dir / "o"))
    assert code == 3 and "outside" in err and out == ""


def test_a_linked_csv_and_a_dotdot_csv_are_refused(capsys, session, never_runs, tmp_path):
    other = tmp_path / "x.csv"
    other.write_text("x")
    (session.dir / "linked.csv").symlink_to(other)
    out = str(session.dir / "o")
    assert session.call(capsys, "--csv", str(session.dir / "linked.csv"), "--out", out)[0] == 3
    assert session.call(capsys, "--csv", str(session.dir / ".." / "x.csv"), "--out", out)[0] == 3


def test_an_output_folder_that_is_outside_or_not_empty_is_refused(
    capsys, session, never_runs, tmp_path
):
    csv = str(session.csv)
    assert session.call(capsys, "--csv", csv, "--out", str(tmp_path / "elsewhere"))[0] == 3
    (session.dir / "full").mkdir()
    (session.dir / "full" / "x").write_text("x")
    assert session.call(capsys, "--csv", csv, "--out", str(session.dir / "full"))[0] == 3


def test_the_request_file_form_is_a_usage_error(capsys, session, never_runs):
    assert session.call(capsys, "--input", "x", "--out", str(session.dir / "o"))[0] == 2


def test_a_candidate_without_a_passing_validation_is_refused(capsys, stage, never_runs):
    candidate = seal(stage)
    code, _, err = Session(stage, candidate).call(capsys)
    assert code == 3 and "validation" in err


def test_another_candidate_than_the_named_one_is_refused(capsys, session, never_runs):
    session.config["candidate_hash"] = "sha256:" + "0" * 64
    assert session.call(capsys)[0] == 3


def test_a_candidate_that_takes_a_request_file_is_refused(capsys, tmp_path, never_runs):
    from tests.staging_helpers import Stage

    old = Stage(tmp_path)
    old.freeze()
    old.install()
    candidate = seal(old)
    validated(old, candidate)
    code, _, err = Session(old, candidate).call(capsys)
    assert code == 3 and "does not take the CSV path" in err


def test_a_wrong_candidate_config_is_exit_2(capsys, session, never_runs):
    session.config["extra"] = 1
    assert session.call(capsys)[0] == 2


@pytest.mark.docker
def test_the_candidate_runs_in_the_container_and_writes_the_result(capsys, session):
    code, out, err = session.call(capsys)
    assert code == 0, err
    line = json.loads(out)
    expected = session.case["expected"]
    assert line["status"] == expected["status"] and line["result"] == expected
    assert json.loads((session.dir / "out" / "result.json").read_text()) == expected


@pytest.mark.docker
def test_an_error_case_has_exit_code_2_through_the_wrapper(capsys, stage):
    candidate = seal(stage)
    validated(stage, candidate)
    session = Session(stage, candidate, "csv-s2-missing-columns")
    code, out, _ = session.call(capsys)
    assert code == 2 and json.loads(out)["status"] == "error"
