"""Command-line entry point for Scriptfy.

Implemented: ``--help``, ``--version`` (STEP 00-02), ``inventory`` for explicitly
given roots (STEP 01-01 to 01-03) and ``status``, its summary (STEP 01-04), each as a
readable table (the default) or JSON (docs/specs/inventory.md). A report over 16 KiB
is saved with ``inventory --output FILE`` and only a summary is printed.
``provenance`` shows where each skill came from, and ``declare`` records, at a terminal,
what the user states about one skill (STEP 02-01, docs/specs/provenance.md).
``rights`` shows what each skill's license allows and what the gate says, ``approve`` records,
at a terminal, the user's approval of one operation, and ``authorize`` asks the gate
(STEP 02-02, docs/specs/rights.md). There is no option that answers for the user.
``classify`` takes the analyses Claude made of skills (STEP 02-03, docs/specs/classification.md)
and derives type A/B/C, D (held), scores and the conversion ranking. It is read-only.
``analyze`` asks the gate whether one skill may be analyzed and, if so, hands Claude the request
(STEP 02-04, docs/specs/skill-interface.md); it reads no skill text and calls no AI. The Skill
``skill/scriptfy`` makes these commands usable from Claude Code.
``plan`` checks, freezes and verifies a conversion plan (STEP 03-01, docs/specs/plan.md).
``convert`` makes the staging folder for a candidate, checks the candidate Claude wrote there
and seals it (STEP 03-02, docs/specs/candidate.md). A candidate is only read, never run.
Any other command is rejected with exit code 2, and output larger than 16 KiB stops
with exit code 8, so that nothing unimplemented or cut short is reported as a success.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from scriptfy import (
    analysis,
    analyze,
    approvals,
    approve,
    benchmark,
    benchmark_ledger,
    casecheck,
    classification,
    declarations,
    declare,
    deploy_gate,
    deploy_ledger,
    deployer,
    deployment,
    hostpython,
    inventory,
    isolated_run,
    plan,
    policy,
    provenance,
    reporting,
    runner,
    staging,
    validation,
    validation_ledger,
)

EXIT_OK = 0
EXIT_INPUT_ERROR = 2
EXIT_REFUSED = 3
EXIT_FAILED = 4
EXIT_STORE = 5
EXIT_CHANGED = 6
EXIT_RUN_FAILED = 7  # a run could not be made (not the candidate's fault)
EXIT_UNSUPPORTED = 8
STDOUT_LIMIT_BYTES = 16 * 1024  # design N05, ADR 0002 §6

ROOT_MESSAGES = reporting.ROOT_MESSAGES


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
    roots = argparse.ArgumentParser(add_help=False)
    roots.add_argument(
        "--personal-root",
        metavar="DIR",
        help="a personal skills folder, for example ~/.claude/skills",
    )
    roots.add_argument(
        "--project-root",
        metavar="DIR",
        help="a project folder; its .claude/skills folder is scanned",
    )
    roots.add_argument(
        "--add-dir",
        metavar="DIR",
        action="append",
        default=[],
        help="a folder added to Claude Code with --add-dir; its .claude/skills is scanned "
        "(repeatable, in the order Claude Code was given them)",
    )
    roots.add_argument(
        "--plugin-root",
        metavar="DIR",
        action="append",
        default=[],
        help="a plugin folder; its skills folder is scanned (repeatable)",
    )
    roots.add_argument(
        "--format",
        choices=["table", "json"],
        default="table",
        help="output format (default: table)",
    )
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    inv = commands.add_parser(
        "inventory",
        parents=[roots],
        help="list the skills directly under the folders you name (read-only)",
        description=(
            "List the skills directly under the folders you name. Nothing else is scanned: "
            "your home folder is never searched automatically. Skills are never run or changed."
        ),
    )
    inv.add_argument(
        "--output",
        metavar="FILE",
        help="save the full report to FILE (a new file, always JSON) and print only a summary",
    )
    state = argparse.ArgumentParser(add_help=False)
    state.add_argument(
        "--state-dir",
        metavar="DIR",
        help="where Scriptfy keeps your declarations "
        "(default: $XDG_STATE_HOME/scriptfy or ~/.local/state/scriptfy)",
    )
    prov = commands.add_parser(
        "provenance",
        parents=[roots, state],
        help="show where each skill came from: the evidence and your declarations (read-only)",
        description=(
            "Show the origin of every skill directly under the folders you name: what the "
            "files say (sync manifest, plugin author, license holders), what you declared "
            "with `scriptfy declare`, and what Scriptfy may do next. Nothing is written."
        ),
    )
    prov.add_argument(
        "--skill-id",
        metavar="ID",
        action="append",
        default=[],
        help="only this skill (repeatable); an ID is <ROOT>/<FOLDER> in the table",
    )
    dec = commands.add_parser(
        "declare",
        parents=[roots, state],
        help="state, at a terminal, where one skill came from",
        description=(
            "Record what you state about one skill: self_authored, third_party, or unknown "
            "to withdraw an earlier declaration. It is asked on your terminal and cannot be "
            "piped or scripted. It applies only to the exact content you were shown."
        ),
    )
    dec.add_argument(
        "skill_id", metavar="SKILL_ID", help="<ROOT>/<FOLDER> from `scriptfy provenance`"
    )
    dec.add_argument(
        "--as",
        dest="origin",
        required=True,
        choices=provenance.DECLARABLE,
        help="what you declare",
    )
    rts = commands.add_parser(
        "rights",
        parents=[roots, state],
        help="show what each skill's license allows, and what the gate says (read-only)",
        description=(
            "Show, for every skill directly under the folders you name, what its license files "
            "allow (analysis, modification, redistribution, commercial use), whether it needs "
            "your approval, and what the gate would say now. Unknown is never allowed. "
            "Nothing is written."
        ),
    )
    rts.add_argument(
        "--skill-id",
        metavar="ID",
        action="append",
        default=[],
        help="only this skill (repeatable); an ID is <ROOT>/<FOLDER> in the table",
    )
    cls = commands.add_parser(
        "classify",
        parents=[roots, state],
        help="type A/B/C or D, score and conversion ranking of skills (read-only)",
        description=(
            "Show, for every skill directly under the folders you name, whether it can be "
            "considered for conversion (rights and safety first) and, for the skills you give "
            "an analysis of (--analysis), its type A/B/C, its score and its rank. The analysis "
            "is a JSON document that Claude made; Scriptfy checks it and decides nothing from "
            "its words. Nothing is written and nothing is converted."
        ),
    )
    cls.add_argument(
        "--skill-id", metavar="ID", action="append", default=[], help="only this skill (repeatable)"
    )
    cls.add_argument(
        "--analysis",
        metavar="FILE",
        action="append",
        default=[],
        help="an analysis document, or - for standard input (once); repeatable, and several "
        "for one skill are compared",
    )
    cls.add_argument(
        "--frequency",
        metavar="ID=WORD",
        action="append",
        default=[],
        help="how often you use a skill: daily, weekly, monthly, quarterly, yearly, rarely or "
        "unknown (the default; it is never guessed)",
    )
    ana = commands.add_parser(
        "analyze",
        parents=[roots, state],
        help="ask the gate if one skill may be analyzed; hand Claude the request",
        description=(
            "Ask the gate whether one skill may be analyzed (rights first, then your approval "
            "where one is needed). If it may, print the request for Claude: the files it may "
            "read and the content hash its analysis must name. Nothing is read or run, and no "
            "AI is called. A one-time approval is used up when the request is handed out."
        ),
    )
    ana.add_argument("skill_id", metavar="SKILL_ID", help="<ROOT>/<FOLDER> from `scriptfy rights`")
    operation = argparse.ArgumentParser(add_help=False)
    operation.add_argument(
        "skill_id", metavar="SKILL_ID", help="<ROOT>/<FOLDER> from `scriptfy rights`"
    )
    operation.add_argument(
        "--operation",
        required=True,
        choices=approvals.OPERATIONS,
        help="what is to be done with the skill",
    )
    app = commands.add_parser(
        "approve",
        parents=[roots, state, operation],
        help="approve, at a terminal, one operation on one skill (once)",
        description=(
            "Approve one operation on the exact content of one skill, once and for a limited "
            "time. It is asked on your terminal and cannot be piped or scripted. What the "
            "license forbids, or does not say, cannot be approved."
        ),
    )
    app.add_argument(
        "--plan",
        metavar="PLAN",
        help="with --operation plan, convert, validate or deploy: the plan.json this approval is "
        "for "
        "(it is tied to its hash)",
    )
    app.add_argument(
        "--candidate-hash",
        metavar="HASH",
        help="with --operation validate or deploy: the sha256:<hex> that `convert seal` "
        "printed; the "
        "approval holds only for a candidate with exactly this hash",
    )
    app.add_argument(
        "--target-root",
        metavar="DIR",
        help="with --operation deploy: the test skill folder the candidate is to be put in; "
        "the approval holds only for this folder",
    )
    app.add_argument(
        "--alias",
        metavar="NAME",
        help="with --operation rollback: which applied name, if more than one is applied",
    )
    app.add_argument(
        "--expires-in",
        metavar="MINUTES",
        type=int,
        default=int(approvals.DEFAULT_TTL.total_seconds() // 60),
        help="how long the approval lasts, 1 to 1440 (default: 60)",
    )
    auth = commands.add_parser(
        "authorize",
        parents=[roots, state, operation],
        help="ask the gate whether an operation may go ahead (exit 0 yes, 3 no)",
        description=(
            "Ask the gate about one operation on one skill. It only answers: it never creates "
            "an approval. With --consume it uses up the one-time approval that allowed it."
        ),
    )
    auth.add_argument("--plan-hash", metavar="HASH", help="sha256:<hex> of the plan, if any")
    auth.add_argument(
        "--candidate-hash", metavar="HASH", help="sha256:<hex> of the candidate, if any"
    )
    auth.add_argument(
        "--consume",
        action="store_true",
        help="use up the one-time approval that allowed this (only when it is allowed)",
    )
    pln = commands.add_parser(
        "plan",
        help="check, freeze and verify a conversion plan (nothing is generated)",
        description=(
            "A conversion plan says what a converted skill must do before any code exists. "
            "`check` reads it and the case files and shows the requirement-to-test table; "
            "`freeze` (with your approval of this exact plan) fixes the plan and the hash of "
            "every case file; `verify` checks that nothing frozen has changed."
        ),
    )
    plan_commands = pln.add_subparsers(dest="plan_command", metavar="ACTION", required=True)
    cases = argparse.ArgumentParser(add_help=False)
    cases.add_argument(
        "--cases-root",
        metavar="DIR",
        required=True,
        help="the folder with cases.json and the case files the plan names",
    )
    shown = argparse.ArgumentParser(add_help=False)
    shown.add_argument(
        "--format", choices=["table", "json"], default="table", help="output (default: table)"
    )
    plan_check = plan_commands.add_parser(
        "check",
        parents=[cases, shown],
        help="check a plan against the case files (read-only)",
        description="Check the plan's shape, its requirement-to-test table and the case files.",
    )
    plan_check.add_argument("plan", metavar="PLAN", help="the plan.json file")
    plan_freeze = plan_commands.add_parser(
        "freeze",
        parents=[cases, roots, state],
        help="freeze a plan with your approval of it (one time)",
        description=(
            "Freeze the plan and the evaluation criteria. It needs the approval you gave with "
            "`scriptfy approve ... --operation plan --plan PLAN`; that approval is used up."
        ),
    )
    plan_freeze.add_argument("plan", metavar="PLAN", help="the plan.json file")
    plan_verify = plan_commands.add_parser(
        "verify",
        parents=[cases, shown],
        help="check that nothing frozen has changed (read-only)",
        description="Compare a frozen plan with the plan, the evaluation and the case files.",
    )
    plan_verify.add_argument("frozen", metavar="FROZEN", help="a frozen plan file")
    conv = commands.add_parser(
        "convert",
        help="stage, check and seal a candidate skill, and run it only in a container",
        description=(
            "`prepare` (with your approval of the frozen plan) makes an empty staging folder "
            "and tells Claude what to write there; `check` reads the candidate and lists "
            "every problem; `seal` records the candidate's hash once it passes. These only "
            "read the candidate. `env` checks that a container run is possible and isolated; "
            "`run` (with your `validate` approval of the sealed candidate) runs it on the "
            "plan's cases inside a container, never on this computer."
        ),
    )
    conv_commands = conv.add_subparsers(dest="convert_command", metavar="ACTION", required=True)
    target = argparse.ArgumentParser(add_help=False)
    target.add_argument(
        "skill_id", metavar="SKILL_ID", help="<ROOT>/<FOLDER> of the skill the plan is for"
    )
    target.add_argument(
        "--frozen",
        metavar="FILE",
        required=True,
        help="the frozen plan made by `plan freeze`",
    )
    for name, text in (
        ("prepare", "make the staging folder and hand Claude the request (uses the approval)"),
        ("check", "read the candidate in the staging folder and list every problem (read-only)"),
        ("seal", "write the candidate hash into the manifest if the candidate passes"),
    ):
        conv_commands.add_parser(
            name, parents=[target, cases, roots, state], help=text, description=text
        )
    conv_commands.add_parser(
        "env",
        parents=[state, shown],
        help="check that a container run is possible and isolated (exit 0 ready, 5 blocked)",
        description=(
            "Check Docker, the pinned image and, in a real container run the way a candidate "
            "is run, the isolation itself. Needs no approval and runs no candidate. It never "
            "starts Docker; if it is not usable the answer is BLOCKED, never a run on this "
            "computer."
        ),
    )
    conv_commands.add_parser(
        "run",
        parents=[target, cases, roots, state],
        help="run the sealed candidate on the plan's cases in a container (uses `validate`)",
        description=(
            "Run the sealed candidate once on each frozen case, including the independent "
            "ones, only inside a container: no network, read-only input, one output folder, "
            "time/memory/process/output limits. Needs your `validate` approval for this "
            "exact candidate. Exit codes: 0 all cases pass, 3 refused, 4 the candidate is not "
            "ready or failed a case, 5 no isolated environment, 6 something changed, 7 a run "
            "could not be made, 8 not supported."
        ),
    )
    validate = conv_commands.add_parser(
        "validate",
        parents=[target, cases, roots, state],
        help="run the sealed candidate on the plan's cases and judge it against the originals",
        description=(
            "Run the sealed candidate once on each frozen case in a container, like `run`, then "
            "judge it: every case and critical requirement must pass against the frozen expected "
            "results, and the original skill's recorded output (--original-results) is compared "
            "beside it. Needs your `validate` approval for this exact candidate. A pass is "
            "VALIDATED, never READY. After a failure the candidate may be fixed and run again "
            "twice; then the work stops. Exit codes: 0 validated, 3 refused, 4 failed, "
            "incomplete or stopped, 5 no isolated environment, 6 something changed, 7 a run "
            "could not be made, 8 not supported."
        ),
    )
    validate.add_argument(
        "--original-results",
        metavar="FILE",
        help="the original skill's recorded outputs for the cases (docs/specs/validation.md)",
    )
    bench = conv_commands.add_parser(
        "benchmark",
        parents=[target, cases, roots, state],
        help="judge a recorded comparison of the original skill and the candidate",
        description=(
            "Judge the recorded benchmark of the original skill and the validated candidate "
            "(design section 12): fresh sessions, alternating, at least 3 each, failed runs "
            "counted. It reads the results file only: it runs no model, no container and no "
            "candidate, and needs no approval. READY needs equal quality and either 30% fewer "
            "total tokens (median) or no more tokens and 20% less time. Anything that cannot "
            "be verified is PERFORMANCE_UNVERIFIED. Exit codes: 0 READY, 2 bad input, 4 held or "
            "not validated, 6 something changed or the results are for something else, 7 not "
            "verifiable."
        ),
    )
    bench.add_argument(
        "--results",
        required=True,
        metavar="FILE",
        help="the recorded benchmark (docs/specs/benchmark.md)",
    )
    bench.add_argument(
        "--report-dir",
        metavar="DIR",
        help="write comparison.json and comparison.md here (new files, mode 0600)",
    )
    deploy = conv_commands.add_parser(
        "deploy",
        parents=[target, cases, roots, state],
        help="put a READY candidate under its alias in a test skill folder (uses `deploy`)",
        description=(
            "Apply the validated and measured candidate as a new skill under its alias, in a "
            "test skill folder you name (--target-root). It checks that the candidate is the one "
            "that was validated and benchmarked (READY), that the alias follows the rule, that "
            "the original's restrictions are not loosened and that nothing is in the way; "
            "then, with your `deploy` approval of this exact candidate, measurement, alias and "
            "folder, it copies it atomically and records it in the journal. The original skill "
            "is never written. A real `.claude` skills folder is closed in this version. "
            "--preview shows what would happen and writes nothing. Exit codes: 0 done, 2 bad "
            "input, 3 refused, 4 not ready or held, 5 the journal could not be written, 6 "
            "something changed or is in the way, 7 the copy failed (nothing is left behind), "
            "8 a real skill folder."
        ),
    )
    deploy.add_argument(
        "--target-root",
        required=True,
        metavar="DIR",
        help="an existing test skill folder (not a .claude folder) to put the new skill in",
    )
    deploy.add_argument(
        "--preview",
        action="store_true",
        help="show what would be applied; write nothing and use no approval",
    )
    rollback = commands.add_parser(
        "rollback",
        parents=[roots, state],
        help="take an applied skill away, or bring its previous generation back (uses `rollback`)",
        description=(
            "Undo what `convert deploy` put in a test skill folder: the first application is "
            "removed, an update goes back to the previous verified generation (kept in "
            "Scriptfy's state folder). Only the derived folder is touched; the original skill "
            "is never written. If the folder was edited by hand, the differences and the "
            "place the edits will be saved are shown, and nothing is removed without your "
            "`rollback` approval of exactly that state. An application that stopped half-way "
            "is recovered the same way. --preview shows the state and writes nothing. A real "
            "`.claude` skills folder is closed in this version. Exit codes: 0 done, 2 bad "
            "input, 3 refused, 5 the journal could not be written, 6 something changed or is "
            "in the way, 7 a step failed (the folder is put back), 8 a real skill folder."
        ),
    )
    rollback.add_argument(
        "skill_id", metavar="SKILL_ID", help="<ROOT>/<FOLDER> of the original skill"
    )
    rollback.add_argument(
        "--target-root",
        required=True,
        metavar="DIR",
        help="the test skill folder the skill was applied in",
    )
    rollback.add_argument(
        "--alias",
        metavar="NAME",
        help="which applied name, if more than one is applied from this skill in the folder",
    )
    rollback.add_argument(
        "--preview",
        action="store_true",
        help="show the state, the differences and what would be done; write nothing",
    )
    commands.add_parser(
        "status",
        parents=[roots],
        help="scan the folders you name and print only the counts (read-only, saves nothing)",
        description=(
            "Scan the folders you name like inventory does, and print only a summary: "
            "counts by scope and status, same-name conflicts, incomplete skills, warnings "
            "and coverage. Nothing is saved."
        ),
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


def _too_large(command: str, what: str) -> int:
    print(f"scriptfy {command}: {what}", file=sys.stderr)
    return EXIT_UNSUPPORTED


def _fits(text: str) -> bool:
    return len(text.encode("utf-8")) <= STDOUT_LIMIT_BYTES


def _json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False) + "\n"


def _roots(args: argparse.Namespace) -> list[inventory.Root]:
    roots = []
    if args.personal_root is not None:
        roots.append(inventory.personal_root(args.personal_root))
    if args.project_root is not None:
        roots.append(inventory.project_root(args.project_root))
    roots += [inventory.added_root(path) for path in args.add_dir]
    roots += [inventory.plugin_root(path) for path in args.plugin_root]
    if not roots:
        print(
            f"scriptfy {args.command}: error: no root given. Name a folder with --personal-root, "
            "--project-root, --add-dir or --plugin-root; Scriptfy does not search your home "
            "folder by itself.",
            file=sys.stderr,
        )
    return roots


def _state_dir(args: argparse.Namespace) -> Path:
    return Path(args.state_dir) if args.state_dir is not None else declarations.default_state_dir()


def run_provenance(args: argparse.Namespace) -> int:
    """Run ``provenance``: scan the roots, read the declarations, print each skill's origin."""
    roots = _roots(args)
    if not roots:
        return EXIT_INPUT_ERROR
    state_dir = _state_dir(args)
    if inventory.inside_scanned(state_dir, roots):
        print(
            "scriptfy provenance: error: --state-dir is inside a folder that is scanned.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    report = inventory.scan(roots)
    known = {skill["skill_id"] for skill in report["skills"]}
    for skill_id in args.skill_id:
        if skill_id not in known:
            print(
                f"scriptfy provenance: error: no skill {reporting.escape(skill_id)} in the "
                "folders you named (see `scriptfy inventory`).",
                file=sys.stderr,
            )
            return EXIT_INPUT_ERROR
    only = set(args.skill_id) if args.skill_id else None
    result = provenance.assess(report, declarations.read(state_dir), only)
    text = reporting.provenance_table(result) if args.format == "table" else _json(result)
    if not _fits(text):
        return _too_large(
            "provenance",
            f"the report has {len(result['skills'])} entries and is larger than 16 KiB; nothing "
            "was printed. Name fewer folders or select skills with --skill-id.",
        )
    sys.stdout.write(text)
    unscanned = inventory.unscanned_roots(report)
    for root in unscanned:
        print(
            f"scriptfy provenance: error: {root['option']} ({root['root_id']}) "
            f"{ROOT_MESSAGES[root['status']]}; it was not scanned.",
            file=sys.stderr,
        )
    return EXIT_INPUT_ERROR if unscanned else EXIT_OK


def _scan_for(args: argparse.Namespace, command: str):
    """(report, state dir) for the roots named, or (None, exit code) if they cannot be used."""
    roots = _roots(args)
    if not roots:
        return None, EXIT_INPUT_ERROR
    state_dir = _state_dir(args)
    if inventory.inside_scanned(state_dir, roots):
        print(
            f"scriptfy {command}: error: --state-dir is inside a folder that is scanned.",
            file=sys.stderr,
        )
        return None, EXIT_INPUT_ERROR
    report = inventory.scan(roots)
    unscanned = inventory.unscanned_roots(report)
    for root in unscanned:
        print(
            f"scriptfy {command}: error: {root['option']} ({root['root_id']}) "
            f"{ROOT_MESSAGES[root['status']]}; it was not scanned.",
            file=sys.stderr,
        )
    return (report, state_dir) if not unscanned else (None, EXIT_INPUT_ERROR)


def _known_skills(report: dict, skill_ids: list[str], command: str) -> int | None:
    known = {skill["skill_id"] for skill in report["skills"]}
    for skill_id in skill_ids:
        if skill_id not in known:
            print(
                f"scriptfy {command}: error: no skill {reporting.escape(skill_id)} in the "
                "folders you named (see `scriptfy rights`).",
                file=sys.stderr,
            )
            return EXIT_INPUT_ERROR
    return None


def run_rights(args: argparse.Namespace) -> int:
    """Run ``rights``: scan, read both ledgers, print rights and the gate. Writes nothing."""
    report, state_dir = _scan_for(args, "rights")
    if report is None:
        return state_dir
    problem = _known_skills(report, args.skill_id, "rights")
    if problem is not None:
        return problem
    only = set(args.skill_id) if args.skill_id else None
    result = policy.build(
        report, declarations.read(state_dir), approvals.read(state_dir), datetime.now(UTC), only
    )
    result = policy.report(result)
    text = reporting.rights_table(result) if args.format == "table" else _json(result)
    if not _fits(text):
        return _too_large(
            "rights",
            f"the report has {len(result['skills'])} entries and is larger than 16 KiB; nothing "
            "was printed. Name fewer folders or select skills with --skill-id.",
        )
    sys.stdout.write(text)
    return EXIT_OK


CLASSIFY_REASONS = {
    "analysis_stale": "the skill changed after this analysis was made",
    "too_many_analyses": f"at most {classification.MAX_ANALYSES_PER_SKILL} analyses of one skill",
}


def run_classify(args: argparse.Namespace) -> int:
    """Run ``classify``: scan, derive types and ranks from the analyses. Writes nothing."""
    frequencies: dict[str, int | None] = {}
    for text in args.frequency:
        try:
            skill_id, value = classification.parse_frequency(text)
        except ValueError as exc:
            print(f"scriptfy classify: error: --frequency: {exc}", file=sys.stderr)
            return EXIT_INPUT_ERROR
        frequencies[skill_id] = value
    documents = []
    if args.analysis.count("-") > 1:
        print(
            "scriptfy classify: error: --analysis - (standard input) can be given only once.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    for name in args.analysis:
        try:
            documents.append(
                analysis.read_stdin() if name == "-" else analysis.read_file(Path(name))
            )
        except analysis.AnalysisError as exc:
            shown = "<stdin>" if name == "-" else reporting.escape(Path(name).name)
            print(f"scriptfy classify: error: {shown}: {exc}", file=sys.stderr)
            return EXIT_INPUT_ERROR
    report, state_dir = _scan_for(args, "classify")
    if report is None:
        return state_dir
    problem = _known_skills(report, args.skill_id, "classify")
    if problem is not None:
        return problem
    only = set(args.skill_id) if args.skill_id else None
    try:
        result = classification.build(
            report,
            declarations.read(state_dir),
            approvals.read(state_dir),
            datetime.now(UTC),
            documents,
            frequencies,
            only,
        )
    except analysis.AnalysisError as exc:
        print(f"scriptfy classify: error: analysis: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR
    except classification.NotAccepted as exc:
        shown = reporting.escape(exc.skill_id)
        if exc.reason in ("unknown_skill", "not_selected"):
            what = "no such skill" if exc.reason == "unknown_skill" else "not among --skill-id"
            print(f"scriptfy classify: error: {shown}: {what}.", file=sys.stderr)
            return EXIT_INPUT_ERROR
        why = CLASSIFY_REASONS.get(exc.reason) or policy.REFUSALS.get(exc.reason, exc.reason)
        print(
            f"scriptfy classify: refused ({exc.reason}): the analysis of {shown} is not "
            f"accepted: {why}.",
            file=sys.stderr,
        )
        return EXIT_REFUSED
    if args.format == "table":
        text = reporting.classification_table(result)
    else:
        text = _json(classification.compact(result))
    if not _fits(text):
        return _too_large(
            "classify",
            f"the report has {len(result['skills'])} entries and is larger than 16 KiB; nothing "
            "was printed. Name fewer folders or select skills with --skill-id.",
        )
    sys.stdout.write(text)
    return EXIT_OK


def _analyze_text(args: argparse.Namespace, body: dict) -> str:
    """The text printed for ``analyze``: JSON, or the table."""
    document = {"schema_version": body["schema_version"], "tool": _tool(), **body}
    return _json(document) if args.format == "json" else reporting.analyze_table(document)


def _tool() -> dict:
    return {"name": "scriptfy", "version": version("scriptfy")}


def run_analyze(args: argparse.Namespace) -> int:
    """Run ``analyze``: the gate's answer, and the request for Claude if it is a yes."""
    report, state_dir = _scan_for(args, "analyze")
    if report is None:
        return state_dir
    problem = _known_skills(report, [args.skill_id], "analyze")
    if problem is not None:
        return problem
    now = datetime.now(UTC)
    declared, given = declarations.read(state_dir), approvals.read(state_dir)
    (rec,) = policy.build(report, declared, given, now, {args.skill_id})["skills"]
    skill = next(s for s in report["skills"] if s["skill_id"] == args.skill_id)
    decision = policy.authorize(rec, "analyze", given, now)
    if not decision["allowed"]:
        sys.stdout.write(_analyze_text(args, analyze.refusal(args.skill_id, decision)))
        return EXIT_REFUSED
    used = decision["needs_approval"]
    write_to = analyze.document_path(state_dir, args.skill_id)
    text = _analyze_text(
        args, analyze.request(rec, skill, decision, consumed=used, write_to=write_to)
    )
    if not _fits(text):
        return _too_large(
            "analyze",
            "the request is larger than 16 KiB (the skill has too many files); nothing was "
            "printed and no approval was used up.",
        )
    if used:  # the approval is used up only now that the request is known to be printable
        try:
            outcome = policy.consume(state_dir, rec, "analyze", now)
        except approvals.StoreError as exc:
            print(
                f"scriptfy analyze: error: the approval could not be used up ({exc.reason}).",
                file=sys.stderr,
            )
            return EXIT_STORE
        if not outcome["allowed"] or not outcome["consumed"]:
            refused = outcome if not outcome["allowed"] else decision | {"reason": "approval_used"}
            sys.stdout.write(_analyze_text(args, analyze.refusal(args.skill_id, refused)))
            return EXIT_REFUSED
    sys.stdout.write(text)
    return EXIT_OK


def _plan_text(args: argparse.Namespace, body: dict, table) -> str:
    document = {"schema_version": plan.SCHEMA_VERSION, "tool": _tool(), **body}
    return _json(document) if args.format == "json" else table(document)


def _plan_errors(document: dict, cases_root: str) -> tuple[list[dict], list[str]]:
    """(the requirement table, every problem) of a plan that parsed."""
    rows, gaps = plan.traceability(document)
    return rows, gaps + plan.check_files(document, cases_root)


def run_plan_check(args: argparse.Namespace) -> int:
    """Run ``plan check``: read-only; the table, the digest and every problem."""
    body = {"command": "check", "valid": False, "plan_hash": None, "errors": [],
            "requirements": [], "counts": None}  # fmt: skip
    try:
        document = plan.read_file(args.plan)
    except plan.PlanError as exc:
        body["errors"] = [f"{Path(args.plan).name}: {exc}"]
    else:
        rows, errors = _plan_errors(document, args.cases_root)
        body |= {
            "valid": not errors,
            "plan_hash": plan.plan_hash(document),
            "errors": errors,
            "requirements": rows,
            "counts": plan.counts(document),
        }
    text = _plan_text(args, body, reporting.plan_check_table)
    if not _fits(text):
        return _too_large("plan check", "the result is larger than 16 KiB; nothing was printed.")
    sys.stdout.write(text)
    if body["errors"]:
        print(f"scriptfy plan check: error: {body['errors'][0]}", file=sys.stderr)
        return EXIT_INPUT_ERROR
    return EXIT_OK


def _freeze_body(decision: dict, digest: str, *, consumed: bool, **more) -> dict:
    allowed = decision["allowed"]
    return {
        "command": "freeze",
        "decision": {
            "allowed": allowed,
            "reason": decision["reason"],
            "operation": "plan",
            **({} if allowed else {"message": policy.REFUSALS[decision["reason"]]}),
        },
        "plan_hash": digest,
        "approval": {"required": True, "consumed": consumed},
        **more,
    }


def run_plan_freeze(args: argparse.Namespace) -> int:
    """Run ``plan freeze``: the plan, the gate with its hash, then one new file."""
    try:
        document = plan.read_file(args.plan)
    except plan.PlanError as exc:
        print(f"scriptfy plan freeze: error: {Path(args.plan).name}: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR
    _, problems = _plan_errors(document, args.cases_root)
    if problems:
        for problem in problems:
            print(f"scriptfy plan freeze: error: {reporting.escape(problem)}", file=sys.stderr)
        print("scriptfy plan freeze: nothing was frozen and no approval was used.", file=sys.stderr)
        return EXIT_INPUT_ERROR
    report, state_dir = _scan_for(args, "plan freeze")
    if report is None:
        return state_dir
    skill_id = document["source"]["skill_id"]
    problem = _known_skills(report, [skill_id], "plan freeze")
    if problem is not None:
        return problem
    skill = next(s for s in report["skills"] if s["skill_id"] == skill_id)
    if skill["content_hash"] != document["source"]["source_hash"]:
        print(
            "scriptfy plan freeze: error: the skill's content is not the one the plan names; "
            "nothing was frozen and no approval was used.",
            file=sys.stderr,
        )
        return EXIT_CHANGED
    digest = plan.plan_hash(document)
    now = datetime.now(UTC)
    declared, given = declarations.read(state_dir), approvals.read(state_dir)
    (rec,) = policy.build(report, declared, given, now, {skill_id})["skills"]
    decision = policy.authorize(rec, "plan", given, now, plan_hash=digest)
    if not decision["allowed"]:
        sys.stdout.write(
            _plan_text(
                args, _freeze_body(decision, digest, consumed=False), reporting.plan_freeze_table
            )
        )
        return EXIT_REFUSED
    try:
        target = plan.prepare(state_dir, digest)
        record = plan.freeze_record(document, args.cases_root, now, _tool())
    except plan.PlanError as exc:
        print(f"scriptfy plan freeze: error: {exc}; no approval was used.", file=sys.stderr)
        return EXIT_INPUT_ERROR
    body = _freeze_body(
        decision, digest, consumed=True, frozen_file=str(target.absolute()),
        counts=plan.counts(document), evaluation=record["frozen"]["evaluation"],
    )  # fmt: skip
    text = _plan_text(args, body, reporting.plan_freeze_table)
    if not _fits(text):
        return _too_large("plan freeze", "the result is larger than 16 KiB; nothing was frozen.")
    try:  # the approval is used up only now that everything that can fail before it has passed
        outcome = policy.consume(state_dir, rec, "plan", now, plan_hash=digest)
    except approvals.StoreError as exc:
        print(f"scriptfy plan freeze: error: the approval could not be used up ({exc.reason}).",
              file=sys.stderr)  # fmt: skip
        return EXIT_STORE
    if not outcome["allowed"] or not outcome["consumed"]:
        refused = outcome if not outcome["allowed"] else decision | {"reason": "approval_used"}
        sys.stdout.write(
            _plan_text(
                args, _freeze_body(refused, digest, consumed=False), reporting.plan_freeze_table
            )
        )
        return EXIT_REFUSED
    try:
        plan.write_frozen(target, record)
    except plan.PlanError as exc:
        print(f"scriptfy plan freeze: error: {exc}. The approval was used up.", file=sys.stderr)
        return EXIT_INPUT_ERROR
    sys.stdout.write(text)
    return EXIT_OK


def run_plan_verify(args: argparse.Namespace) -> int:
    """Run ``plan verify``: read-only; 0 nothing changed, 6 something changed."""
    try:
        record = plan.read_frozen(args.frozen)
    except plan.PlanError as exc:
        print(f"scriptfy plan verify: error: {Path(args.frozen).name}: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR
    changes = plan.verify(record, args.cases_root, Path(args.frozen).name)
    body = {
        "command": "verify",
        "unchanged": not changes,
        "plan_hash": record["plan_hash"],
        "changes": changes,
    }
    text = _plan_text(args, body, reporting.plan_verify_table)
    if not _fits(text):
        return _too_large("plan verify", "the result is larger than 16 KiB; nothing was printed.")
    sys.stdout.write(text)
    return EXIT_OK if not changes else EXIT_CHANGED


def run_plan(args: argparse.Namespace) -> int:
    if args.plan_command == "check":
        return run_plan_check(args)
    if args.plan_command == "freeze":
        return run_plan_freeze(args)
    return run_plan_verify(args)


HASH_ARGUMENT = re.compile(r"^sha256:[0-9a-f]{64}$")


def run_authorize(args: argparse.Namespace) -> int:
    """Run ``authorize``: the gate's answer for one operation; ``--consume`` uses an approval."""
    for name in ("plan_hash", "candidate_hash"):
        value = getattr(args, name)
        if value is not None and not HASH_ARGUMENT.match(value):
            print(
                f"scriptfy authorize: error: --{name.replace('_', '-')} must be "
                "sha256:<64 hex digits>.",
                file=sys.stderr,
            )
            return EXIT_INPUT_ERROR
    report, state_dir = _scan_for(args, "authorize")
    if report is None:
        return state_dir
    problem = _known_skills(report, [args.skill_id], "authorize")
    if problem is not None:
        return problem
    now = datetime.now(UTC)
    declared, given = declarations.read(state_dir), approvals.read(state_dir)
    (rec,) = policy.build(report, declared, given, now, {args.skill_id})["skills"]
    hashes = {"plan_hash": args.plan_hash, "candidate_hash": args.candidate_hash}
    if args.consume:
        try:
            decision = policy.consume(state_dir, rec, args.operation, now, **hashes)
        except approvals.StoreError as exc:
            print(
                f"scriptfy authorize: error: the approval could not be used up ({exc.reason}).",
                file=sys.stderr,
            )
            return EXIT_STORE
    else:
        decision = policy.authorize(rec, args.operation, given, now, **hashes) | {"consumed": False}
    if args.format == "json":
        sys.stdout.write(_json(decision))
    elif decision["allowed"]:
        print(f"Allowed: {args.operation} on {reporting.escape(args.skill_id)}")
        if decision["consumed"]:
            print("The one-time approval was used up.")
    else:
        print(f"Refused ({decision['reason']}): {policy.REFUSALS[decision['reason']]}")
    return EXIT_OK if decision["allowed"] else EXIT_REFUSED


def run_approve(args: argparse.Namespace) -> int:
    """Run ``approve``: the dialog is in ``scriptfy.approve`` and happens on the terminal."""
    roots = _roots(args)
    if not roots:
        return EXIT_INPUT_ERROR
    return approve.run(
        args.skill_id,
        args.operation,
        args.expires_in,
        roots,
        _state_dir(args),
        args.format == "json",
        plan_path=args.plan,
        candidate_hash=args.candidate_hash,
        target_root=args.target_root,
        alias=args.alias,
    )


def run_declare(args: argparse.Namespace) -> int:
    """Run ``declare``: the dialog is in ``scriptfy.declare`` and happens on the terminal."""
    roots = _roots(args)
    if not roots:
        return EXIT_INPUT_ERROR
    return declare.run(args.skill_id, args.origin, roots, _state_dir(args), args.format == "json")


def run_scan(args: argparse.Namespace) -> int:
    """Run ``inventory`` or ``status``: both scan the same roots and differ in what they print."""
    command = args.command
    roots = _roots(args)
    if not roots:
        return EXIT_INPUT_ERROR
    output = getattr(args, "output", None)
    target = Path(output) if output is not None else None
    if target is not None:
        try:
            _check_output(target, roots)
        except OutputError as exc:
            print(f"scriptfy {command}: error: --output {exc}.", file=sys.stderr)
            return EXIT_INPUT_ERROR

    report = inventory.scan(roots)
    as_table = args.format == "table"
    if command == "status":
        summary = reporting.summary(report, None)
        text = reporting.status_table(summary) if as_table else _json(summary)
        if not _fits(text):
            return _too_large(command, "the summary is larger than 16 KiB; nothing was printed.")
    elif target is not None:
        data = _json(report).encode("utf-8")
        try:
            _save(target, data)
        except OutputError as exc:
            print(f"scriptfy {command}: error: --output {exc}.", file=sys.stderr)
            return EXIT_INPUT_ERROR
        except OSError as exc:
            print(
                f"scriptfy {command}: error: --output could not be saved ({exc.strerror}).",
                file=sys.stderr,
            )
            return EXIT_INPUT_ERROR
        saved = {"saved": True, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        summary = reporting.summary(report, saved)
        text = reporting.status_table(summary, "inventory") if as_table else _json(summary)
        if not _fits(text):
            return _too_large(
                command,
                "the report was saved, but even its summary is larger than 16 KiB; "
                "read the saved file.",
            )
    else:
        text = reporting.inventory_table(report) if as_table else _json(report)
        if not _fits(text):
            return _too_large(
                command,
                f"the report has {len(report['skills'])} entries and is larger than 16 KiB. "
                "Use --output FILE to save it to a file and print a summary, or run "
                "`scriptfy status` for the counts only.",
            )

    sys.stdout.write(text)
    unscanned = inventory.unscanned_roots(report)
    for root in unscanned:
        print(
            f"scriptfy {command}: error: {root['option']} ({root['root_id']}) "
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
    if args.command in ("inventory", "status"):
        return run_scan(args)
    if args.command == "provenance":
        return run_provenance(args)
    if args.command == "declare":
        return run_declare(args)
    if args.command == "rights":
        return run_rights(args)
    if args.command == "classify":
        return run_classify(args)
    if args.command == "analyze":
        return run_analyze(args)
    if args.command == "plan":
        return run_plan(args)
    if args.command == "convert":
        return run_convert(args)
    if args.command == "authorize":
        return run_authorize(args)
    if args.command == "approve":
        return run_approve(args)
    if args.command == "rollback":
        return run_rollback(args)
    # An option was accepted without any command to run.
    parser.print_usage(sys.stderr)
    return EXIT_INPUT_ERROR


# --- convert (STEP 03-02)


def _convert_text(args: argparse.Namespace, body: dict, table) -> str:
    return _plan_text(args, body, table)


def _convert_load(args: argparse.Namespace, command: str, *, allow_stale: bool = False):
    """The frozen plan, the scan and the skill; or the exit code that stops the command.

    Returns ``(record, report, state_dir, skill)``. The frozen plan must be unchanged, the
    skill must be the plan's, and its content must still be the one the plan names. With
    ``allow_stale`` (``deploy`` only) a changed original is not an error here: the command says
    STALE itself, with the steps to take.
    """
    name = f"convert {command}"
    try:
        record = plan.read_frozen(args.frozen)
    except plan.PlanError as exc:
        print(f"scriptfy {name}: error: {Path(args.frozen).name}: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR
    changes = plan.verify(record, args.cases_root, Path(args.frozen).name)
    if changes:
        for change in changes[:10]:
            print(f"scriptfy {name}: error: {reporting.escape(change)}", file=sys.stderr)
        print(f"scriptfy {name}: the frozen plan has changed; nothing was done.", file=sys.stderr)
        return EXIT_CHANGED
    report, state_dir = _scan_for(args, name)
    if report is None:
        return state_dir
    problem = _known_skills(report, [args.skill_id], name)
    if problem is not None:
        return problem
    document = record["plan"]
    if args.skill_id != document["source"]["skill_id"]:
        print(f"scriptfy {name}: error: the frozen plan is for another skill.", file=sys.stderr)
        return EXIT_INPUT_ERROR
    skill = next(s for s in report["skills"] if s["skill_id"] == args.skill_id)
    if skill["content_hash"] != document["source"]["source_hash"] and not allow_stale:
        print(
            f"scriptfy {name}: error: the skill's content is not the one the plan names; "
            "nothing was done.",
            file=sys.stderr,
        )
        return EXIT_CHANGED
    return record, report, state_dir, skill


def _prepare_refusal(args, record: dict, decision: dict) -> dict:
    reason = decision["reason"]
    return {
        "command": "prepare",
        "decision": {
            "allowed": False,
            "reason": reason,
            "operation": "convert",
            "message": policy.REFUSALS[reason],
        },
        "plan_hash": record["plan_hash"],
        "approval": {"required": decision["needs_approval"], "consumed": False},
        "next_steps": staging.next_steps(args.skill_id, "<the plan.json>", reason),
        "instructions": list(staging.REFUSAL_INSTRUCTIONS),
    }


def run_convert_prepare(args: argparse.Namespace, loaded) -> int:
    record, report, state_dir, _ = loaded
    digest = record["plan_hash"]
    now = datetime.now(UTC)
    declared, given = declarations.read(state_dir), approvals.read(state_dir)
    (rec,) = policy.build(report, declared, given, now, {args.skill_id})["skills"]
    decision = policy.authorize(rec, "convert", given, now, plan_hash=digest)
    if not decision["allowed"]:
        body = _prepare_refusal(args, record, decision)
        sys.stdout.write(_convert_text(args, body, reporting.convert_prepare_table))
        return EXIT_REFUSED
    try:
        target = staging.reserve(state_dir, digest, record["plan"]["deploy"]["alias"])
    except staging.StagingError as exc:
        print(f"scriptfy convert prepare: error: {exc}; no approval was used.", file=sys.stderr)
        return EXIT_INPUT_ERROR
    body = {"command": "prepare"} | staging.request(
        record, str(Path(args.frozen).absolute()), str(Path(args.cases_root).absolute()),
        target, decision,
    )  # fmt: skip
    text = _convert_text(args, body, reporting.convert_prepare_table)
    if not _fits(text):
        return _too_large("convert prepare", "the request is larger than 16 KiB; nothing was made.")
    try:  # the approval is used up only now that everything that can fail before it has passed
        outcome = policy.consume(state_dir, rec, "convert", now, plan_hash=digest)
    except approvals.StoreError as exc:
        print(f"scriptfy convert prepare: error: the approval could not be used up "
              f"({exc.reason}).", file=sys.stderr)  # fmt: skip
        return EXIT_STORE
    if not outcome["allowed"] or not outcome["consumed"]:
        refused = outcome if not outcome["allowed"] else decision | {"reason": "approval_used"}
        sys.stdout.write(
            _convert_text(args, _prepare_refusal(args, record, refused),
                          reporting.convert_prepare_table)
        )  # fmt: skip
        return EXIT_REFUSED
    try:
        staging.create(target)
    except staging.StagingError as exc:
        print(f"scriptfy convert prepare: error: {exc}. The approval was used up.",
              file=sys.stderr)  # fmt: skip
        return EXIT_INPUT_ERROR
    sys.stdout.write(text)
    return EXIT_OK


def _fit_report(args: argparse.Namespace, body: dict, table) -> str | None:
    """The text of a check/seal answer, with fewer problems shown until it fits 16 KiB."""
    while True:
        text = _convert_text(args, body, table)
        if _fits(text):
            return text
        if len(body["problems"]) <= 1 and not body["files"]:
            return None
        body["problems"] = body["problems"][: len(body["problems"]) // 2]
        body["files"] = body["files"][: len(body["files"]) // 2]


def _check_body(command: str, record: dict, folder: Path, report: dict) -> dict:
    return {
        "command": command,
        "valid": report["problems_total"] == 0,
        "plan_hash": record["plan_hash"],
        "alias": record["plan"]["deploy"]["alias"],
        "staging_dir": str(folder),
        "problems": report["problems"],
        "problems_total": report["problems_total"],
        "files": report["files"],
        "files_total": report["files_total"],
        "candidate_hash": report["candidate_hash"],
        "sealed": report["sealed"],
        "original_unchanged": True,  # the content hash was compared with the plan's before this
        "executed": False,  # the candidate was only read
        "static": report.get("static"),
        "limits": list(staging.LIMITS),
    }


def run_convert_check(args: argparse.Namespace, loaded, seal: bool) -> int:
    record, _, state_dir, skill = loaded
    command = "seal" if seal else "check"
    folder = staging.staging_dir(state_dir, record["plan_hash"], record["plan"]["deploy"]["alias"])
    if not folder.is_dir() or folder.is_symlink():
        print(
            f"scriptfy convert {command}: error: there is no staging folder for this plan; "
            "run `scriptfy convert prepare` first.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    report = staging.inspect(folder, record, skill["files"] or [])
    body = _check_body(command, record, folder, report)
    changed = False
    if seal:
        body["changed"] = False
        if not report["problems_total"]:
            try:
                staging.seal(folder, record, skill["files"] or [])
            except staging.StagingError as exc:
                print(f"scriptfy convert seal: error: {exc}", file=sys.stderr)
                return EXIT_STORE
            changed = not report["sealed"]
            body |= {"sealed": True, "changed": changed}
        else:
            body["sealed"] = False
    table = reporting.convert_seal_table if seal else reporting.convert_check_table
    text = _fit_report(args, body, table)
    if text is None:
        return _too_large(f"convert {command}", "the answer is larger than 16 KiB.")
    sys.stdout.write(text)
    return EXIT_OK if body["valid"] else EXIT_FAILED


def run_convert_env(args: argparse.Namespace) -> int:
    """``convert env``: is a container run possible and isolated? (read-only, no approval)"""
    state_dir = _state_dir(args)
    env = runner.docker_env()
    runner.cleanup_stale(env)
    found = runner.check_environment(env, state_dir / "runs")
    body = {"command": "env", **found, "limits": list(runner.LIMITS_TEXT)}
    text = _plan_text(args, body, reporting.convert_env_table)
    if not _fits(text):
        return _too_large("convert env", "the answer is larger than 16 KiB.")
    sys.stdout.write(text)
    return EXIT_OK if found["ready"] else EXIT_STORE


def _stop(
    args, record: dict, code: str, message: str, exit_code: int, *, command="run", **more
) -> int:
    body = {
        "command": command,
        "stopped": {"code": code, "message": message},
        "plan_hash": record["plan_hash"],
        "approval": {"consumed": False},
        "executed": False,
        "host_execution": False,
        "next_steps": [],
    } | more
    table = {
        "validate": reporting.convert_validate_table,
        "benchmark": reporting.convert_benchmark_table,
        "deploy": reporting.convert_deploy_table,
    }.get(command, reporting.convert_run_table)
    text = _convert_text(args, body, table)
    if not _fits(text):
        return _too_large(f"convert {command}", "the answer is larger than 16 KiB.")
    sys.stdout.write(text)
    return exit_code


def _validate_steps(args, record: dict, candidate: str, command: str = "run") -> list[str]:
    return [
        "Next, at your own terminal (it cannot be piped or scripted):",
        f"  scriptfy approve {args.skill_id} --operation validate --plan <the plan.json> "
        f"--candidate-hash {candidate}",
        f"then run `convert {command}` again.",
    ]


def _run_report(args, body: dict) -> str | None:
    """The text of a run, with the least useful details dropped until it fits 16 KiB."""
    for drop in (None, "stderr", "failures"):
        if drop == "stderr":
            for case in body["cases"]:
                case["stderr"] = ""
        if drop == "failures":
            for case in body["cases"]:
                case["failures"] = case["failures"][:1]
        text = _convert_text(args, body, reporting.convert_run_table)
        if _fits(text):
            return text
    return None


def _run_context(args: argparse.Namespace, loaded, command: str, ledger_gate=None):  # noqa: PLR0911
    """Every gate of a container run, up to and including the environment check.

    Returns the exit code of a command that was stopped (its answer is already printed), or a
    dict of what the run needs. The approval has not been used yet. ``ledger_gate(candidate)``
    may stop the command before the approval is even looked at (STEP 04-01: a stopped plan).
    """
    record, report, state_dir, skill = loaded
    document, digest = record["plan"], record["plan_hash"]
    reasons = casecheck.unsupported(document)
    if reasons:
        return _stop(
            args, record, "plan_unsupported", "; ".join(reasons[:3]), EXIT_UNSUPPORTED,
            command=command,
        )  # fmt: skip
    folder = staging.staging_dir(state_dir, digest, document["deploy"]["alias"])
    if not folder.is_dir() or folder.is_symlink():
        print(
            f"scriptfy convert {command}: error: there is no staging folder for this plan; "
            "run `scriptfy convert prepare` first.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    inspected = staging.inspect(folder, record, skill["files"] or [])
    if inspected["problems_total"] or not inspected["sealed"]:
        why = (
            f"the candidate has {inspected['problems_total']} problem(s)"
            if inspected["problems_total"]
            else "the candidate is not sealed"
        )
        return _stop(
            args, record, "candidate_not_ready", why, EXIT_FAILED, command=command,
            next_steps=["Run `scriptfy convert check`, fix what it lists, then `convert seal`."],
        )  # fmt: skip
    candidate = inspected["candidate_hash"]
    if ledger_gate is not None:
        stopped = ledger_gate(candidate)
        if stopped is not None:
            return stopped
    now = datetime.now(UTC)
    declared, given = declarations.read(state_dir), approvals.read(state_dir)
    (rec,) = policy.build(report, declared, given, now, {args.skill_id})["skills"]
    decision = policy.authorize(
        rec, "validate", given, now, plan_hash=digest, candidate_hash=candidate
    )
    if not decision["allowed"]:
        return _stop(
            args, record, decision["reason"], policy.REFUSALS[decision["reason"]], EXIT_REFUSED,
            command=command, candidate_hash=candidate,
            next_steps=_validate_steps(args, record, candidate, command)
            if decision["reason"] in _VALIDATE_FIXES
            else [],
        )  # fmt: skip
    try:
        files, manifest = isolated_run.read_candidate(folder, inspected)
        cases = isolated_run.load_cases(record, args.cases_root)
    except isolated_run.CandidateError as exc:
        return _stop(
            args, record, "changed", f"{exc}; nothing was run", EXIT_CHANGED, command=command
        )
    env = runner.docker_env()
    runs = state_dir / "runs"
    runner.cleanup_stale(env)
    found = runner.check_environment(env, runs)
    if not found["ready"]:
        return _stop(
            args, record, "environment_blocked", "; ".join(found["blocked"]), EXIT_STORE,
            command=command, environment=found,
            next_steps=["Run `scriptfy convert env`; Scriptfy never starts Docker for you."],
        )  # fmt: skip
    return {
        "record": record, "document": document, "digest": digest, "state_dir": state_dir,
        "skill": skill, "folder": folder, "inspected": inspected, "candidate": candidate,
        "files": files, "manifest": manifest, "cases": cases, "env": env, "runs": runs,
        "found": found, "rec": rec, "now": now,
    }  # fmt: skip


def _use_approval(args: argparse.Namespace, ctx: dict, command: str) -> int | None:
    """Use up the one-time approval; the exit code of a command that must stop, or ``None``."""
    try:  # used only now: the environment and the candidate are ready
        outcome = policy.consume(
            ctx["state_dir"], ctx["rec"], "validate", ctx["now"],
            plan_hash=ctx["digest"], candidate_hash=ctx["candidate"],
        )  # fmt: skip
    except approvals.StoreError as exc:
        print(
            f"scriptfy convert {command}: error: the approval could not be used up ({exc.reason}).",
            file=sys.stderr,
        )
        return EXIT_STORE
    if not outcome["allowed"] or not outcome["consumed"]:
        reason = outcome["reason"] if not outcome["allowed"] else "approval_used"
        return _stop(
            args, ctx["record"], reason, policy.REFUSALS[reason], EXIT_REFUSED, command=command
        )
    return None


def run_convert_run(args: argparse.Namespace, loaded) -> int:
    ctx = _run_context(args, loaded, "run")
    if isinstance(ctx, int):
        return ctx
    stopped = _use_approval(args, ctx, "run")
    if stopped is not None:
        return stopped
    record, document, cases = ctx["record"], ctx["document"], ctx["cases"]
    results = isolated_run.run_all(
        record, cases, ctx["files"], ctx["manifest"], base_dir=ctx["runs"], env=ctx["env"]
    )
    k02 = isolated_run.summary(results, len(cases))
    body = {
        "command": "run",
        "plan_hash": ctx["digest"],
        "candidate_hash": ctx["candidate"],
        "alias": document["deploy"]["alias"],
        "approval": {"consumed": True},
        "cases": results,
        "k02": k02,
        "passed": k02["result"] == "pass",
        "executed": True,
        "host_execution": False,
        "environment": {"image": runner.IMAGE, "docker": ctx["found"]["docker"]},
        "limits": list(runner.LIMITS_TEXT),
    }
    text = _run_report(args, body)
    if text is None:
        return _too_large("convert run", "the answer is larger than 16 KiB.")
    sys.stdout.write(text)
    if k02["result"] == "pass":
        return EXIT_OK
    return EXIT_RUN_FAILED if k02["result"] == "not_run" else EXIT_FAILED


# --- validate (STEP 04-01)


def _read_original_results(path: str | None) -> bytes | None | int:
    """The bytes of the original skill's recorded results, ``None`` if none was named, or the
    exit code of a path that cannot be read (nothing has been done by then)."""
    if path is None:
        return None
    try:
        return plan.read_bytes(path, validation.MAX_ORIGINAL_BYTES)
    except plan.PlanError as exc:
        print(
            f"scriptfy convert validate: error: --original-results: {Path(path).name}: {exc}",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR


def _after_run(args: argparse.Namespace, ctx: dict) -> dict:
    """What must not have moved during the run, looked at again from the start."""
    record, folder = ctx["record"], ctx["folder"]
    before = plan.evaluation(record["plan"])
    after_evaluation = None
    try:
        again = plan.read_frozen(args.frozen)
        if not plan.verify(again, args.cases_root, Path(args.frozen).name):
            after_evaluation = plan.evaluation(again["plan"])
    except plan.PlanError:
        pass
    after_source, after_candidate, files = None, None, ctx["skill"]["files"] or []
    report, _ = _scan_for(args, "convert validate")
    if report is not None:
        now = next((s for s in report["skills"] if s["skill_id"] == args.skill_id), None)
        if now is not None:
            after_source, files = now["content_hash"], now["files"] or []
    again_candidate = staging.inspect(folder, record, files)
    if again_candidate["sealed"] and not again_candidate["problems_total"]:
        after_candidate = again_candidate["candidate_hash"]
    return {
        "evaluation": [before, after_evaluation],
        "source": [ctx["skill"]["content_hash"], after_source],
        "candidate": [ctx["candidate"], after_candidate],
    }


def _validated_report(args, body: dict) -> str | None:
    """The text of a validation, dropping the least useful details until it fits 16 KiB."""
    for drop in (None, "original_failures", "failures"):
        if drop:
            for row in body["rows"]:
                row[drop] = row[drop][:1] if drop == "failures" else []
        text = _convert_text(args, body, reporting.convert_validate_table)
        if _fits(text):
            return text
    return None


def _validate_next_steps(verdict: str, ledger: dict, original: dict) -> list[str]:
    if verdict == "pass":
        return [
            "The candidate is VALIDATED for this plan. It is not READY: the performance check "
            "(STEP 04-02) comes next, and nothing was applied to any skill."
        ]
    if verdict == "incomplete":
        if not original["usable"]:
            return [
                "Record the original skill's output for each frozen case (see "
                "docs/specs/validation.md), then validate again with --original-results.",
                "The candidate itself was not found wrong; a new `validate` approval is needed.",
            ]
        return ["The run could not be completed; fix the cause and validate again."]
    if ledger["stopped"]:
        return [
            "The work stops here: this plan has failed validation 3 times. Report it to the "
            "user; only a new plan starts again."
        ]
    return [
        f"Fix the candidate (its hash must change), seal it, approve it and validate again; "
        f"{ledger['retries_left']} fix(es) left for this plan."
    ]


def run_convert_validate(args: argparse.Namespace, loaded) -> int:  # noqa: PLR0911, PLR0912
    record, _, state_dir, _ = loaded
    digest = record["plan_hash"]
    raw = _read_original_results(args.original_results)
    if isinstance(raw, int):
        return raw
    store = validation_ledger.read(state_dir)
    if store.status not in declarations.TRUSTED:
        print(
            f"scriptfy convert validate: error: validations.json cannot be trusted "
            f"({store.reason or store.status}); nothing was run and no approval was used. "
            "Validate again once the ledger is restored.",
            file=sys.stderr,
        )
        return EXIT_CHANGED
    standing = validation_ledger.standing(store.records, args.skill_id, digest)

    def ledger_gate(candidate: str) -> int | None:
        reason = validation_ledger.refusal(standing, candidate)
        if reason is None:
            return None
        return _stop(
            args, record, reason, validation_ledger.MESSAGES[reason], EXIT_FAILED,
            command="validate", candidate_hash=candidate,
            ledger={k: standing[k] for k in ("fails", "retries_left", "stopped")},
            next_steps=_validate_next_steps(
                "fail", {"stopped": standing["stopped"], "retries_left": standing["retries_left"]},
                {"usable": True},
            ),
        )  # fmt: skip

    ctx = _run_context(args, loaded, "validate", ledger_gate)
    if isinstance(ctx, int):
        return ctx
    stopped = _use_approval(args, ctx, "validate")
    if stopped is not None:
        return stopped
    document, cases = ctx["document"], ctx["cases"]
    results = isolated_run.run_all(
        record, cases, ctx["files"], ctx["manifest"], base_dir=ctx["runs"], env=ctx["env"],
        keep_result=True,
    )  # fmt: skip
    original = (
        validation.no_original("no original-results file was given (--original-results)")
        if raw is None
        else validation.read_original(raw, record, cases)
    )
    judged = validation.evaluate(
        document, cases, results, original, _after_run(args, ctx),
        ctx["inspected"]["problems_total"],
    )  # fmt: skip
    not_run = any(r["not_run"] for r in results) or len(results) != len(cases)
    verdict = "incomplete" if not_run and not judged["changed"] else judged["verdict"]
    failed = [g["id"] for g in judged["gates"] if not g["passed"]]
    try:
        written = validation_ledger.record(
            state_dir, skill_id=args.skill_id, plan_hash=digest, candidate_hash=ctx["candidate"],
            verdict=verdict, gates_failed=failed, cases_passed=judged["summary"]["cases_passed"],
            cases_total=judged["summary"]["cases_total"], original_hash=original["hash"],
            evaluation_hash=plan.hash_json(plan.evaluation(document)),
        )  # fmt: skip
    except (declarations.StoreError, validation_ledger.Refused, ValueError) as exc:
        print(
            "scriptfy convert validate: error: the result could not be recorded "
            f"({getattr(exc, 'reason', exc)}); it is not a validation.",
            file=sys.stderr,
        )
        return EXIT_STORE
    standing_now = validation_ledger.standing([*store.records, written], args.skill_id, digest)
    ledger = {
        "recorded": True,
        "record_id": written["record_id"],
        **{k: standing_now[k] for k in ("fails", "retries_left", "stopped")},
    }
    state = judged["state"] if verdict == "pass" else None
    body = {
        "command": "validate",
        "plan_hash": digest,
        "candidate_hash": ctx["candidate"],
        "alias": document["deploy"]["alias"],
        "approval": {"consumed": True},
        "verdict": verdict,
        "state": state,
        "changed": judged["changed"],
        "gates": judged["gates"],
        "rows": judged["rows"],
        "requirements": judged["requirements"],
        "summary": judged["summary"],
        "original": {k: original[k] for k in ("usable", "problems", "hash", "meta")},
        "k02": isolated_run.summary(results, len(cases)),
        "ledger": ledger,
        "executed": True,
        "host_execution": False,
        "environment": {"image": runner.IMAGE, "docker": ctx["found"]["docker"]},
        "limits": [t for t in runner.LIMITS_TEXT if "is STEP 04-01" not in t]
        + list(validation.LIMITS_TEXT),
        "next_steps": _validate_next_steps(verdict, ledger, original),
    }
    text = _validated_report(args, body)
    if text is None:
        return _too_large("convert validate", "the answer is larger than 16 KiB.")
    sys.stdout.write(text)
    if verdict == "pass":
        return EXIT_OK
    if judged["changed"]:
        return EXIT_CHANGED
    return EXIT_RUN_FAILED if not_run else EXIT_FAILED


# --- benchmark (STEP 04-02)

_REPORT_FILES = ("comparison.json", "comparison.md")


def _report_target(args: argparse.Namespace) -> tuple[Path | None, int | None]:
    """The folder for the reports, checked now (nothing is written yet), or an exit code."""
    if args.report_dir is None:
        return None, None
    folder = Path(args.report_dir)
    roots = _roots(args)
    try:
        if os.path.lexists(folder):
            if folder.is_symlink() or not folder.is_dir():
                raise OutputError("is not a plain folder")
            for name in _REPORT_FILES:
                _check_output(folder / name, roots)
        else:
            _check_output(folder, roots)
    except OutputError as exc:
        print(f"scriptfy convert benchmark: error: --report-dir {exc}.", file=sys.stderr)
        return None, EXIT_INPUT_ERROR
    return folder, None


def _write_reports(folder: Path, evaluation: dict) -> str | None:
    """Write both reports as new private files; ``None`` if it worked, else why not."""
    try:
        if not folder.is_dir():
            folder.mkdir(mode=0o700)
        _save(folder / _REPORT_FILES[0], benchmark.render_json(evaluation).encode("utf-8"))
        _save(folder / _REPORT_FILES[1], benchmark.render_markdown(evaluation).encode("utf-8"))
    except OutputError as exc:
        return str(exc)
    except OSError as exc:
        return f"could not be written ({exc.strerror})"
    return None


def _untrusted_ledger(name: str, store) -> int | None:
    if store.status in declarations.TRUSTED:
        return None
    print(
        f"scriptfy convert benchmark: error: {name} cannot be trusted "
        f"({store.reason or store.status}); nothing was judged or recorded.",
        file=sys.stderr,
    )
    return EXIT_CHANGED


def run_convert_benchmark(args: argparse.Namespace, loaded) -> int:  # noqa: PLR0911, PLR0912
    record, _, state_dir, skill = loaded
    digest, document = record["plan_hash"], record["plan"]
    try:
        raw = plan.read_bytes(args.results, benchmark.MAX_RESULTS_BYTES)
    except plan.PlanError as exc:
        print(
            f"scriptfy convert benchmark: error: --results: {Path(args.results).name}: {exc}",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    target, bad = _report_target(args)
    if bad is not None:
        return bad
    folder = staging.staging_dir(state_dir, digest, document["deploy"]["alias"])
    if not folder.is_dir() or folder.is_symlink():
        print(
            "scriptfy convert benchmark: error: there is no staging folder for this plan.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    inspected = staging.inspect(folder, record, skill["files"] or [])
    if inspected["problems_total"] or not inspected["sealed"]:
        return _stop(
            args, record, "candidate_not_ready", "the candidate is not sealed or has problems",
            EXIT_FAILED, command="benchmark",
            next_steps=["Run `scriptfy convert check`, then `convert seal`, then validate."],
        )  # fmt: skip
    candidate = inspected["candidate_hash"]
    validations = validation_ledger.read(state_dir)
    benchmarks = benchmark_ledger.read(state_dir)
    for label, store in (("validations.json", validations), ("benchmarks.json", benchmarks)):
        bad = _untrusted_ledger(label, store)
        if bad is not None:
            return bad
    passed = next(
        (
            r
            for r in reversed(validations.records)
            if r["skill_id"] == args.skill_id
            and r["plan_hash"] == digest
            and r["candidate_hash"] == candidate
            and r["verdict"] == "pass"
        ),
        None,
    )
    if passed is None:
        return _stop(
            args, record, "not_validated", benchmark_ledger.MESSAGES["not_validated"],
            EXIT_FAILED, command="benchmark", candidate_hash=candidate,
            next_steps=["Validate this exact candidate first (`scriptfy convert validate`)."],
        )  # fmt: skip
    try:
        cases = isolated_run.load_cases(record, args.cases_root)
    except isolated_run.CandidateError as exc:
        print(f"scriptfy convert benchmark: error: {exc}; nothing was recorded.", file=sys.stderr)
        return EXIT_CHANGED
    expected = {
        "plan_hash": digest,
        "source_hash": document["source"]["source_hash"],
        "candidate_hash": candidate,
    }
    results, problems = benchmark.read_results(
        raw, expected, {c["id"]: c["input_sha256"] for c in cases}
    )
    if results is None:
        for problem in problems:
            print(
                f"scriptfy convert benchmark: error: {reporting.escape(problem)}", file=sys.stderr
            )
        stale = any(p.startswith(benchmark.MISMATCH) for p in problems)
        print("scriptfy convert benchmark: nothing was judged or recorded.", file=sys.stderr)
        return EXIT_CHANGED if stale else EXIT_INPUT_ERROR
    evaluation = benchmark.evaluate(document, cases, results)
    if target is not None:
        why = _write_reports(target, evaluation)
        if why is not None:
            print(f"scriptfy convert benchmark: error: --report-dir {why}.", file=sys.stderr)
            return EXIT_STORE
    criteria = evaluation["criteria"]
    try:
        written = benchmark_ledger.record(
            state_dir, validations.records, skill_id=args.skill_id, plan_hash=digest,
            candidate_hash=candidate, validation_record_id=passed["record_id"],
            verdict=evaluation["verdict"], reasons=evaluation["reasons"],
            results_hash="sha256:" + hashlib.sha256(raw).hexdigest(),
            evaluation_hash=evaluation["evaluation_hash"],
            token_reduction_percent=criteria["tokens"]["percent"],
            time_reduction_percent=criteria["time"]["percent"],
        )  # fmt: skip
    except (declarations.StoreError, benchmark_ledger.Refused, ValueError) as exc:
        print(
            "scriptfy convert benchmark: error: the verdict could not be recorded "
            f"({getattr(exc, 'reason', exc)}); it is not a verdict.",
            file=sys.stderr,
        )
        return EXIT_STORE
    body = (
        {
            "command": "benchmark",
            "alias": document["deploy"]["alias"],
            "approval": {"consumed": False},
            "executed": False,
            "host_execution": False,
            "ledger": {"recorded": True, "record_id": written["record_id"]},
            "reports": list(_REPORT_FILES) if target is not None else [],
            "next_steps": _benchmark_next_steps(evaluation["verdict"]),
        }
        | {k: v for k, v in evaluation.items() if k != "limits"}
        | {"limits": evaluation["limits"]}
    )
    text = _convert_text(args, body, reporting.convert_benchmark_table)
    if not _fits(text):
        return _too_large("convert benchmark", "the answer is larger than 16 KiB.")
    sys.stdout.write(text)
    return {"pass": EXIT_OK, "hold": EXIT_FAILED}.get(evaluation["verdict"], EXIT_RUN_FAILED)


def _benchmark_next_steps(verdict: str) -> list[str]:
    if verdict == "pass":
        return [
            "The candidate is READY: validated and fast enough. Nothing was applied to any "
            "skill; applying it (STEP 04-03) needs your explicit approval."
        ]
    if verdict == "hold":
        return [
            "The candidate is held: it is not applied the usual way. See the reasons; a "
            "changed candidate or a changed threshold is a new plan and a new validation."
        ]
    return [
        "Performance could not be verified (PERFORMANCE_UNVERIFIED): fix what is listed under "
        "Conditions or measure again."
    ]


# --- deploy (STEP 04-03)


def _deploy_steps(args, candidate: str, root_name: str) -> list[str]:
    return [
        "Next, at your own terminal (it cannot be piped or scripted):",
        f"  scriptfy approve {args.skill_id} --operation deploy --plan <the plan.json> "
        f"--candidate-hash {candidate} --target-root <the same folder: {root_name}>",
        "then run `convert deploy` again.",
    ]


_STALE_STEPS = [
    "The original skill changed after this plan was made, so the plan and the candidate are STALE.",
    "Analyse the original again (`scriptfy analyze`), then plan it anew.",
    "Then approve the new plan yourself, and convert, validate and benchmark a new candidate; "
    "only that one can be applied.",
    "What is already applied can still be taken away: `scriptfy rollback --preview`.",
]


def _deploy_stop(args, record: dict, found: dict, stop: dict, **more) -> int:
    if stop["code"] == "stale":
        more = {"state": "STALE", "next_steps": list(_STALE_STEPS)} | more
    return _stop(
        args, record, stop["code"], stop["message"], stop["exit"], command="deploy",
        mode="preview" if args.preview else "apply", **more,
    )  # fmt: skip


def _sweeper(state_dir, resolved):
    """What ``deployer`` runs under its lock to remove the leftovers of ended transactions."""

    def sweep() -> None:
        store = deploy_ledger.read(state_dir)
        if store.status in deployment.TRUSTED:
            deployer.sweep(resolved, deploy_ledger.work_tokens(store.records)[0])

    return sweep


def _finish(state_dir):
    return lambda started, journal_state, **kw: deploy_ledger.finish(
        state_dir, started, journal_state, **kw
    )


def _gate_approval(state_dir, rec, operation: str, now, used: dict, **hashes):
    """The ``gate`` of ``deployer.replace`` and ``recover``: used inside the lock, after the
    state was seen again. ``used["id"]`` says afterwards whether it was used up."""

    def gate() -> str:
        outcome = policy.consume(state_dir, rec, operation, now, **hashes)
        if not outcome["allowed"]:
            raise deployer.GateRefused(outcome["reason"])
        if not outcome["consumed"]:
            raise deployer.GateRefused("approval_used")
        used["id"] = outcome["approval_id"]
        return outcome["approval_id"]

    return gate


def run_convert_deploy(args: argparse.Namespace, loaded) -> int:  # noqa: PLR0911, PLR0912, PLR0915
    record, report, state_dir, skill = loaded
    digest, document = record["plan_hash"], record["plan"]
    alias = document["deploy"]["alias"]
    folder = staging.staging_dir(state_dir, digest, alias)
    if not folder.is_dir() or folder.is_symlink():
        print(
            "scriptfy convert deploy: error: there is no staging folder for this plan; "
            "nothing was applied.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    inspected = staging.inspect(folder, record, skill["files"] or [])
    roots = _roots(args)
    if not roots:
        return EXIT_INPUT_ERROR
    # Ask python3 of this computer for its version only when the candidate declares a minimum.
    probed = hostpython.probe() if inspected["min_python"] is not None else None
    found = deploy_gate.gather(
        state_dir=state_dir, skill_id=args.skill_id, digest=digest, document=document,
        skill=skill, report=report, roots=roots, target_root=args.target_root,
        candidate_hash=inspected["candidate_hash"], inspected=inspected, host_python=probed,
    )  # fmt: skip
    candidate = inspected["candidate_hash"]
    stop = deployment.decide(found["facts"])
    root = {k: found["root"][k] for k in ("root_id", "folder")}
    if stop is not None:
        return _deploy_stop(args, record, found, stop, candidate_hash=candidate)
    try:
        files, _ = isolated_run.read_candidate(folder, inspected)
    except isolated_run.CandidateError as exc:
        return _deploy_stop(
            args, record, found,
            {"code": "candidate_changed", "message": f"{exc}; nothing was applied",
             "exit": EXIT_CHANGED},
        )  # fmt: skip
    try:
        deployer.check_names(files)
    except ValueError:
        return _deploy_stop(args, record, found, deployment.stop_for("candidate_not_ready"))
    live = found["live"] if found["state"]["state"] == "DEPLOYED" else None
    previous = None
    if live is not None:  # an update: the generation in place must be restorable afterwards
        try:
            stored = deployer.read_generation(
                state_dir, live["deployment_id"], expect_hash=live["candidate_hash"],
                verify_tree=deploy_gate.tree_hash,
            )  # fmt: skip
        except deployer.DeployError:
            return _deploy_stop(
                args, record, found, deployment.stop_for("archive_missing"),
                candidate_hash=candidate,
            )  # fmt: skip
        previous = deploy_gate.listing_of(stored)
    records = found["records"]
    view = deployment.preview_body(
        alias=alias, root=root, files=inspected["files"], files_total=inspected["files_total"],
        validation=records["validation"], benchmark=records["benchmark"],
        candidate_hash=candidate, binding=found["binding"], previous=previous,
        replaces=live["generation"] if live is not None else None,
        host_python=found["facts"]["host_python"],
    )  # fmt: skip
    base = {
        "command": "deploy",
        "mode": "preview" if args.preview else "apply",
        "plan_hash": digest,
        "alias": alias,
        "candidate_hash": candidate,
        "change": view["change"],
        "replaces_generation": view["replaces_generation"],
        "approval": {"required": True, "consumed": False, "approval_id": None},
        "executed": False,
        "host_execution": False,
        "original_changed": False,
        "preview": view,
    }
    now = datetime.now(UTC)
    declared, given = declarations.read(state_dir), approvals.read(state_dir)
    (rec,) = policy.build(report, declared, given, now, {args.skill_id})["skills"]
    hashes = {"plan_hash": digest, "candidate_hash": candidate, "binding_hash": found["binding"]}
    decision = policy.authorize(rec, "deploy", given, now, **hashes)
    if args.preview:
        body = base | {
            "next_steps": ["Nothing was written. To apply, approve it yourself, then run again."]
            + (_deploy_steps(args, candidate, root["folder"]) if not decision["allowed"] else []),
        }
        text = _convert_text(args, body, reporting.convert_deploy_table)
        if not _fits(text):
            return _too_large("convert deploy", "the answer is larger than 16 KiB.")
        sys.stdout.write(text)
        return EXIT_OK
    if not decision["allowed"]:
        reason = decision["reason"]
        return _stop(
            args, record, reason, policy.REFUSALS[reason], EXIT_REFUSED, command="deploy",
            mode="apply", candidate_hash=candidate, preview=view,
            next_steps=_deploy_steps(args, candidate, root["folder"])
            if reason in _VALIDATE_FIXES | {"binding_changed"}
            else [],
        )  # fmt: skip
    begin_args = {
        "skill_id": args.skill_id, "plan_hash": digest, "candidate_hash": candidate,
        "benchmark_record_hash": records["benchmark"]["hash"], "binding_hash": found["binding"],
        "alias": alias, "target_root_id": root["root_id"], "source_hash": skill["content_hash"],
    }  # fmt: skip
    resolved = found["root"]["resolved"]

    def archive(started: dict) -> None:
        deployer.store_generation(
            state_dir, started["deployment_id"], files, expect_hash=candidate,
            verify_tree=deploy_gate.tree_hash,
        )  # fmt: skip

    def unarchive(started: dict) -> None:
        deployer.drop_generation(state_dir, started["deployment_id"])

    used: dict = {}
    try:
        if live is not None:
            done = deployer.replace(
                state_dir, resolved, alias, files,
                expected_state=found["observed"]["state_hash"],
                observe=lambda: deployer.observe(
                    resolved, alias, verify_tree=deploy_gate.tree_hash,
                    artifact_hash=live["artifact_hash"],
                ),
                verify_tree=deploy_gate.tree_hash, candidate_hash=candidate,
                gate=_gate_approval(state_dir, rec, "deploy", now, used, **hashes),
                begin=lambda approval_id: deploy_ledger.start(
                    state_dir, approval_id=approval_id, **begin_args
                ),
                end=_finish(state_dir), archive=archive, unarchive=unarchive,
                sweep=_sweeper(state_dir, resolved),
            )  # fmt: skip
        else:
            try:  # used only now: every check has passed, and the write follows at once
                outcome = policy.consume(state_dir, rec, "deploy", now, **hashes)
            except approvals.StoreError as exc:
                print(
                    "scriptfy convert deploy: error: the approval could not be used up "
                    f"({exc.reason}).",
                    file=sys.stderr,
                )
                return EXIT_STORE
            if not outcome["allowed"] or not outcome["consumed"]:
                reason = outcome["reason"] if not outcome["allowed"] else "approval_used"
                return _stop(
                    args, record, reason, policy.REFUSALS[reason], EXIT_REFUSED,
                    command="deploy", mode="apply",
                )  # fmt: skip
            used["id"] = outcome["approval_id"]
            done = deployer.apply(
                state_dir, resolved, alias, files, candidate_hash=candidate,
                verify_tree=deploy_gate.tree_hash,
                begin=lambda: deploy_ledger.start(
                    state_dir, approval_id=used["id"], **begin_args
                ),
                end=_finish(state_dir), archive=archive, unarchive=unarchive,
            )  # fmt: skip
    except deployer.GateRefused as exc:
        reason = exc.reason
        return _stop(
            args, record, reason, policy.REFUSALS[reason], EXIT_REFUSED, command="deploy",
            mode="apply", candidate_hash=candidate,
            next_steps=_deploy_steps(args, candidate, root["folder"])
            if reason in _VALIDATE_FIXES | {"binding_changed"}
            else [],
        )  # fmt: skip
    except deployer.DeployError as exc:
        code = exc.code
        exit_code, message = deployment.STOPS[code]
        consumed = base["approval"] | {"consumed": bool(used), "approval_id": used.get("id")}
        return _stop(
            args, record, code, message, exit_code, command="deploy", mode="apply",
            candidate_hash=candidate, approval=consumed, original_changed=False,
            next_steps=[
                "What was in the target folder is as it was before; nothing was left behind."
                + (" The approval was used up." if used else "")
            ],
        )  # fmt: skip
    except deploy_ledger.Refused:
        stop = deployment.stop_for("interrupted")
        return _stop(
            args, record, stop["code"], stop["message"], stop["exit"], command="deploy",
            mode="apply", candidate_hash=candidate,
            approval=base["approval"] | {"consumed": bool(used), "approval_id": used.get("id")},
        )  # fmt: skip
    except (declarations.StoreError, ValueError, OSError) as exc:
        print(
            f"scriptfy convert deploy: error: the application could not be started or "
            f"recorded ({getattr(exc, 'reason', type(exc).__name__)}); "
            + ("the approval was used up." if used else "no approval was used."),
            file=sys.stderr,
        )
        return EXIT_STORE
    consumed = base["approval"] | {"consumed": True, "approval_id": used["id"]}
    committed = done["deployment"]
    body = base | {
        "approval": consumed,
        "deployment": {
            "deployment_id": committed["deployment_id"],
            "generation": committed["generation"],
            "target": root,
            "artifact_hash": committed["artifact_hash"],
            "journal_state": committed["journal_state"],
        },
        "next_steps": [
            "The candidate is now in the test folder under its alias; the original skill was "
            "not changed. To undo this, run `scriptfy rollback` for this folder (it asks for "
            "your approval)."
        ],
    }
    text = _convert_text(args, body, reporting.convert_deploy_table)
    if not _fits(text):
        return _too_large("convert deploy", "the answer is larger than 16 KiB.")
    sys.stdout.write(text)
    return EXIT_OK


# --- rollback and recovery (STEP 04-04)


def _rollback_body(args, found: dict, mode: str) -> dict:
    root = {k: found["root"][k] for k in ("root_id", "folder")}
    return {
        "command": "rollback",
        "mode": mode,
        "skill_id": args.skill_id,
        "alias": found["alias"],
        "state": found["facts"]["state"],
        "action": found["verb"],
        "generation": found["generation"],
        "previous_generation": found["previous_generation"],
        "target": root,
        "diff": found["diff"],
        "quarantine": found["quarantine"],
        "binding_hash": found["binding"],
        "approval": {"required": True, "consumed": False, "approval_id": None},
        "executed": False,
        "host_execution": False,
        "original_changed": False,
        "next_steps": [],
    }


def _rollback_steps(args, found: dict, *, approved: bool) -> list[str]:
    steps = []
    if found["facts"]["state"]["stale"]:
        steps += [
            "The original skill changed since this generation was made (STALE). It can still "
            "be taken away. To replace it, analyse the original again, plan it anew, approve, "
            "validate and benchmark a new candidate.",
        ]
    if not approved:
        extra = f" --alias {found['alias']}" if args.alias is not None else ""
        steps += [
            "Next, at your own terminal (it cannot be piped or scripted):",
            f"  scriptfy approve {args.skill_id} --operation rollback "
            f"--target-root <the same folder: {found['root']['folder']}>{extra}",
            "then run `rollback` again.",
        ]
    return steps


def _rollback_text(args, body: dict) -> str | None:
    text = _convert_text(args, body, reporting.rollback_table)
    return text if _fits(text) else None


def run_rollback(args: argparse.Namespace) -> int:  # noqa: PLR0911, PLR0912, PLR0915
    roots = _roots(args)
    if not roots:
        return EXIT_INPUT_ERROR
    report, state_dir = _scan_for(args, "rollback")
    if report is None:
        return state_dir
    skill = next((s for s in report["skills"] if s["skill_id"] == args.skill_id), None)
    if skill is None:
        print(
            f"scriptfy rollback: error: no skill {reporting.escape(args.skill_id)} in the "
            "folders you named (see `scriptfy rights`); "
            f"{deployment.STOPS['original_not_found'][1]}.",
            file=sys.stderr,
        )
        return EXIT_INPUT_ERROR
    original = deploy_gate.original_dir(skill, roots)
    found = deploy_gate.gather_rollback(
        state_dir=state_dir, skill_id=args.skill_id, original_hash=skill["content_hash"],
        original_dirs=[str(original)] if original is not None else [],
        scanned_dirs=[str(r.skills_dir) for r in roots], target_root=args.target_root,
        alias=args.alias,
    )  # fmt: skip
    mode = "preview" if args.preview else "apply"
    body = _rollback_body(args, found, mode)
    stop = deployment.decide_rollback(found["facts"])
    if stop is not None:
        body |= {"stopped": {"code": stop["code"], "message": stop["message"]}}
        text = _rollback_text(args, body)
        if text is None:
            return _too_large("rollback", "the answer is larger than 16 KiB.")
        sys.stdout.write(text)
        return stop["exit"]
    now = datetime.now(UTC)
    declared, given = declarations.read(state_dir), approvals.read(state_dir)
    (rec,) = policy.build(report, declared, given, now, {args.skill_id})["skills"]
    hashes = {**found["approval"], "binding_hash": found["binding"]}
    decision = policy.authorize(rec, "rollback", given, now, **hashes)
    if args.preview:
        body["next_steps"] = [
            "Nothing was written and no approval was used.",
            *_rollback_steps(args, found, approved=decision["allowed"]),
        ]
        text = _rollback_text(args, body)
        if text is None:
            return _too_large("rollback", "the answer is larger than 16 KiB.")
        sys.stdout.write(text)
        return EXIT_OK
    if not decision["allowed"]:
        reason = decision["reason"]
        body |= {
            "stopped": {"code": reason, "message": policy.REFUSALS[reason]},
            "next_steps": _rollback_steps(args, found, approved=False)
            if reason in _VALIDATE_FIXES | {"binding_changed"}
            else [],
        }
        text = _rollback_text(args, body)
        if text is None:
            return _too_large("rollback", "the answer is larger than 16 KiB.")
        sys.stdout.write(text)
        return EXIT_REFUSED
    resolved, alias, live = found["root"]["resolved"], found["alias"], found["live"]
    used: dict = {}
    gate = _gate_approval(state_dir, rec, "rollback", now, used, **hashes)
    observe = lambda: deployer.observe(  # noqa: E731
        resolved, alias, verify_tree=deploy_gate.tree_hash,
        artifact_hash=live["artifact_hash"] if live is not None else None,
    )  # fmt: skip
    try:
        if found["kind"] == "recover":

            def restore() -> dict:
                return deployer.read_generation(
                    state_dir, live["deployment_id"], expect_hash=live["candidate_hash"],
                    verify_tree=deploy_gate.tree_hash,
                )  # fmt: skip

            done = deployer.recover(
                state_dir, resolved, alias, started=found["started"],
                expected_state=found["expected_state"], observe=observe, before=found["before"],
                after=found["after"], is_untouched=found["is_untouched"], gate=gate,
                end=_finish(state_dir), verify_tree=deploy_gate.tree_hash, restore=restore,
                sweep=_sweeper(state_dir, resolved),
            )  # fmt: skip
        else:
            kept = found["quarantine"]
            done = deployer.replace(
                state_dir, resolved, alias, found["restore_files"],
                expected_state=found["expected_state"], observe=observe,
                verify_tree=deploy_gate.tree_hash, candidate_hash=found["restore_hash"],
                gate=gate,
                begin=lambda approval_id: deploy_ledger.start_rollback(
                    state_dir, skill_id=args.skill_id, alias=alias,
                    target_root_id=found["root"]["root_id"], binding_hash=found["binding"],
                    approval_id=approval_id,
                ),
                end=_finish(state_dir),
                set_aside=(
                    (lambda: deployer.quarantine_copy(state_dir, kept, Path(resolved) / alias))
                    if kept is not None
                    else None
                ),
                sweep=_sweeper(state_dir, resolved),
            )  # fmt: skip
    except deployer.GateRefused as exc:
        body |= {"stopped": {"code": exc.reason, "message": policy.REFUSALS[exc.reason]}}
        text = _rollback_text(args, body)
        sys.stdout.write(text or "")
        return EXIT_REFUSED
    except deployer.DeployError as exc:
        exit_code, message = deployment.STOPS[exc.code]
        body |= {
            "stopped": {"code": exc.code, "message": message},
            "approval": body["approval"] | {"consumed": bool(used), "approval_id": used.get("id")},
            "next_steps": [
                "What was in the target folder is as it was before; nothing was left behind."
                + (" The approval was used up." if used else "")
            ],
        }
        text = _rollback_text(args, body)
        sys.stdout.write(text or "")
        return exit_code
    except deploy_ledger.Refused as exc:
        code = exc.reason if exc.reason in deployment.STOPS else "interrupted"
        exit_code, message = deployment.STOPS[code]
        body |= {"stopped": {"code": code, "message": message}}
        text = _rollback_text(args, body)
        sys.stdout.write(text or "")
        return exit_code
    except (declarations.StoreError, approvals.StoreError, ValueError, OSError) as exc:
        print(
            f"scriptfy rollback: error: the rollback could not be started or recorded "
            f"({getattr(exc, 'reason', type(exc).__name__)}); "
            + ("the approval was used up." if used else "no approval was used."),
            file=sys.stderr,
        )
        return EXIT_STORE
    closed = done["deployment"]
    body |= {
        "approval": body["approval"] | {"consumed": True, "approval_id": used["id"]},
        "rollback": {
            "deployment_id": closed["deployment_id"],
            "journal_state": closed["journal_state"],
            "generation": closed["generation"],
            "reason": closed["reason"],
            "artifact_hash": closed["artifact_hash"],
        },
        "steps": done.get("steps"),
        "next_steps": [
            "The original skill was not changed. The one-time approval was used up."
            + (
                f" Your edits are kept in Scriptfy's state folder as {found['quarantine']}."
                if found["kind"] != "recover" and found["quarantine"] is not None
                else ""
            )
        ],
    }
    text = _rollback_text(args, body)
    if text is None:
        return _too_large("rollback", "the answer is larger than 16 KiB.")
    sys.stdout.write(text)
    return EXIT_OK


_VALIDATE_FIXES = frozenset(
    {"no_approval", "approval_for_other_operation", "approval_expired", "approval_used",
     "candidate_changed", "plan_changed", "source_changed", "policy_changed"}
)  # fmt: skip


def run_convert(args: argparse.Namespace) -> int:
    if args.convert_command == "env":
        return run_convert_env(args)
    loaded = _convert_load(args, args.convert_command, allow_stale=args.convert_command == "deploy")
    if isinstance(loaded, int):
        return loaded
    if args.convert_command == "prepare":
        return run_convert_prepare(args, loaded)
    if args.convert_command == "run":
        return run_convert_run(args, loaded)
    if args.convert_command == "validate":
        return run_convert_validate(args, loaded)
    if args.convert_command == "benchmark":
        return run_convert_benchmark(args, loaded)
    if args.convert_command == "deploy":
        return run_convert_deploy(args, loaded)
    return run_convert_check(args, loaded, args.convert_command == "seal")
