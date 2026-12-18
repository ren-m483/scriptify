"""AT-0412-02: the candidate wrapper of STEP 04-12 behaves like the real program about its output
folder: it does NOT make it (``run.py`` does not), accepts any EXISTING folder inside the session
(also the session's own folder and one that is not empty), replaces a ``result.json`` that is
there (the program opens it with "w"), and says so the way ``run.py`` does when it is missing.

The container is replaced by a fake here (``runner.execute``); the wrapper checks come first.
"""

import importlib.util
import json
import sys

import pytest

from scriptfy import isolated_run, runner, staging, validation_ledger
from tests.conftest import REPO_ROOT
from tests.direct_helpers import DirectStage

E2E = REPO_ROOT / "docs" / "evidence" / "STEP-04-12" / "e2e"
SPEC = importlib.util.spec_from_file_location("wrappers_0412", E2E / "wrappers.py")
wrappers = importlib.util.module_from_spec(SPEC)
sys.modules["wrappers_0412"] = wrappers
SPEC.loader.exec_module(wrappers)

MISSING = {
    "schema_version": 1, "status": "error", "summary": "the result file cannot be written",
    "artifacts": [], "warnings": [], "needs_ai": False,
}  # fmt: skip


@pytest.fixture
def stage(tmp_path) -> DirectStage:
    stage = DirectStage(tmp_path)
    stage.freeze()
    stage.install()
    return stage


class Session:
    def __init__(self, stage) -> None:
        record = stage.frozen_record()
        staging.seal(stage.folder, record, [])
        candidate = staging.inspect(stage.folder, record, [])["candidate_hash"]
        validation_ledger.record(
            stage.layout.state, skill_id=stage.skill_id, plan_hash=stage.digest,
            candidate_hash=candidate, verdict="pass", gates_failed=[], cases_passed=7,
            cases_total=7, original_hash=None, evaluation_hash="sha256:" + "e" * 64,
        )  # fmt: skip
        self.dir = (stage.base / "session").resolve()
        self.dir.mkdir()
        cases = isolated_run.load_cases(record, stage.cases)
        self.csv = self.dir / "input.csv"
        self.csv.write_bytes(cases[0]["input"])
        self.config = {
            "state_dir": str(stage.layout.state), "frozen": str(stage.frozen),
            "folder": str(stage.folder), "session_dir": str(self.dir),
            "candidate_hash": candidate, "skill_id": stage.skill_id,
            "runs": str(stage.layout.state / "runs"),
        }  # fmt: skip

    def call(self, capsys, out: str):
        code = wrappers.candidate_main(self.config, ["--csv", str(self.csv), "--out", out])
        text, err = capsys.readouterr()
        return code, text, err


@pytest.fixture
def session(stage) -> Session:
    return Session(stage)


@pytest.fixture
def never_runs(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("a call that stops before the container must not reach it")

    monkeypatch.setattr(runner, "execute", forbidden)


@pytest.fixture
def fake_container(monkeypatch):
    seen = {"calls": 0}
    line = json.dumps({"status": "ok", "result": {"k": 1}}).encode() + b"\n"

    def execute(*args, **kwargs):
        seen["calls"] += 1
        return {
            "infra_error": None, "exit_code": 0, "stdout": line,
            "out_files": {"result.json": b'{"k": 1}\n'},
        }  # fmt: skip

    monkeypatch.setattr(runner, "execute", execute)
    return seen


def test_a_missing_output_folder_is_not_made_and_gives_the_programs_error(
    capsys, session, never_runs
):
    out = session.dir / "out"
    code, text, _err = session.call(capsys, str(out))
    assert code == 2
    assert json.loads(text) == MISSING
    assert text.count("\n") == 1  # one line, as the program prints
    assert not out.exists()  # the wrapper does not make it


def test_an_existing_empty_output_folder_receives_the_result(capsys, session, fake_container):
    out = session.dir / "out"
    out.mkdir()
    code, text, _err = session.call(capsys, str(out))
    assert code == 0 and fake_container["calls"] == 1
    assert (out / "result.json").read_bytes() == b'{"k": 1}\n'
    assert json.loads(text)["status"] == "ok"


def test_the_container_is_not_run_when_the_folder_is_missing(capsys, session, fake_container):
    session.call(capsys, str(session.dir / "nowhere"))
    assert fake_container["calls"] == 0


def test_an_output_folder_that_is_a_file_is_refused(capsys, session, never_runs):
    (session.dir / "out").write_text("x")
    assert session.call(capsys, str(session.dir / "out"))[0] == 3


def test_an_output_folder_that_is_not_empty_is_accepted_like_the_real_program(
    capsys, session, fake_container
):
    (session.dir / "full").mkdir()
    (session.dir / "full" / "x").write_text("x")
    code, text, _err = session.call(capsys, str(session.dir / "full"))
    assert code == 0 and fake_container["calls"] == 1
    assert (session.dir / "full" / "x").read_text() == "x"  # what was there is left alone
    assert (session.dir / "full" / "result.json").read_bytes() == b'{"k": 1}\n'
    assert json.loads(text)["status"] == "ok"


def test_the_sessions_own_folder_is_accepted_as_the_output_folder(capsys, session, fake_container):
    code, _text, _err = session.call(capsys, str(session.dir))
    assert code == 0 and fake_container["calls"] == 1
    assert (session.dir / "result.json").read_bytes() == b'{"k": 1}\n'
    assert session.csv.exists()  # the CSV next to it is not touched


def test_a_result_json_that_is_already_there_is_replaced(capsys, session, fake_container):
    (session.dir / "result.json").write_bytes(b"old and much longer content than the new one\n")
    code, _text, _err = session.call(capsys, str(session.dir))
    assert code == 0
    assert (session.dir / "result.json").read_bytes() == b'{"k": 1}\n'


def test_a_result_json_that_is_a_link_is_refused_and_not_followed(
    capsys, session, fake_container, tmp_path
):
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("keep")
    (session.dir / "result.json").symlink_to(elsewhere)
    code, _text, _err = session.call(capsys, str(session.dir))
    assert code != 0
    assert elsewhere.read_text() == "keep"


def test_a_folder_reached_through_a_link_is_refused(capsys, session, never_runs, tmp_path):
    (session.dir / "real").mkdir()
    (session.dir / "via").symlink_to(session.dir / "real")
    assert session.call(capsys, str(session.dir / "via"))[0] == 3


def test_a_parent_of_the_session_is_refused(capsys, session, never_runs):
    assert session.call(capsys, str(session.dir.parent))[0] == 3


def test_an_output_folder_outside_the_session_is_still_refused(
    capsys, session, never_runs, tmp_path
):
    assert session.call(capsys, str(tmp_path / "elsewhere"))[0] == 3


def test_the_wrapper_never_makes_a_folder_itself():
    text = (E2E / "wrappers.py").read_text(encoding="utf-8")
    start = text.index("def _run_candidate")
    body = text[start : text.index("def candidate_main")]
    assert "out.mkdir" not in body and ".mkdir(" not in body
