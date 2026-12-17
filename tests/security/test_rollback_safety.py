"""AT-0404-16: rolling back and recovering start nothing, delete only what Scriptfy made, use the
approval only after the state was seen again, and have no way to force anything.

These tests read the modules' source with ``ast``. The behaviour is tested apart.
"""

import ast
import re

from tests.conftest import REPO_ROOT

SRC = REPO_ROOT / "src" / "scriptfy"
CLI = (SRC / "cli.py").read_text(encoding="utf-8")


def source_of(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8")


def function(name: str, module: str = "deployer.py") -> str:
    """The code of one function (top level) of a module, without its docstring or comments
    (so a word in the explanation cannot stand in for a call)."""
    for node in ast.parse(source_of(module)).body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            body = node.body
            if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body = body[1:]
            return "\n".join(ast.unparse(statement) for statement in body)
    raise AssertionError(f"no function {name} in {module}")


def test_the_rollback_command_cannot_start_a_program_or_run_a_candidate():
    body = function("run_rollback", "cli.py")
    for banned in ("subprocess", "os.system", "runner.", "run_all", "run_one", "isolated_run"):
        assert banned not in body, banned
    assert "deployer.replace" in body and "deployer.recover" in body


def test_the_rollback_command_has_no_flag_that_forces_or_skips_a_check():
    start = CLI.index('"rollback",', CLI.index("rollback = commands.add_parser") - 10)
    block = CLI[start : CLI.index("commands.add_parser", start + 10)]
    for flag in ("--force", "--yes", "-y", "--assume", "--skip", "--no-check", "--override"):
        assert flag not in block, flag
    assert set(re.findall(r'"(--[a-z-]+)"', block)) == {"--target-root", "--alias", "--preview"}


def test_every_check_is_made_before_the_approval_can_be_used():
    body = function("run_rollback", "cli.py")
    order = [
        body.index("gather_rollback"),
        body.index("decide_rollback"),
        body.index("policy.authorize"),
        body.index("_gate_approval"),
    ]
    assert order == sorted(order)
    assert "policy.consume" not in body  # only through the gate that runs inside the lock


def test_the_approval_is_used_inside_the_lock_after_the_state_was_seen_again():
    for name in ("replace", "recover"):
        body = function(name)
        assert body.index("with locked(") < body.index("observe()") < body.index("state_changed")
        assert body.index("state_changed") < body.index("gate()")


def test_a_replacement_is_journalled_first_and_the_old_folder_is_kept_until_the_commit():
    body = function("replace")
    steps = [
        "begin(gate())", "set_aside()", "_write_tree", "archive(started)", "_move(target, old)",
        "_move(tmp, target)", "'committed'", "for leftover in (old, tmp)",
    ]  # fmt: skip
    positions = [body.index(step) for step in steps]
    assert positions == sorted(positions), dict(zip(steps, positions, strict=True))


def test_a_failed_replacement_puts_the_old_folder_back_before_it_says_it_failed():
    body = function("replace")
    assert body.index("_put_back(") < body.index("end(started, 'failed'")
    assert "os.path.lexists(old)" in body  # a failure is complete only if the old folder is back


def test_quarantined_edits_and_stored_generations_are_never_deleted_by_a_rollback():
    text = source_of("deployer.py")
    tree = ast.parse(text)
    functions = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
    holders = {
        node.name
        for node in functions
        if "QUARANTINE" in (ast.get_source_segment(text, node) or "")
    }
    assert holders == {"quarantine_copy"}
    assert "_remove_tree(final)" not in function("quarantine_copy")
    for banned in ("os.replace", "rmtree", "os.renames"):
        assert banned not in text, banned
    # a generation is dropped by one function, which a rollback never calls
    for name in ("replace", "recover"):
        assert "drop_generation" not in function(name) or name == "recover"
    assert "drop_generation" in function("recover")  # only the unfinished apply's own copy


def test_a_recovery_drops_only_the_generation_that_the_unfinished_apply_made():
    body = function("recover")
    assert body.index("started['action'] == 'apply'") < body.index("drop_generation")
    assert "started['deployment_id']" in body


def test_only_scriptfys_own_leftovers_are_swept_by_token():
    body = function("sweep")
    assert "TOKEN.match" in body and "tmp_name(" in body and "old_name(" in body
    assert "iterdir" not in body and "listdir" not in body and "glob" not in body


def test_the_state_of_a_folder_is_read_without_following_links():
    body = function("observe")
    assert "is_symlink()" in body and "follow_symlinks=False" in body
    assert "O_NOFOLLOW" in function("_file_digest")
    for name in ("_read_files", "read_generation"):
        text = function(name)
        assert "O_NOFOLLOW" in text or "is_symlink()" in text or "lstat" in text, name


def test_nothing_in_the_rollback_says_the_original_was_changed():
    assert '"original_changed": True' not in CLI
    assert "'original_changed': True" not in CLI
    body = function("_rollback_body", "cli.py")
    assert "'original_changed': False" in body


def test_no_module_defines_two_top_level_functions_with_the_same_name():
    # A second ``def`` of a name silently replaces the first, and every caller of the first gets
    # the second's signature (a rollback helper once took over the one ``convert run`` uses).
    repeated = {}
    for path in sorted(SRC.glob("*.py")):
        seen = set()
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if node.name in seen:
                    repeated.setdefault(path.name, []).append(node.name)
                seen.add(node.name)
    assert repeated == {}
