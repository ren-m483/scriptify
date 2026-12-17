# ruff: noqa: E501
"""AT-0402-12: the wrapper that runs the sealed candidate in a container for the benchmark.

Refusals are tried with ``runner.execute`` replaced by a function that fails the test: a
refused call never reaches the container (and there is no other way to run the candidate).
The tests marked ``docker`` run the real candidate in the real container.
"""

import importlib.util
import json
import sys

import pytest

from scriptfy import isolated_run, runner, staging, validation_ledger
from tests.conftest import REPO_ROOT
from tests.staging_helpers import CANDIDATE_SOURCE, Stage, write

SPEC = importlib.util.spec_from_file_location(
    "candidate_runner", REPO_ROOT / "docs" / "evidence" / "STEP-04-02" / "candidate_runner.py"
)
wrapper = importlib.util.module_from_spec(SPEC)
sys.modules["candidate_runner"] = wrapper
SPEC.loader.exec_module(wrapper)

RUN = "scripts/run.py"
SOURCE = (CANDIDATE_SOURCE / RUN).read_text(encoding="utf-8")


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


def seal(stage: Stage) -> str:
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    return staging.inspect(stage.folder, record, [])["candidate_hash"]


def validated(stage: Stage, candidate: str) -> None:
    validation_ledger.record(
        stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest,
        candidate_hash=candidate, verdict="pass", gates_failed=[], cases_passed=8,
        cases_total=8, original_hash=None, evaluation_hash="sha256:" + "e" * 64,
    )  # fmt: skip


class Session:
    """One session's folder with a case's CSV in it, and the wrapper's config."""

    def __init__(self, stage: Stage, candidate: str, case_id="csv-01-normal") -> None:
        self.stage = stage
        self.dir = (stage.base / "session").resolve()
        self.dir.mkdir()
        record = stage.frozen_record()
        self.case = next(
            c for c in isolated_run.load_cases(record, stage.cases) if c["id"] == case_id
        )
        self.csv = self.dir / "input.csv"
        self.csv.write_bytes(self.case["input"])
        self.request = self.dir / "request.json"
        self.request.write_text(json.dumps({"csv_path": str(self.csv)}))
        self.config = {
            "state_dir": str(stage.layout.state), "frozen": str(stage.frozen),
            "folder": str(stage.folder), "session_dir": str(self.dir),
            "candidate_hash": candidate, "skill_id": stage.skill_id,
            "runs": str(stage.layout.state / "runs"),
        }  # fmt: skip

    def call(self, capsys, *argv: str):
        args = list(argv) or ["--input", str(self.request), "--out", str(self.dir / "out")]
        code = wrapper.main(self.config, args)
        out, err = capsys.readouterr()
        return code, out, err


@pytest.fixture
def never_runs(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("a refused call must not reach the container")

    monkeypatch.setattr(runner, "execute", forbidden)


@pytest.fixture
def session(stage) -> Session:
    candidate = seal(stage)
    validated(stage, candidate)
    return Session(stage, candidate)


# ------------------------------------------------------------------ refusals (nothing is run)


def test_a_csv_outside_the_session_is_refused(capsys, session, never_runs, tmp_path):
    other = tmp_path / "elsewhere.csv"
    other.write_text("region,quantity,unit_price\nEast,1,1.00\n")
    session.request.write_text(json.dumps({"csv_path": str(other)}))
    code, out, err = session.call(capsys)
    assert code == 3 and "outside" in err and out == ""


def test_a_csv_that_is_a_link_is_refused(capsys, session, never_runs, tmp_path):
    other = tmp_path / "elsewhere.csv"
    other.write_text("x")
    (session.dir / "linked.csv").symlink_to(other)
    session.request.write_text(json.dumps({"csv_path": str(session.dir / "linked.csv")}))
    code, _, err = session.call(capsys)
    assert code == 3 and "link" in err


def test_a_dotdot_path_that_leaves_the_session_is_refused(capsys, session, never_runs):
    session.request.write_text(json.dumps({"csv_path": str(session.dir / ".." / "x.csv")}))
    assert session.call(capsys)[0] == 3


@pytest.mark.parametrize(
    "body",
    [
        "not json", "[]", "{}", '{"csv_path": 5}', '{"csv_path": ""}',
        '{"csv_path": "input.csv", "extra": 1}', "x" * 5000,
    ],
)  # fmt: skip
def test_a_request_that_is_not_the_one_shape_is_refused(capsys, session, never_runs, body):
    session.request.write_text(body)
    assert session.call(capsys)[0] == 3


def test_a_request_outside_the_session_is_refused(capsys, session, never_runs, tmp_path):
    other = tmp_path / "request.json"
    other.write_text(json.dumps({"csv_path": str(session.csv)}))
    assert session.call(capsys, "--input", str(other), "--out", str(session.dir / "out"))[0] == 3


def test_an_output_folder_outside_the_session_or_not_empty_is_refused(
    capsys, session, never_runs, tmp_path
):
    assert (
        session.call(capsys, "--input", str(session.request), "--out", str(tmp_path / "out"))[0]
        == 3
    )
    full = session.dir / "full"
    full.mkdir()
    (full / "x").write_text("x")
    assert session.call(capsys, "--input", str(session.request), "--out", str(full))[0] == 3
    assert session.call(capsys, "--input", str(session.request), "--out", str(session.dir))[0] == 3


def test_a_usage_error_is_exit_2(capsys, session, never_runs):
    assert session.call(capsys, "--input", str(session.request))[0] == 2
    assert session.call(capsys, "--nope")[0] == 2


def test_a_candidate_other_than_the_named_one_is_refused(capsys, session, never_runs):
    session.config["candidate_hash"] = "sha256:" + "0" * 64
    code, _, err = session.call(capsys)
    assert code == 3 and "not the candidate" in err


def test_a_candidate_changed_after_it_was_sealed_is_refused(capsys, session, never_runs):
    write(session.stage.folder, RUN, SOURCE + "\n# changed\n")
    code, _, err = session.call(capsys)
    assert code == 3 and "not sealed" in err


def test_a_candidate_without_a_passing_validation_is_refused(capsys, stage, never_runs):
    candidate = seal(stage)
    code, _, err = Session(stage, candidate).call(capsys)
    assert code == 3 and "no passing validation" in err


def test_a_validation_that_failed_is_not_a_passing_one(capsys, stage, never_runs):
    candidate = seal(stage)
    validation_ledger.record(
        stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest,
        candidate_hash=candidate, verdict="fail", gates_failed=["G01"], cases_passed=4,
        cases_total=8, original_hash=None, evaluation_hash="sha256:" + "e" * 64,
    )  # fmt: skip
    assert Session(stage, candidate).call(capsys)[0] == 3


def test_a_wrong_config_is_exit_2(capsys, session, never_runs):
    del session.config["runs"]
    assert session.call(capsys)[0] == 2


def test_without_docker_it_says_so_and_never_runs_on_the_host(capsys, session, monkeypatch):
    monkeypatch.setattr(runner, "docker_binary", lambda env: None)
    code, out, err = session.call(capsys)
    assert code == 7 and "not run" in err and out == ""
    assert not (session.dir / "out").exists()


def test_the_wrapper_has_no_way_to_start_a_program_itself():
    source = (REPO_ROOT / "docs" / "evidence" / "STEP-04-02" / "candidate_runner.py").read_text()
    for banned in ("subprocess", "os.system", "os.popen", "exec(", "eval(", "shell=True"):
        assert banned not in source, banned
    assert "runner.execute" in source


# ------------------------------------------------------------------ the real container


@pytest.mark.docker
def test_the_candidate_runs_in_the_container_and_writes_the_result(capsys, session):
    code, out, err = session.call(capsys)
    assert code == 0, err
    line = json.loads(out)
    assert (
        line["status"] == "ok"
        and line["artifacts"] == ["result.json"]
        and line["needs_ai"] is False
    )
    result = json.loads((session.dir / "out" / "result.json").read_text())
    assert result == session.case["expected"]
    assert oct((session.dir / "out" / "result.json").stat().st_mode & 0o777) == "0o600"


@pytest.mark.docker
def test_an_error_result_is_written_with_exit_code_2(capsys, stage):
    candidate = seal(stage)
    validated(stage, candidate)
    session = Session(stage, candidate, "csv-04-missing-column")
    code, out, _ = session.call(capsys)
    assert code == 2 and json.loads(out)["status"] == "error"
    assert json.loads((session.dir / "out" / "result.json").read_text()) == session.case["expected"]


@pytest.mark.docker
def test_the_container_is_gone_afterwards(capsys, session):
    import subprocess

    assert session.call(capsys)[0] == 0
    names = subprocess.run(  # noqa: S603
        ["docker", "ps", "-a", "--filter", "name=scriptfy-", "--format", "{{.Names}}"],  # noqa: S607
        capture_output=True, text=True, check=True,
    ).stdout.split()  # fmt: skip
    assert names == []
