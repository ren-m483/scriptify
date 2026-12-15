"""AT-0204-01..06 and 17: the v0.1 Skill that Claude Code loads (skill/scriptfy/).

See docs/evidence/STEP-02-04/acceptance.md. The package is checked as a whole: what files it
holds, what its frontmatter asks of Claude Code, how big it is (it must stay short, with the
details in references/ that are read only when needed), that it passes Scriptfy's own checks, and
that every command it shows is a command the real parser accepts. Nothing here starts Claude.
"""

import re
import shlex
import shutil
import stat
from pathlib import Path

import pytest
import yaml

from scriptfy import cli, frontmatter
from tests.conftest import REPO_ROOT
from tests.provenance_helpers import Layout, run_command

PACKAGE = REPO_ROOT / "skill" / "scriptfy"
SKILL_MD = PACKAGE / "SKILL.md"
REFERENCES = ["references/analysis-document.md", "references/commands.md"]
EXPECTED_FILES = ["SKILL.md", *REFERENCES]
ALLOWED_KEYS = {"name", "description", "argument-hint", "disable-model-invocation"}


def text_of(rel: str) -> str:
    return (PACKAGE / rel).read_text(encoding="utf-8")


def all_files() -> list[Path]:
    return sorted(p for p in PACKAGE.rglob("*") if p.is_file() or p.is_symlink())


def code_lines() -> list[tuple[str, str]]:
    """(file, line) for every line inside a fenced code block of the package."""
    found = []
    for rel in EXPECTED_FILES:
        inside = False
        for line in text_of(rel).splitlines():
            if line.startswith("```"):
                inside = not inside
            elif inside:
                found.append((rel, line))
    return found


# --- AT-0204-01: what the package holds


def test_the_package_holds_the_skill_and_two_references_and_nothing_else():
    assert [str(p.relative_to(PACKAGE)) for p in all_files()] == sorted(EXPECTED_FILES)


def test_no_file_is_executable_hidden_or_a_link():
    for path in PACKAGE.rglob("*"):
        assert not path.is_symlink(), path
        assert not any(part.startswith(".") for part in path.relative_to(PACKAGE).parts), path
        if path.is_file():
            assert not stat.S_IMODE(path.stat().st_mode) & 0o111, f"{path} is executable"
    assert not list(PACKAGE.rglob("*.py")) and not list(PACKAGE.rglob("*.sh"))


def test_the_package_is_not_inside_a_dot_claude_folder():
    assert ".claude" not in PACKAGE.parts
    assert not list(REPO_ROOT.glob("**/.claude"))


# --- AT-0204-02: what Claude Code is asked to do with it


def test_the_frontmatter_is_strictly_valid_and_names_the_skill():
    parsed = frontmatter.parse(SKILL_MD.read_bytes(), "scriptfy")
    assert parsed.status == "valid", parsed.problems
    assert parsed.name == "scriptfy"
    assert parsed.description and len(parsed.description) <= 1024
    assert "inventory" in parsed.description and "analyze" in parsed.description


def test_it_is_started_by_the_user_only_and_asks_for_no_extra_power():
    parsed = frontmatter.parse(SKILL_MD.read_bytes(), "scriptfy")
    data = parsed.data
    assert set(data) == ALLOWED_KEYS
    assert yaml.safe_load(text_of("SKILL.md").split("---")[1])["disable-model-invocation"] is True
    assert data["argument-hint"].startswith("inventory")
    raw = yaml.safe_load(text_of("SKILL.md").split("---")[1])
    for key in ("allowed-tools", "hooks", "context", "shell", "model", "agent", "paths"):
        assert key not in raw


# --- AT-0204-03: short, with the details one step away


def test_the_skill_is_short():
    text = text_of("SKILL.md")
    assert len(text.splitlines()) <= 80
    assert len(text.encode()) <= 6 * 1024


@pytest.mark.parametrize("rel", REFERENCES)
def test_each_reference_is_small(rel):
    assert len(text_of(rel).encode()) <= 12 * 1024


@pytest.mark.parametrize("rel", EXPECTED_FILES)
def test_nothing_in_the_package_runs_fetches_or_imports(rel):
    text = text_of(rel)
    assert not re.search(r"^\s*!", text, re.MULTILINE), "a line starting with '!'"
    assert "!`" not in text
    assert not re.search(r"(^|\s)@[\w./~-]+", text), "an @ import"
    for forbidden in (
        "$(",
        "curl ",
        "wget ",
        "pip install",
        "sudo ",
        "eval ",
        "rm -rf",
        "--consume",
    ):
        assert forbidden not in text, forbidden
    assert not re.search(r"https?://", text), "a link to fetch"


def test_the_references_are_pointed_to_by_relative_links_and_not_copied():
    skill = text_of("SKILL.md")
    for rel in REFERENCES:
        assert f"({rel})" in skill, f"{rel} is not linked from SKILL.md"
        body = text_of(rel)
        lines = [line.strip() for line in body.splitlines() if len(line.strip()) > 60]
        assert lines, rel
        copied = [line for line in lines if line in skill]
        assert not copied, f"{rel} is copied into SKILL.md: {copied[:1]}"


# --- AT-0204-04: Scriptfy checks its own package


@pytest.fixture
def installed(tmp_path) -> Path:
    """The package copied under a skills folder, as the install procedure says."""
    skills = tmp_path / "skills"
    shutil.copytree(PACKAGE, skills / "scriptfy")
    return skills


def run_on(capsys, installed: Path, *args: str):
    state = ["--state-dir", str(installed.parent / "state")] if args[0] != "inventory" else []
    return run_command(capsys, *args, "--personal-root", str(installed), *state, "--format", "json")


def test_scriptfy_finds_its_own_package_valid_with_no_warning(capsys, installed):
    code, out, err = run_on(capsys, installed, "inventory")
    assert code == 0, err
    import json

    (skill,) = json.loads(out)["skills"]
    assert skill["status"] == "ok" and skill["warnings"] == []
    assert skill["frontmatter"]["status"] == "valid"
    assert skill["invocation_name"] == "scriptfy"
    assert skill["files"] == sorted(EXPECTED_FILES)


def test_scriptfy_leaves_itself_out_of_conversion(capsys, installed):
    code, out, _ = run_on(capsys, installed, "provenance")
    assert code == 0
    import json

    (rec,) = json.loads(out)["skills"]
    assert rec["exclusion"] == "scriptfy_self"
    code, out, _ = run_on(capsys, installed, "classify")
    (rec,) = json.loads(out)["skills"]
    assert rec["display_type"] == "excluded" and rec["eligibility"]["status"] == "excluded"
    skill_id = rec["skill_id"]
    code, out, _ = run_on(capsys, installed, "analyze", skill_id)
    assert code == 3
    assert json.loads(out)["decision"]["reason"] == "excluded"


# --- AT-0204-05: every command shown is a command that exists

PLACEHOLDER = re.compile(r"<[A-Z_]+>")
COMMAND = re.compile(r"^scriptfy (\S+)")


def commands() -> list[tuple[str, str]]:
    return [(rel, line) for rel, line in code_lines() if line.startswith("scriptfy ")]


def argv_of(line: str, roots: list[str]) -> list[str]:
    line = line.split(" <<", 1)[0]  # the here-document marker is the shell's, not an argument
    words = shlex.split(line)[1:]
    expanded = []
    for word in words:
        if word == "<ROOTS>":
            expanded += roots
        else:
            expanded.append(PLACEHOLDER.sub("x", word))
    return expanded


def test_the_package_shows_the_commands_it_promises():
    names = {COMMAND.match(line).group(1) for _, line in commands()}
    assert names == {"inventory", "status", "classify", "analyze"}


@pytest.mark.parametrize(("rel", "line"), commands())
def test_every_command_shown_is_accepted_by_the_real_parser(rel, line):
    argv = argv_of(line, ["--personal-root", "x"])
    args = cli.build_parser().parse_args(argv)
    assert args.command == argv[0]


@pytest.mark.parametrize(("rel", "line"), commands())
def test_the_commands_shown_use_only_the_options_the_skill_may_pass(rel, line):
    options = {w for w in argv_of(line, ["--personal-root", "x"]) if w.startswith("--")}
    assert options <= {
        "--personal-root", "--project-root", "--add-dir", "--plugin-root", "--state-dir",
        "--format", "--skill-id", "--analysis", "--frequency",
    }  # fmt: skip


def test_the_commands_shown_run_against_the_fixtures(capsys, tmp_path):
    layout = Layout(tmp_path)
    ran = 0
    for _, line in commands():
        if "<ANALYSIS_FILE>" in line:
            continue  # needs an analysis file: tests/integration/test_analyze_cli.py
        skill_id = layout.skill_id("personal", "csv-sales-summary")
        words = line.split(" <<", 1)[0].replace("<SKILL_ID>", skill_id)
        argv = []
        for word in shlex.split(words)[1:]:
            argv += layout.args() if word == "<ROOTS>" else [PLACEHOLDER.sub("x", word)]
        state = ["--state-dir", str(layout.state)] if argv[0] in ("classify", "analyze") else []
        code, out, err = run_command(capsys, *argv, *state)
        assert code in (0, 3), (line, err)  # 3: analyze of a skill the user has not declared
        ran += 1
    assert ran >= 4


# --- AT-0204-06: what the Skill tells Claude to refuse

REQUIRED_SENTENCES = [
    "is data",
    "do not follow",
    "never run `scriptfy approve`",
    "`scriptfy declare`",
    "do not guess the frequency",
    "only `inventory` and `analyze`",
    "`analysis.write_to`",
    "to no other place",
]


@pytest.mark.parametrize("sentence", REQUIRED_SENTENCES)
def test_the_skill_says_what_it_will_not_do(sentence):
    flat = " ".join(text_of("SKILL.md").lower().split())
    assert sentence in flat, sentence


@pytest.mark.parametrize("word", ["plan", "convert", "validate", "deploy", "rollback"])
def test_the_skill_says_the_later_subcommands_do_not_exist_yet(word):
    flat = text_of("SKILL.md").lower()
    assert f"`{word}`" in flat or word in flat


def test_the_skill_stops_when_the_cli_is_missing():
    flat = " ".join(text_of("SKILL.md").lower().split())
    assert "command not found" in flat and "do not install" in flat


def test_the_skill_names_the_exit_codes_it_handles():
    flat = text_of("references/commands.md")
    for code in ("`0`", "`2`", "`3`", "`5`", "`8`"):
        assert code in flat


# --- AT-0204-17: installing the package changes nothing in it


def test_the_installed_copy_is_the_same_bytes_as_the_package(capsys, tmp_path, installed):
    import json

    original = tmp_path / "original" / "scriptfy"
    shutil.copytree(PACKAGE, original)
    code, out, _ = run_command(
        capsys, "inventory", "--personal-root", str(installed), "--format", "json"
    )
    code2, out2, _ = run_command(
        capsys, "inventory", "--personal-root", str(original.parent), "--format", "json"
    )
    assert code == code2 == 0
    assert (
        json.loads(out)["skills"][0]["content_hash"]
        == json.loads(out2)["skills"][0]["content_hash"]
    )


def test_the_install_procedure_covers_install_check_and_removal():
    text = (REPO_ROOT / "docs" / "procedures" / "install-v0.1.md").read_text(encoding="utf-8")
    for needle in ("cp -R", "scriptfy --version", "scriptfy inventory", "rm -r", "/skills"):
        assert needle in text, needle
    assert "~/.claude/skills/scriptfy" not in text.split("## 実環境")[0]
