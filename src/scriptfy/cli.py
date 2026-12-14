"""Command-line entry point for Scriptfy.

Only ``--help`` and ``--version`` exist at this stage (STEP 00-02). Any other
argument, including a planned subcommand such as ``inventory``, is rejected with
exit code 2 so that nothing unimplemented is ever reported as a success.
"""

import argparse
import sys
from collections.abc import Sequence
from importlib.metadata import version

EXIT_INPUT_ERROR = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scriptfy",
        description=(
            "Inventory, analyze and safely convert Agent Skills into validated scripts. "
            "No subcommands are implemented yet."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {version('scriptfy')}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        parser.print_usage(sys.stderr)
        print("scriptfy: error: no command given (try --help)", file=sys.stderr)
        return EXIT_INPUT_ERROR
    parser.parse_args(args)
    # parse_args exits for --help, --version and unknown arguments; reaching
    # this point means an option was accepted without any command to run.
    parser.print_usage(sys.stderr)
    return EXIT_INPUT_ERROR
