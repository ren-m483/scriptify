"""AT-0403-13: applying a candidate starts nothing, writes only where it is allowed to, and
has no way to force anything.

These tests read the modules' source with ``ast``. The behaviour is tested apart.
"""

import ast

import pytest

from tests.conftest import REPO_ROOT

SRC = REPO_ROOT / "src" / "scriptfy"
BANNED_IMPORTS = {
    "subprocess", "socket", "importlib", "runpy", "ctypes", "pty", "multiprocessing", "urllib",
    "http", "pickle", "marshal", "shutil", "tempfile",
}  # fmt: skip
BANNED_CALLS = {"eval", "exec", "compile", "__import__", "breakpoint", "input"}
BANNED_ATTRS = {
    "system", "popen", "spawn", "execv", "execve", "fork", "forkpty", "posix_spawn", "Popen",
    "check_output", "check_call", "rmtree", "chmod_all", "environ", "putenv", "chdir",
}  # fmt: skip


def tree(name: str):
    return ast.parse((SRC / name).read_text(encoding="utf-8"))


def imported(name: str) -> set[str]:
    found = set()
    for node in ast.walk(tree(name)):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add((node.module or "").split(".")[0])
    return found


@pytest.mark.parametrize("name", ["deployment.py", "deploy_ledger.py", "deployer.py"])
def test_the_deployment_modules_start_nothing_and_evaluate_nothing(name):
    assert not imported(name) & BANNED_IMPORTS
    for node in ast.walk(tree(name)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in BANNED_CALLS, (name, node.func.id)
        if isinstance(node, ast.Attribute):
            assert node.attr not in BANNED_ATTRS, (name, node.attr)


def test_the_judgement_and_the_journal_do_not_touch_the_file_system_themselves():
    assert not imported("deployment.py") & {"os", "pathlib", "stat", "fcntl"}
    assert imported("deploy_ledger.py") <= {"re", "uuid", "datetime", "scriptfy"}


def test_the_file_operations_are_confined_to_one_module_with_few_imports():
    # STEP 04-04 added hashlib (the hash of a file read for the state of a folder) and re (the
    # shape of a generation id and of a quarantine name); nothing that starts a program or
    # reaches the network was added.
    assert imported("deployer.py") <= {
        "contextlib", "errno", "fcntl", "hashlib", "os", "re", "stat", "uuid", "pathlib",
        "scriptfy",
    }  # fmt: skip


def test_the_application_cannot_reach_the_runner_the_model_or_a_candidate_run():
    for name in ("deployer.py", "deployment.py", "deploy_ledger.py"):
        assert not imported(name) & {"anthropic"}
        source = (SRC / name).read_text(encoding="utf-8")
        for banned in ("runner.", "run_all", "run_one", "docker"):
            assert banned not in source.replace("Docker", ""), (name, banned)


def test_the_deploy_command_cannot_start_a_program_or_run_a_candidate():
    source = (SRC / "cli.py").read_text(encoding="utf-8")
    start = source.index("def run_convert_deploy")
    end = source.index("\ndef ", start + 10)
    body = source[start:end]
    for banned in ("subprocess", "os.system", "runner.", "run_all", "run_one", "isolated_run.run"):
        assert banned not in body, banned
    assert "deployer.apply" in body and "policy.consume" in body


def test_the_approval_is_used_only_after_every_check_and_just_before_the_write():
    source = (SRC / "cli.py").read_text(encoding="utf-8")
    start = source.index("def run_convert_deploy")
    end = source.index("\ndef ", start + 10)
    body = source[start:end]
    assert (
        body.index("deployment.decide")
        < body.index("policy.consume")
        < body.index("deployer.apply")
    )
    assert body.count("policy.consume") == 1


def test_the_command_has_no_flag_that_forces_or_skips_a_check():
    source = (SRC / "cli.py").read_text(encoding="utf-8")
    start = source.index('"deploy"', source.index("conv_commands.add_parser"))
    block = source[start : source.index("commands.add_parser", start)]
    for flag in ("--force", "--yes", "-y", "--assume", "--skip", "--no-check", "--override"):
        assert flag not in block, flag


def test_nothing_writes_into_the_original_skill_folder_or_a_real_skill_root():
    source = (SRC / "deployer.py").read_text(encoding="utf-8")
    assert ".claude" not in source.replace("# ", "")  # the real roots are refused by deployment.py
    judged = (SRC / "deployment.py").read_text(encoding="utf-8")
    assert '".claude"' in judged and "real_root_closed" in judged


def test_the_journal_is_written_before_the_target_root_is_touched():
    source = (SRC / "deployer.py").read_text(encoding="utf-8")
    start = source.index("def apply")
    body = source[start:]
    assert body.index("begin()") < body.index("_write_tree") < body.index("_switch")


def test_a_directory_is_claimed_exclusively_and_never_replaced_by_name():
    source = (SRC / "deployer.py").read_text(encoding="utf-8")
    assert "os.mkdir" in source and "FileExistsError" in source
    for banned in ("os.replace", "rmtree", "os.renames"):
        assert banned not in source
