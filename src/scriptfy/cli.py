"""Command-line entry point for Scriptfy.

Implemented: ``--help``, ``--version`` (STEP 00-02) and ``inventory`` with JSON
output for explicitly given roots (STEP 01-01, 01-02; docs/specs/inventory.md).
Any other command is rejected with exit code 2, and output this version cannot
produce stops with exit code 8, so that nothing unimplemented is ever reported
as a success.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from importlib.metadata import version

from scriptfy import inventory

EXIT_OK = 0
EXIT_INPUT_ERROR = 2
EXIT_UNSUPPORTED = 8
STDOUT_LIMIT_BYTES = 16 * 1024  # design N05, ADR 0002 §6

ROOT_MESSAGES = {
    inventory.NOT_FOUND: "not found",
    inventory.NOT_A_DIRECTORY: "not a directory",
    inventory.UNREADABLE: "cannot be read (permission denied)",
    inventory.SYMLINK: "its .claude or .claude/skills is a symbolic link, which is not followed",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scriptfy",
        description="Inventory, analyze and safely convert Agent Skills into validated scripts.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {version('scriptfy')}",
    )
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    inv = commands.add_parser(
        "inventory",
        help="list the skills directly under the folders you name (read-only)",
        description=(
            "List the skills directly under the folders you name. Nothing else is scanned: "
            "your home folder is never searched automatically. Skills are never run or changed."
        ),
    )
    inv.add_argument(
        "--personal-root",
        metavar="DIR",
        help="a personal skills folder, for example ~/.claude/skills",
    )
    inv.add_argument(
        "--project-root",
        metavar="DIR",
        help="a project folder; its .claude/skills folder is scanned",
    )
    inv.add_argument(
        "--format",
        choices=["json"],
        help="output format (required: only json is available in this version)",
    )
    return parser


def run_inventory(args: argparse.Namespace) -> int:
    roots = []
    if args.personal_root is not None:
        roots.append(inventory.personal_root(args.personal_root))
    if args.project_root is not None:
        roots.append(inventory.project_root(args.project_root))
    if not roots:
        print(
            "scriptfy inventory: error: no root given. Name a folder with --personal-root "
            "or --project-root; Scriptfy does not search your home folder by itself.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    if args.format is None:
        print(
            "scriptfy inventory: table output is not supported yet; use --format json.",
            file=sys.stderr,
        )
        return EXIT_UNSUPPORTED

    report = inventory.scan(roots)
    text = json.dumps(report, ensure_ascii=False) + "\n"
    if len(text.encode("utf-8")) > STDOUT_LIMIT_BYTES:
        print(
            f"scriptfy inventory: the report has {len(report['skills'])} entries and is larger "
            "than 16 KiB. Saving a large report to a file is not supported yet; "
            "name a smaller folder.",
            file=sys.stderr,
        )
        return EXIT_UNSUPPORTED

    sys.stdout.write(text)
    unscanned = inventory.unscanned_roots(report)
    for root in unscanned:
        print(
            f"scriptfy inventory: error: {root['option']} ({root['root_id']}) "
            f"{ROOT_MESSAGES[root['status']]}; it was not scanned.",
            file=sys.stderr,
        )
    return EXIT_INPUT_ERROR if unscanned else EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list:
        parser.print_usage(sys.stderr)
        print("scriptfy: error: no command given (try --help)", file=sys.stderr)
        return EXIT_INPUT_ERROR
    args = parser.parse_args(args_list)  # exits for --help, --version and bad arguments
    if args.command == "inventory":
        return run_inventory(args)
    # An option was accepted without any command to run.
    parser.print_usage(sys.stderr)
    return EXIT_INPUT_ERROR
