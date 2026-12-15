"""Command-line entry point for Scriptfy.

Implemented: ``--help``, ``--version`` (STEP 00-02) and ``inventory`` with JSON
output for explicitly given roots (STEP 01-01 to 01-03; docs/specs/inventory.md).
A report over 16 KiB is saved with ``--output FILE`` and only a summary is printed.
Any other command is rejected with exit code 2, and output this version cannot
produce stops with exit code 8, so that nothing unimplemented is ever reported
as a success.
"""

import argparse
import hashlib
import json
import os
import sys
import uuid
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from scriptfy import inventory

EXIT_OK = 0
EXIT_INPUT_ERROR = 2
EXIT_UNSUPPORTED = 8
STDOUT_LIMIT_BYTES = 16 * 1024  # design N05, ADR 0002 §6

ROOT_MESSAGES = {
    inventory.NOT_FOUND: "not found",
    inventory.NOT_A_DIRECTORY: "not a directory",
    inventory.UNREADABLE: "cannot be read (permission denied)",
    inventory.SYMLINK: (
        "its skills folder (.claude, .claude/skills or skills) is a symbolic link, "
        "which is not followed"
    ),
}


class OutputError(Exception):
    """The --output file cannot be used. Nothing has been written."""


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
        "--add-dir",
        metavar="DIR",
        action="append",
        default=[],
        help="a folder added to Claude Code with --add-dir; its .claude/skills is scanned "
        "(repeatable, in the order Claude Code was given them)",
    )
    inv.add_argument(
        "--plugin-root",
        metavar="DIR",
        action="append",
        default=[],
        help="a plugin folder; its skills folder is scanned (repeatable)",
    )
    inv.add_argument(
        "--output",
        metavar="FILE",
        help="save the full report to FILE (a new file) and print only a summary",
    )
    inv.add_argument(
        "--format",
        choices=["json"],
        help="output format (required: only json is available in this version)",
    )
    return parser


def _check_output(target: Path, roots: list[inventory.Root]) -> None:
    """Refuse an --output path that exists, has no folder, or lies inside a scanned folder."""
    try:
        os.lstat(target)
    except FileNotFoundError:
        pass
    else:
        raise OutputError("already exists (Scriptfy never overwrites a file)")
    parent = target.parent
    if not parent.is_dir():
        raise OutputError("its folder does not exist")
    real_parent = parent.resolve()
    for folder in inventory.scanned_folders(roots):
        real = folder.resolve()
        if real_parent == real or real in real_parent.parents:
            raise OutputError("is inside a folder that is being scanned")


def _save(target: Path, data: bytes) -> None:
    """Write ``data`` to a new file ``target`` (0600) without ever replacing a file."""
    temporary = target.parent / f".{target.name}.{uuid.uuid4().hex}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(temporary, flags, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view) :]
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(temporary, target)  # fails instead of replacing an existing file
        except FileExistsError as exc:
            raise OutputError("already exists (Scriptfy never overwrites a file)") from exc
    finally:
        temporary.unlink()


def _summary(report: dict, data: bytes) -> dict:
    statuses: dict[str, int] = {}
    for skill in report["skills"]:
        statuses[skill["status"]] = statuses.get(skill["status"], 0) + 1
    return {
        "schema_version": report["schema_version"],
        "scan_id": report["scan_id"],
        "report": {"saved": True, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()},
        "roots": report["roots"],
        "coverage": {
            "status": report["coverage"]["status"],
            "not_scanned_count": len(report["coverage"]["not_scanned"]),
            "scopes_not_checked": report["coverage"]["scopes_not_checked"],
        },
        "counts": {
            "skills": len(report["skills"]),
            "by_status": dict(sorted(statuses.items())),
            "conflicts": len(report["conflicts"]),
            "excluded": len(report["excluded"]),
        },
    }


def run_inventory(args: argparse.Namespace) -> int:
    roots = []
    if args.personal_root is not None:
        roots.append(inventory.personal_root(args.personal_root))
    if args.project_root is not None:
        roots.append(inventory.project_root(args.project_root))
    roots += [inventory.added_root(path) for path in args.add_dir]
    roots += [inventory.plugin_root(path) for path in args.plugin_root]
    if not roots:
        print(
            "scriptfy inventory: error: no root given. Name a folder with --personal-root, "
            "--project-root, --add-dir or --plugin-root; Scriptfy does not search your home "
            "folder by itself.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    if args.format is None:
        print(
            "scriptfy inventory: table output is not supported yet; use --format json.",
            file=sys.stderr,
        )
        return EXIT_UNSUPPORTED
    target = Path(args.output) if args.output is not None else None
    if target is not None:
        try:
            _check_output(target, roots)
        except OutputError as exc:
            print(f"scriptfy inventory: error: --output {exc}.", file=sys.stderr)
            return EXIT_INPUT_ERROR

    report = inventory.scan(roots)
    text = json.dumps(report, ensure_ascii=False) + "\n"
    if target is not None:
        data = text.encode("utf-8")
        try:
            _save(target, data)
        except OutputError as exc:
            print(f"scriptfy inventory: error: --output {exc}.", file=sys.stderr)
            return EXIT_INPUT_ERROR
        except OSError as exc:
            print(
                f"scriptfy inventory: error: --output could not be saved ({exc.strerror}).",
                file=sys.stderr,
            )
            return EXIT_INPUT_ERROR
        text = json.dumps(_summary(report, data), ensure_ascii=False) + "\n"
        if len(text.encode("utf-8")) > STDOUT_LIMIT_BYTES:
            print(
                "scriptfy inventory: the report was saved, but even its summary is larger "
                "than 16 KiB; read the saved file.",
                file=sys.stderr,
            )
            return EXIT_UNSUPPORTED
    elif len(text.encode("utf-8")) > STDOUT_LIMIT_BYTES:
        print(
            f"scriptfy inventory: the report has {len(report['skills'])} entries and is larger "
            "than 16 KiB. Use --output FILE to save it to a file and print a summary.",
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
