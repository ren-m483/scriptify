"""``scriptfy approve``: the user lets one operation go ahead on one skill (STEP 02-02).

An approval is accepted only from a person at a terminal. The warning, the facts and the
question are written to, and the answer read from, the controlling terminal (``/dev/tty``),
never standard input or output, so nothing can be piped, redirected or scripted in through
those, and a program without a terminal (such as an agent's shell) is refused before anything
is scanned. This is a check against slips and against a program approving on the user's
behalf, not a security boundary: a program that can drive a pseudo-terminal can type
(design section 7.3). There is no option, variable or setting that answers for the user.

What cannot be approved is refused before the question: a skill the license forbids to analyze
or change, or whose license is unknown, an organization's skill, one Scriptfy generated, a
skill whose declarations or approvals cannot be trusted (``scriptfy.policy``). Nothing the
user types lifts those.

The user types the operation's own word (``analyze`` or ``plan``) to approve once, or
``exclude`` to leave the skill out. After that the skill is scanned again and nothing is
recorded if it, or the judgement about it, changed in the meantime.

Exit codes: 0 recorded, 2 a wrong request, 3 refused or not confirmed, 5 a ledger cannot be
used, 6 the skill changed while the user was deciding, 8 not available in this version.
"""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scriptfy import approvals, declarations, declare, inventory, policy, reporting, rights

EXIT_OK = 0
EXIT_INPUT_ERROR = 2
EXIT_REFUSED = 3
EXIT_STORE = 5
EXIT_CHANGED = 6
EXIT_UNSUPPORTED = 8

MIN_MINUTES = 1
MAX_MINUTES = int(approvals.MAX_TTL.total_seconds() // 60)
EXCLUDE = "exclude"
PROMPT_END = declare.PROMPT_END


def _error(message: str) -> None:
    print(f"scriptfy approve: {message}", file=sys.stderr)


def _facts(rec: dict, operation: str, minutes: int) -> list[str]:
    """What the user is shown before being asked. Everything from the files is escaped."""
    evidence = declare._evidence_lines(rec["evidence"])  # noqa: SLF001 - one place formats it
    detected = rec["detected_origin"]
    origin = rec["origin"] if rec["origin"] == detected else f"{rec['origin']} (declared)"
    basis = f" ({', '.join(rec['basis'])})" if rec["basis"] else ""
    license_info = rec["license"]
    names = ", ".join(escape(f["file"]) for f in license_info["files"]) or "no license file"
    kinds = ", ".join(license_info["ids"]) or "not recognised"
    restrictions = ", ".join(license_info["restrictions"]) or "none found"
    conditions = license_info["conditions"] or ["none known (the license was not recognised)"]
    items = rec["rights"]["items"]
    shown = rec["source_hash"]
    shown = f"{shown[:19]}..." if shown else "(not readable)"
    lines = [
        f"  skill       {escape(rec['skill_id'])}",
        f"  content     {shown}",
        f"  origin      {origin}{basis}",
        f"  evidence    {evidence[0]}",
        *[f"              {line}" for line in evidence[1:]],
        "  from        what the files name above; no Git remote or download address is read",
        f"  license     {kinds}   files: {names}",
        f"  restricted  {restrictions}",
        f"  conditions  {conditions[0]}",
        *[f"              {line}" for line in conditions[1:]],
        "  rights      " + ", ".join(f"{right} {items[right]}" for right in rights.RIGHTS),
        f"  creates     {policy.PRODUCT[operation]}",
        f"  operation   {operation}, once",
        f"  data        {policy.DATA_HANDLING[operation]}",
        f"  expires     {minutes} minutes after you approve",
    ]
    return lines


escape = reporting.escape


def _describe(rec: dict, operation: str, minutes: int) -> list[str]:
    lines = ["", "Scriptfy: approve one operation on one skill", ""]
    if rec["rights"]["status"] != "confirmed":
        lines += [policy.WARNING, ""]
    lines += _facts(rec, operation, minutes)
    lines += [
        "",
        f"Typing {operation} lets Scriptfy {operation} this exact content once, within the time",
        "above. Typing exclude leaves this skill out until you approve it again. Anything",
        "else cancels. This approval gives no right the license does not give.",
        "",
    ]
    return lines


def _skill_record(result: dict, skill_id: str) -> dict | None:
    return next((r for r in result["skills"] if r["skill_id"] == skill_id), None)


def _view(report: dict, state_dir: Path, skill_id: str, now: datetime):
    """(record, declarations ledger, approvals ledger) for one skill, as of now."""
    declared = declarations.read(state_dir)
    given = approvals.read(state_dir)
    result = policy.build(report, declared, given, now, {skill_id})
    return _skill_record(result, skill_id), declared, given


def run(
    skill_id: str,
    operation: str,
    minutes: int,
    roots: list[inventory.Root],
    state_dir: Path,
    as_json: bool,
) -> int:
    """Ask the user at the terminal and, if they confirm, record the approval."""
    if operation not in approvals.GRANTABLE:
        _error(
            f"{operation} approvals are not available in this version: converting skills "
            "is not implemented yet (STEP 03). Nothing was recorded."
        )
        return EXIT_UNSUPPORTED
    if not MIN_MINUTES <= minutes <= MAX_MINUTES:
        _error(f"error: --expires-in must be from {MIN_MINUTES} to {MAX_MINUTES} minutes.")
        return EXIT_INPUT_ERROR
    try:
        reader, writer = declare.open_terminal()
    except declare.NoTerminal:
        _error(
            "refused (no_terminal): an approval is accepted only from a person at a terminal. "
            "It cannot be piped, redirected or given by a program or an agent. "
            "Nothing was recorded."
        )
        return EXIT_REFUSED
    if inventory.inside_scanned(state_dir, roots):
        _error("error: --state-dir is inside a folder that is scanned; nothing was written.")
        return EXIT_INPUT_ERROR
    report = inventory.scan(roots)
    for root in inventory.unscanned_roots(report):
        _error(f"error: {root['option']} ({root['root_id']}) was not scanned; nothing was done.")
    if inventory.unscanned_roots(report):
        return EXIT_INPUT_ERROR
    shown = escape(skill_id)
    now = datetime.now(UTC)
    rec, _, given = _view(report, state_dir, skill_id, now)
    if rec is None:
        _error(f"error: no skill {shown} in the folders you named (see `scriptfy rights`).")
        return EXIT_INPUT_ERROR
    if given.status not in approvals.TRUSTED:
        _error(
            f"error: the approvals ledger is {given.status} ({given.reason}); no approval can "
            "be added until it is fixed, and none in it is used."
        )
        return EXIT_STORE
    reason = policy.refusal_before_approval(rec, operation)
    if reason is not None:
        _error(f"refused ({reason}): {policy.REFUSALS[reason]}. Nothing was recorded.")
        return EXIT_REFUSED
    if not policy.authorize(rec, operation, given, now)["needs_approval"]:
        _error(f"error: {operation} on {shown} needs no approval; nothing was recorded.")
        return EXIT_INPUT_ERROR

    for line in _describe(rec, operation, minutes):
        writer.write(line + "\n")
    answer = declare._ask(  # noqa: SLF001 - the same single question and answer limit
        reader,
        writer,
        f"Type {operation} to approve once, {EXCLUDE} to leave this skill out, "
        "or press Enter to cancel",
    )
    if answer not in (operation, EXCLUDE):
        _error("not confirmed. Nothing was recorded.")
        return EXIT_REFUSED

    # The skill is read again: the answer is for the content that was shown.
    again = inventory.scan(roots)
    now = datetime.now(UTC)
    rec_now = None
    if not inventory.unscanned_roots(again):
        rec_now, _, _ = _view(again, state_dir, skill_id, now)
    changed = (
        rec_now is None
        or rec_now["source_hash"] != rec["source_hash"]
        or rec_now["basis_hash"] != rec["basis_hash"]
        or policy.refusal_before_approval(rec_now, operation) is not None
    )
    if changed:
        _error("the skill or the judgement about it changed while you were deciding. "
               "Nothing was recorded.")  # fmt: skip
        return EXIT_CHANGED
    try:
        if answer == EXCLUDE:
            saved = approvals.exclude(
                state_dir,
                skill_id=skill_id,
                source_hash=rec_now["source_hash"],
                basis_hash=rec_now["basis_hash"],
                now=now,
            )
        else:
            saved = approvals.grant(
                state_dir,
                skill_id=skill_id,
                operation=operation,
                source_hash=rec_now["source_hash"],
                plan_hash=None,
                candidate_hash=None,
                basis_hash=rec_now["basis_hash"],
                expires_at=now + timedelta(minutes=minutes),
                now=now,
            )
    except approvals.StoreError as exc:
        _error(f"error: the approval could not be stored ({exc.reason}). Nothing was recorded.")
        return EXIT_STORE
    if as_json:
        print(json.dumps(saved, ensure_ascii=False))
        return EXIT_OK
    if answer == EXCLUDE:
        print(f"Left out: {shown}. It stays out until you approve it again.")
    else:
        print(f"Approved {operation} once: {shown}")
        print(f"Approval {saved['record_id']}, valid until {saved['expires_at']}")
    return EXIT_OK
