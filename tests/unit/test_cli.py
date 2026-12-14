"""Acceptance tests AT-0002-01..05 and AT-0002-08 for the minimal CLI."""

import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from scriptfy import cli


def run_main(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    """Call cli.main with args and return (exit code, stdout, stderr)."""
    try:
        code = cli.main(list(args))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    out, err = capsys.readouterr()
    return code, out, err


def test_help_exits_zero_and_shows_usage(capsys):
    code, out, _ = run_main(capsys, "--help")
    assert code == 0
    assert "usage: scriptfy" in out


def test_version_prints_installed_package_version(capsys):
    code, out, _ = run_main(capsys, "--version")
    assert code == 0
    assert out == f"scriptfy {version('scriptfy')}\n"


def test_no_arguments_is_an_input_error_not_success(capsys):
    code, out, err = run_main(capsys)
    assert code == 2
    assert out == ""
    assert "usage: scriptfy" in err


@pytest.mark.parametrize("command", ["inventory", "analyze", "deploy"])
def test_unimplemented_subcommand_is_rejected(capsys, command):
    code, out, err = run_main(capsys, command)
    assert code == 2
    assert out == ""
    assert err != ""


def test_arguments_without_a_command_are_an_input_error(capsys):
    code, out, err = run_main(capsys, "--")
    assert code == 2
    assert out == ""
    assert "usage: scriptfy" in err


def test_python_dash_m_matches_version_output():
    result = subprocess.run(
        [sys.executable, "-m", "scriptfy", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == f"scriptfy {version('scriptfy')}\n"


def test_tests_run_with_isolated_home(isolated_home):
    assert Path(os.environ["HOME"]) == isolated_home
    assert Path(os.environ["XDG_STATE_HOME"]).is_relative_to(isolated_home)
    assert Path.home() == isolated_home
