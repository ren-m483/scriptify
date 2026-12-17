"""AT-0407-01..05: the ``{input_path}`` placeholder (ADR 0010 proposal 5-A).

A candidate may take the path of its input file as an argument (``--csv /in/<name>``) instead of a
request file. These tests name what the manifest check, the container's arguments and the
isolated run do with it; the container itself is in
``tests/integration/test_candidate_direct_docker.py``.
"""

import ast
import re
from pathlib import Path

import pytest

from scriptfy import casecheck, isolated_run, runner, staging
from tests.staging_helpers import MANIFEST, Stage, put_manifest, read

ENTRY = "scripts/run.py"
DIRECT = ["python3", ENTRY, "--csv", "{input_path}", "--out", "{output_dir}"]
LEGACY = ["python3", ENTRY, "--input", "{input}", "--out", "{output_dir}"]
SRC = Path(__file__).resolve().parents[2] / "src" / "scriptfy"


@pytest.fixture
def stage(tmp_path):
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


def runtime(stage, **change) -> None:
    import json

    data = json.loads(read(stage.folder, MANIFEST))
    data["runtime"] = data["runtime"] | change
    put_manifest(stage.folder, data)


def command_problems(stage) -> list[str]:
    found = staging.inspect(stage.folder, stage.frozen_record(), ("SKILL.md",))["problems"]
    return [p for p in found if "runtime.command" in p]


# --- AT-0407-01: the manifest


def test_the_manifest_may_name_the_input_file_directly(stage):
    runtime(stage, command=DIRECT)
    assert command_problems(stage) == []


def test_the_request_file_form_is_still_good(stage):
    runtime(stage, command=LEGACY)
    assert command_problems(stage) == []


@pytest.mark.parametrize(
    "command",
    [
        ["python3", ENTRY, "--csv", "{input_path}", "--input", "{input}", "--out", "{output_dir}"],
        ["python3", ENTRY, "--csv", "{input_path}"],
        ["python3", ENTRY, "--out", "{output_dir}"],
        [
            "python3",
            ENTRY,
            "--csv",
            "{input_path}",
            "--c2",
            "{input_path}",
            "--out",
            "{output_dir}",
        ],
        ["python3", ENTRY, "--csv={input_path}", "--out", "{output_dir}"],
        ["python3", ENTRY, "--csv", "{input_path}x", "--out", "{output_dir}"],
        ["python3", ENTRY, "--csv", "{input_path}; rm -rf /", "--out", "{output_dir}"],
        ["python3", ENTRY, "--csv", "{input-path}", "--out", "{output_dir}"],
        ["python3", ENTRY, "--csv", "{input_path}", "--out", "{output_dir}", "{output_dir}"],
        ["python3", ENTRY, "--csv", "/in/data.csv", "--out", "{output_dir}"],
    ],
)
def test_a_command_with_the_wrong_placeholders_is_named(stage, command):
    runtime(stage, command=command)
    assert command_problems(stage), command


def test_the_placeholders_of_the_manifest_are_the_three_the_runner_knows():
    assert set(staging.PLACEHOLDERS) == {"{input}", "{input_path}", "{output_dir}"}


# --- AT-0407-02: the container's arguments

GOOD_NAMES = ["data.csv", "a", "A-1_b.c.csv", "1.csv", "x" * 64]
BAD_NAMES = [
    "", None, "request.json", "../a.csv", "a/b.csv", "/etc/passwd", "a b.csv", "a\nb.csv",
    "-r.csv", "a.csv\n", ".hidden", "x" * 65, "a;b", "a$b.csv", "é.csv", "a\x00b",
]  # fmt: skip


def test_the_input_path_becomes_the_file_in_the_container():
    assert runner.container_command(DIRECT, ENTRY, "data.csv") == [
        "python3", "-I", ENTRY, "--csv", "/in/data.csv", "--out", "/out",
    ]  # fmt: skip


@pytest.mark.parametrize("name", GOOD_NAMES)
def test_a_safe_input_file_name_is_used_as_it_is(name):
    assert runner.container_command(DIRECT, ENTRY, name)[4] == f"/in/{name}"


@pytest.mark.parametrize("name", BAD_NAMES)
def test_an_unsafe_input_file_name_is_refused(name):
    with pytest.raises(runner.RunnerError):
        runner.container_command(DIRECT, ENTRY, name)


def test_the_input_path_needs_a_file_name():
    with pytest.raises(runner.RunnerError):
        runner.container_command(DIRECT, ENTRY)


def test_the_request_file_form_is_unchanged_whatever_the_file_name():
    expected = ["python3", "-I", ENTRY, "--input", "/in/request.json", "--out", "/out"]
    assert runner.container_command(LEGACY, ENTRY) == expected
    assert runner.container_command(LEGACY, ENTRY, "data.csv") == expected


@pytest.mark.parametrize(
    "command",
    [
        ["python3", ENTRY, "--csv", "{input_path}", "--input", "{input}"],
        ["python3", ENTRY, "--csv", "{input_path}", "--c", "{input_path}"],
        ["python3", ENTRY, "--csv={input_path}"],
        ["python3", ENTRY, "--csv", "{input_path}/x"],
        ["python3", ENTRY, "--csv", "/in/data.csv"],
    ],
)
def test_a_command_the_manifest_would_refuse_is_refused_again(command):
    with pytest.raises(runner.RunnerError):
        runner.container_command(command, ENTRY, "data.csv")


def test_the_two_forms_of_the_input_are_never_both_in_one_command():
    with pytest.raises(runner.RunnerError):
        runner.container_command(
            ["python3", ENTRY, "--a", "{input}", "--b", "{input_path}"], ENTRY, "data.csv"
        )


# --- AT-0407-03: the isolated run


class Stop(Exception):
    """Raised by the fake runner so that nothing is started."""


def case_of(name="data.csv") -> dict:
    return {
        "id": "c1", "independent": False, "category": "x", "input_name": name,
        "input": b"a,b\n", "expected": {"status": "ok"},
    }  # fmt: skip


def capture(monkeypatch) -> dict:
    seen: dict = {}

    def fake(files, command, inputs, **kwargs):
        seen.update(command=command, inputs=inputs)
        raise Stop

    monkeypatch.setattr(runner, "execute", fake)
    return seen


def document_of(stage) -> dict:
    return stage.frozen_record()["plan"]


def run_one(stage, command, case):
    return isolated_run.run_one(
        document_of(stage), case, {}, command, base_dir=stage.layout.state / "runs", env={},
        limits=runner.Limits(timeout_seconds=5, stdout_bytes=1000),
    )  # fmt: skip


def test_a_direct_run_puts_only_the_input_file_in_the_container(stage, monkeypatch):
    seen = capture(monkeypatch)
    command = runner.container_command(DIRECT, ENTRY, "data.csv")
    with pytest.raises(Stop):
        run_one(stage, command, case_of())
    assert seen["inputs"] == {"data.csv": b"a,b\n"}
    assert seen["command"] == command


def test_a_request_file_run_is_as_before(stage, monkeypatch):
    seen = capture(monkeypatch)
    command = runner.container_command(LEGACY, ENTRY)
    with pytest.raises(Stop):
        run_one(stage, command, case_of())
    assert set(seen["inputs"]) == {"data.csv", casecheck.INPUT_NAME}
    assert seen["inputs"]["data.csv"] == b"a,b\n"


def test_run_all_makes_the_command_of_each_case(stage, monkeypatch):
    commands = []

    def fake(document, case, files, command, **kwargs):
        commands.append(command)
        return {"id": case["id"], "passed": True, "not_run": False}

    monkeypatch.setattr(isolated_run, "run_one", fake)
    manifest = {
        "runtime": {"command": DIRECT, "entry": ENTRY, "timeout_seconds": 5, "stdout_max_bytes": 99}
    }
    cases = [case_of("one.csv") | {"id": "a"}, case_of("two.csv") | {"id": "b"}]
    isolated_run.run_all(
        stage.frozen_record(), cases, {}, manifest, base_dir=stage.layout.state / "runs", env={}
    )
    assert [c[4] for c in commands] == ["/in/one.csv", "/in/two.csv"]


def test_run_all_with_a_request_file_makes_one_command_for_all(stage, monkeypatch):
    commands = []

    def fake(document, case, files, command, **kwargs):
        commands.append(command)
        return {"id": case["id"], "passed": True, "not_run": False}

    monkeypatch.setattr(isolated_run, "run_one", fake)
    manifest = {
        "runtime": {"command": LEGACY, "entry": ENTRY, "timeout_seconds": 5, "stdout_max_bytes": 99}
    }
    cases = [case_of("one.csv") | {"id": "a"}, case_of("two.csv") | {"id": "b"}]
    isolated_run.run_all(
        stage.frozen_record(), cases, {}, manifest, base_dir=stage.layout.state / "runs", env={}
    )
    assert commands[0] == commands[1] == runner.container_command(LEGACY, ENTRY)


def test_a_case_file_name_that_cannot_be_used_is_not_run(stage, monkeypatch):
    seen = capture(monkeypatch)
    for name in ("request.json", "a b.csv", "../x.csv"):
        with pytest.raises((casecheck.Unsupported, runner.RunnerError)):
            isolated_run.run_all(
                stage.frozen_record(), [case_of(name)], {},
                {"runtime": {"command": DIRECT, "entry": ENTRY, "timeout_seconds": 5,
                             "stdout_max_bytes": 99}},
                base_dir=stage.layout.state / "runs", env={},
            )  # fmt: skip
    assert seen == {}


# --- AT-0407-04: the plan's input contract does not change


def test_a_plan_whose_input_is_not_one_string_property_is_not_run_in_either_form(
    stage, monkeypatch
):
    import copy

    seen = capture(monkeypatch)
    document = copy.deepcopy(document_of(stage))
    assert casecheck.unsupported(document) == []
    document["contract"]["input"]["schema"]["properties"]["other"] = {"type": "string"}
    assert casecheck.unsupported(document)
    for command in (
        runner.container_command(DIRECT, ENTRY, "data.csv"),
        runner.container_command(LEGACY, ENTRY),
    ):
        with pytest.raises(casecheck.Unsupported):
            isolated_run.run_one(
                document, case_of(), {}, command, base_dir=stage.layout.state / "runs", env={},
                limits=runner.Limits(timeout_seconds=5, stdout_bytes=1000),
            )  # fmt: skip
    assert seen == {}


# --- AT-0407-05: nothing new may start a program


def calls(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            target = node.func
            parts = []
            while isinstance(target, ast.Attribute):
                parts.append(target.attr)
                target = target.value
            if isinstance(target, ast.Name):
                parts.append(target.id)
            found.add(".".join(reversed(parts)))
    return found


def test_isolated_run_and_casecheck_start_no_program():
    for name in ("isolated_run.py", "casecheck.py", "staging.py"):
        found = calls(SRC / name)
        assert not {c for c in found if c.startswith(("subprocess.", "os.system", "os.popen"))}, (
            name
        )
        assert not {"exec", "eval", "compile", "__import__"} & found, name


def test_the_name_rule_of_the_container_is_one_pattern():
    text = (SRC / "runner.py").read_text(encoding="utf-8")
    assert len(re.findall(r"\[A-Za-z0-9\]\[A-Za-z0-9\._-\]\{0,63\}", text)) >= 1
