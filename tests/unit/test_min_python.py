"""AT-0409-02..05: a candidate says the oldest Python it needs; applying it checks the python3
of this computer first (ADR 0010 section 12.3, B).

The manifest may hold ``runtime.min_python``. ``scriptfy convert deploy`` (and its preview) asks
``python3`` of this computer for its version, through ``runner.host_python``, and stops when it
is older than the candidate's minimum or cannot be read. Nothing here runs a candidate.
"""

import json
import stat
from pathlib import Path

import pytest

from scriptfy import deployment, hostpython, reporting, staging
from tests.staging_helpers import MANIFEST, Stage, put_manifest, read
from tests.unit.test_deployment import good

SRC = Path(__file__).resolve().parents[2] / "src" / "scriptfy"


# --------------------------------------------------------------- AT-0409-02: the manifest


@pytest.fixture
def stage(tmp_path):
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


def declare(stage, **change) -> None:
    data = json.loads(read(stage.folder, MANIFEST))
    data["runtime"] = data["runtime"] | change
    put_manifest(stage.folder, data)


def inspected(stage) -> dict:
    return staging.inspect(stage.folder, stage.frozen_record(), ("SKILL.md",))


def min_problems(stage) -> list[str]:
    return [p for p in inspected(stage)["problems"] if "min_python" in p]


def test_a_manifest_without_the_key_is_still_good_and_says_none(stage):
    found = inspected(stage)
    assert not [p for p in found["problems"] if "runtime" in p]
    assert found["min_python"] is None


@pytest.mark.parametrize("value", ["3.8", "3.9", "3.10", "3.12", "3.19"])
def test_a_plain_minimum_version_is_taken(stage, value):
    declare(stage, min_python=value)
    assert min_problems(stage) == []
    assert inspected(stage)["min_python"] == value


@pytest.mark.parametrize(
    "value",
    ["3.7", "3.20", "3", "3.9.1", "4.0", "3.09", "3.9 ", " 3.9", "3.9\n", "", "latest", "3.x",
     9, 3.9, None, ["3.9"], {"v": "3.9"}, True],
)  # fmt: skip
def test_anything_else_is_a_problem_and_is_not_taken(stage, value):
    declare(stage, min_python=value)
    assert min_problems(stage) != []
    assert inspected(stage)["min_python"] is None


def test_other_unknown_runtime_keys_are_still_refused(stage):
    declare(stage, python_min="3.9")
    assert any("unknown key" in p for p in inspected(stage)["problems"])


def test_the_minimum_is_part_of_the_candidate_hash(stage):
    before = inspected(stage)["candidate_hash"]
    declare(stage, min_python="3.9")
    after = inspected(stage)["candidate_hash"]
    declare(stage, min_python="3.10")
    assert len({before, after, inspected(stage)["candidate_hash"]}) == 3


# --------------------------------------------------------------- AT-0409-03: asking python3


def fake(folder: Path, name: str, body: str) -> None:
    path = folder / name
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(stat.S_IRWXU)


def test_the_version_of_python3_on_the_path_is_read(tmp_path):
    fake(tmp_path, "python3", 'echo "3.9.6"\n')
    assert hostpython.probe(path=str(tmp_path)) == {"found": "3.9.6", "reason": None}


def test_python3_is_asked_in_isolated_mode_with_nothing_but_the_path(tmp_path, monkeypatch):
    record = tmp_path / "record"
    fake(
        tmp_path, "python3",
        f'echo "$@" > {record}.args\nenv > {record}.env\necho "3.12.1"\n',
    )  # fmt: skip
    for name, value in (("PYTHONPATH", "/x"), ("PYTHONSTARTUP", "/y"), ("SECRET_TOKEN", "z")):
        monkeypatch.setenv(name, value)
    assert hostpython.probe(path=str(tmp_path))["found"] == "3.12.1"
    args = Path(f"{record}.args").read_text().split()
    assert args[0] == "-I" and "-c" in args
    seen = Path(f"{record}.env").read_text()
    assert "SECRET_TOKEN" not in seen and "PYTHONPATH" not in seen and "PYTHONSTARTUP" not in seen


def test_a_relative_folder_on_the_path_is_never_used(tmp_path, monkeypatch):
    planted = tmp_path / "planted"
    planted.mkdir()
    fake(planted, "python3", 'echo "3.99.0"\n')
    monkeypatch.chdir(tmp_path)
    assert hostpython.probe(path="planted")["found"] is None
    assert hostpython.probe(path=".")["found"] is None


def test_the_first_absolute_python3_on_the_path_wins(tmp_path):
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    fake(first, "python3", 'echo "3.9.6"\n')
    fake(second, "python3", 'echo "3.14.0"\n')
    assert hostpython.probe(path=f"{first}:{second}")["found"] == "3.9.6"


@pytest.mark.parametrize(
    ("body", "reason", "timeout"),
    [
        ('echo "hello"\n', "not a version", 10),
        ('echo "3"\n', "not a version", 10),
        ('echo "3.9.6.1"\n', "not a version", 10),
        ('echo ""\n', "not a version", 10),
        ("exit 3\n", "failed", 10),
        ("exec /bin/sleep 5\n", "timed out", 0.5),
        ("/usr/bin/yes aaaaaaaaaa | /usr/bin/head -c 100000\n", "not a version", 10),
    ],
)  # fmt: skip
def test_what_cannot_be_read_is_unknown_with_a_reason_and_never_an_error(
    tmp_path, body, reason, timeout
):
    fake(tmp_path, "python3", body)
    found = hostpython.probe(path=str(tmp_path), timeout=timeout)
    assert found["found"] is None and reason in found["reason"]


def test_no_python3_at_all_is_unknown(tmp_path):
    found = hostpython.probe(path=str(tmp_path))
    assert found["found"] is None and "no python3" in found["reason"]


def test_a_python3_that_cannot_be_started_is_unknown(tmp_path):
    (tmp_path / "python3").write_text("#!/nonexistent/interpreter\n")
    (tmp_path / "python3").chmod(stat.S_IRWXU)
    found = hostpython.probe(path=str(tmp_path))
    assert found["found"] is None and found["reason"]


def test_the_probe_adds_exactly_one_place_that_starts_a_process_and_runner_is_unchanged():
    runner_text = (SRC / "runner.py").read_text(encoding="utf-8")
    assert runner_text.count("subprocess.run(") == 1 and runner_text.count("subprocess.Popen(") == 1
    assert "host_python" not in runner_text and "hostpython" not in runner_text
    probe_text = (SRC / "hostpython.py").read_text(encoding="utf-8")
    assert probe_text.count("subprocess.run(") == 1 and "Popen" not in probe_text
    assert "shell" not in probe_text and "os.system" not in probe_text
    assert '"-I", "-c", CODE' in probe_text and "env={" in probe_text


# --------------------------------------------------------------- AT-0409-04: the gate


@pytest.mark.parametrize(
    ("declared", "probed", "status"),
    [
        (None, None, "not_declared"),
        (None, {"found": "3.9.6", "reason": None}, "not_declared"),
        ("3.9", {"found": "3.9.6", "reason": None}, "ok"),
        ("3.9", {"found": "3.12.1", "reason": None}, "ok"),
        ("3.10", {"found": "3.10.0", "reason": None}, "ok"),
        ("3.10", {"found": "3.9.6", "reason": None}, "too_old"),
        ("3.8", {"found": "3.7.9", "reason": None}, "too_old"),
        ("3.9", {"found": "3.10.0", "reason": None}, "ok"),
        ("3.12", {"found": "3.9.6", "reason": None}, "too_old"),
        ("3.9", {"found": None, "reason": "no python3 was found on the PATH"}, "unknown"),
        ("3.9", None, "unknown"),
    ],
)  # fmt: skip
def test_the_fact_compares_the_numbers_not_the_text(declared, probed, status):
    fact = deployment.host_python_fact(declared, probed)
    assert fact["status"] == status and fact["declared"] == declared


def test_ten_is_newer_than_nine():
    # "3.10" < "3.9" as text; as numbers it is the other way round.
    assert deployment.host_python_fact("3.9", {"found": "3.10.2", "reason": None})["status"] == "ok"
    assert (
        deployment.host_python_fact("3.10", {"found": "3.9.6", "reason": None})["status"]
        == "too_old"
    )


def fact(status, declared="3.9", found="3.9.6", reason=None):
    return {"status": status, "declared": declared, "found": found, "reason": reason}


def test_an_old_python_stops_the_application_with_its_numbers():
    found = deployment.decide(good(host_python=fact("too_old", "3.10", "3.9.6")))
    assert found["code"] == "host_python_too_old" and found["exit"] == deployment.EXIT_REFUSED
    assert "3.10" in found["message"] and "3.9.6" in found["message"]
    assert "/" not in found["message"]


def test_a_python_that_cannot_be_read_stops_the_application_with_the_reason():
    found = deployment.decide(
        good(host_python=fact("unknown", found=None, reason="no python3 was found on the PATH"))
    )
    assert found["code"] == "host_python_unknown" and found["exit"] == deployment.EXIT_REFUSED
    assert "no python3" in found["message"]


@pytest.mark.parametrize("status", ["ok", "not_declared"])
def test_a_good_python_or_no_declaration_does_not_stop_it(status):
    assert deployment.decide(good(host_python=fact(status))) is None


def test_facts_from_older_callers_without_the_key_are_judged_as_before():
    assert "host_python" not in good()
    assert deployment.decide(good()) is None


def test_the_python_gate_comes_after_the_candidate_and_the_place_and_before_the_state():
    old = fact("too_old", "3.10", "3.9.6")
    assert deployment.decide(good(host_python=old, candidate="changed"))["code"] == (
        "candidate_changed"
    )
    assert deployment.decide(good(host_python=old, root=("root_invalid", "x")))["code"] == (
        "root_invalid"
    )
    assert deployment.decide(good(host_python=old, conflict=("conflict", "x")))["code"] == (
        "conflict"
    )
    assert deployment.decide(good(host_python=old, interrupted=True))["code"] == (
        "host_python_too_old"
    )
    assert deployment.decide(good(host_python=old, state="EDITED"))["code"] == (
        "host_python_too_old"
    )


def test_the_new_stops_are_in_the_table_with_no_path_in_their_messages():
    for code in ("host_python_too_old", "host_python_unknown"):
        exit_code, message = deployment.STOPS[code]
        assert exit_code == deployment.EXIT_REFUSED and message and "/" not in message


# --------------------------------------------------------------- the preview shows it


def body(**change):
    base = {
        "alias": "csv-sales-summary-scriptfy",
        "root": {"root_id": "root:1", "folder": "skills"},
        "files": [], "files_total": 0, "validation": None, "benchmark": None,
        "candidate_hash": "sha256:" + "1" * 64, "binding": "sha256:" + "2" * 64,
    }  # fmt: skip
    return deployment.preview_body(**(base | change))


def render(view) -> str:
    return reporting.convert_deploy_table({"mode": "preview", "preview": view})


def test_the_preview_says_the_minimum_and_the_version_found():
    text = render(body(host_python=fact("ok", "3.9", "3.9.6")))
    assert "needs Python 3.9 or newer" in text and "3.9.6" in text and "ok" in text


def test_the_preview_says_plainly_when_nothing_was_declared_or_checked():
    text = render(body(host_python=deployment.host_python_fact(None, None)))
    assert "declares no minimum" in text and "not checked" in text


def test_a_preview_without_the_fact_prints_nothing_about_python():
    assert "Python" not in render(body())
    assert body()["host_python"] is None


def test_the_binding_of_an_approval_does_not_depend_on_the_python_check():
    a = body(host_python=fact("ok"))["binding_hash"]
    b = body(host_python=fact("too_old"))["binding_hash"]
    assert a == b


# --------------------------------------------------------------- the gathering of the facts


def test_gather_takes_the_probe_as_an_argument_and_never_starts_anything_itself():
    text = (SRC / "deploy_gate.py").read_text(encoding="utf-8")
    assert "host_python" in text and "subprocess" not in text and "runner" not in text


def test_the_cli_asks_python3_only_for_a_candidate_that_declares_a_minimum():
    text = (SRC / "cli.py").read_text(encoding="utf-8")
    assert "hostpython.probe(" in text
    start = text.index("def run_convert_deploy")
    assert text.index("hostpython.probe(", start) > start


def test_a_declared_minimum_without_a_probe_is_unknown_not_ok():
    assert deployment.host_python_fact("3.9", None)["status"] == "unknown"
