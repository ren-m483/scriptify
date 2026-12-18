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

``--plan FILE`` (with ``--operation plan``) ties the approval to one conversion plan: the user is
shown a summary of that plan and its hash, and the approval holds only for a plan with that
hash (``scriptfy plan freeze`` asks the gate with it). Without ``--plan`` a ``plan`` approval is
as before, tied to no plan.

``--operation validate`` (STEP 03-04) lets a sealed candidate run in the isolated runner. It needs
``--plan FILE`` and ``--candidate-hash sha256:...``: the approval holds only for that plan and
that exact candidate (the hash ``convert seal`` printed), and is used up by one run.

``--operation deploy`` (STEP 04-03) lets a READY candidate be put under its alias in a test skill
folder. It needs ``--plan``, ``--candidate-hash`` and ``--target-root DIR``: the user is shown the
alias, the folder, the tests and the measurements, and the approval holds only for that candidate,
that plan and that exact benchmark record, alias and folder (the binding hash). It is asked
only if the candidate could be applied now (the gates of ``scriptfy.deployment``).

``--operation rollback`` (STEP 04-04) lets what ``convert deploy`` put in a test skill folder be
taken away, its previous generation be brought back, or an application that stopped half-way be
recovered. It needs ``--target-root DIR`` (and ``--alias`` if more than one name is applied); no
plan or candidate is named, because they come from the journal. The user is shown what would be
removed or restored, the differences if the folder was edited by hand and where those edits will
be saved; the approval holds only for that generation, that exact state of the folder and that
folder (the binding hash), and is asked only if the rollback could be done now.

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

from scriptfy import (
    approvals,
    declarations,
    declare,
    deploy_gate,
    deployment,
    inventory,
    plan,
    policy,
    reporting,
    rights,
)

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


def _plan_lines(document: dict, digest: str) -> list[str]:
    """What is shown of a plan before it is approved. Every text is escaped."""
    view = plan.summary(document)
    none = "none"
    return [
        f"  plan        {digest}",
        f"  requires    {view['requirements']} requirements, {view['critical']} critical",
        f"  tests       {view['cases']} cases to build from, {view['held_out']} held-out cases "
        f"(never shown to the generator), {view['checks']} checks",
        f"  data        {escape(view['data_classification'])}; "
        f"reads: {escape('; '.join(view['allowed_read']) or none)}; "
        f"writes: {escape('; '.join(view['allowed_write']) or none)}",
        f"  network     {escape('; '.join(view['allowed_domains']) or none)}",
        f"  effects     {escape('; '.join(view['side_effects']) or none)}",
        f"  result      a new skill named {escape(view['alias'])}; the original is not changed",
    ]


def _deploy_lines(candidate_hash: str | None, view: dict) -> list[str]:
    tests, measured = view["tests"], view["measurements"]
    return [
        f"  candidate   {candidate_hash}",
        f"  becomes     a new skill named {escape(view['alias'])}; the original is not changed",
        f"  put in      the folder {escape(view['target']['folder'])} "
        f"({view['target']['root_id']})",
        f"  tests       {tests['verdict']} (record {tests['record_id']})",
        f"  measured    {measured['verdict']}: tokens {measured['token_reduction_percent']}% less, "
        f"time {measured['time_reduction_percent']}% less (record {measured['record_id']})",
        (
            f"  files       {view['files_total']} files; they replace generation "
            f"{view['replaces_generation']} in the folder, which is kept so it can be restored"
            if view["change"] == "update"
            else f"  files       {view['files_total']} files, all new; nothing there is changed"
        ),
        "  once there  Claude Code may run its script (`python3 scripts/run.py`) on this computer,",
        "              outside any container, when you use the skill; it adds no permission",
        "              and no hook. This does not allow applying it anywhere else.",
        "  writes      when it runs, its result (for example result.json) goes into the output",
        "              folder it is given; a file of the same name already there is replaced",
        "              without asking, so give it a folder with no file of yours of that name.",
        f"  to undo     {escape(view['restore'])}",
    ]


def _describe(
    rec: dict,
    operation: str,
    minutes: int,
    shown_plan: tuple[dict, str] | None = None,
    candidate_hash: str | None = None,
    deploy_view: dict | None = None,
    rollback_lines: list[str] | None = None,
) -> list[str]:
    lines = ["", "Scriptfy: approve one operation on one skill", ""]
    if rec["rights"]["status"] != "confirmed":
        lines += [policy.WARNING, ""]
    lines += _facts(rec, operation, minutes)
    if shown_plan is not None:
        lines += _plan_lines(*shown_plan)
    if deploy_view is not None:
        lines += _deploy_lines(candidate_hash, deploy_view)
    elif rollback_lines is not None:
        lines += rollback_lines
    elif candidate_hash is not None:
        lines += [
            f"  candidate   {candidate_hash}",
            "  runs        only inside a container: no network, a read-only root, read-only",
            "              input, one empty output folder; none of your files, environment",
            "              or credentials is passed in. It is run once on each of the plan's",
            "              test cases. This does not allow running it anywhere else.",
        ]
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


def _read_plan(path: str, skill_id: str, rec: dict) -> tuple[dict, str] | int:
    """(the plan, its hash), or the exit code if the plan cannot be approved for this skill."""
    try:
        document = plan.read_file(path)
    except plan.PlanError as exc:
        _error(f"error: the plan {escape(str(exc))}. Nothing was recorded.")
        return EXIT_INPUT_ERROR
    gaps = plan.traceability(document)[1]
    if gaps:
        for gap in gaps:
            _error(f"error: the plan has a gap: {escape(gap)}")
        _error("Nothing was recorded.")
        return EXIT_INPUT_ERROR
    named = document["source"]
    if named["skill_id"] != skill_id or named["source_hash"] != rec["source_hash"]:
        _error("error: the plan is not for this skill or this content. Nothing was recorded.")
        return EXIT_INPUT_ERROR
    return document, plan.plan_hash(document)


_DEPLOY_EXIT = {"real_root_closed": EXIT_UNSUPPORTED, "root_invalid": EXIT_INPUT_ERROR}
_DEPLOY_EXIT |= {"alias_invalid": EXIT_INPUT_ERROR, "alias_not_standard": EXIT_INPUT_ERROR}


def _deploy_check(
    skill_id, shown_plan, rec, report, roots, state_dir, target_root, candidate_hash, quiet=False
):
    """``(what to show, binding hash)`` if this candidate could be applied now, else an exit code.

    Nothing is asked about a candidate that would be stopped anyway: the reason is printed.
    """
    document = shown_plan[0]
    skill = next(s for s in report["skills"] if s["skill_id"] == skill_id)
    found = deploy_gate.gather(
        state_dir=state_dir, skill_id=skill_id, digest=shown_plan[1], document=document,
        skill=skill, report=report, roots=roots, target_root=target_root,
        candidate_hash=candidate_hash,
    )  # fmt: skip
    stop = deployment.decide(found["facts"])
    if stop is not None:
        if not quiet:
            _error(f"refused ({stop['code']}): {escape(stop['message'])}. Nothing was recorded.")
        return _DEPLOY_EXIT.get(stop["code"], EXIT_REFUSED)
    records = found["records"]
    root = {k: found["root"][k] for k in ("root_id", "folder")}
    sealed = records["validation"]
    inspected_files = {"files": [], "files_total": 0}
    view = deployment.preview_body(
        alias=document["deploy"]["alias"], root=root, files=inspected_files["files"],
        files_total=_files_total(state_dir, shown_plan, document, rec),
        validation=sealed, benchmark=records["benchmark"], candidate_hash=candidate_hash,
        binding=found["binding"],
        replaces=found["live"]["generation"] if found["state"]["state"] == "DEPLOYED" else None,
    )  # fmt: skip
    return view, found["binding"]


_EDITS_SHOWN = 10


def _rollback_lines(found: dict) -> list[str]:
    """What is shown of a rollback before it is approved. Every text is escaped; no content."""
    state = found["facts"]["state"]
    target = found["root"]
    action = {
        "remove": "the applied folder is removed",
        "restore": f"generation {found['previous_generation']} is put back in its place",
        "close": "the folder is already gone; only the journal is closed",
        "recover": "the half-finished application is undone or finished from what is on disk",
    }[found["verb"]]
    lines = [
        f"  alias       {escape(found['alias'])}",
        f"  folder      {escape(target['folder'])} ({target['root_id']})",
        f"  state       {state['state']}"
        + ("  (STALE: the original changed since it was made)" if state["stale"] else ""),
        f"  generation  {found['generation']}",
        f"  result      {action}; the original skill is not changed",
    ]
    diff = found["diff"]
    if diff:
        lines.append(f"  edits       {diff['total']} difference(s) from what Scriptfy applied")
        lines += [
            f"              {e['change']:<11} {escape(e['path'])}"
            for e in diff["entries"][:_EDITS_SHOWN]
        ]
        if diff["total"] > _EDITS_SHOWN:
            lines.append(f"              ... and {diff['total'] - _EDITS_SHOWN} more")
    if found["quarantine"]:
        lines += [
            f"  saved to    {found['quarantine']} in Scriptfy's state folder, before anything is",
            "              removed; Scriptfy never deletes it",
        ]
    lines += ["  this does not allow removing anything else in the folder."]
    return lines


def _rollback_check(
    skill_id, rec, report, roots, state_dir, target_root, alias, quiet=False
):  # fmt: skip
    """The facts of a rollback that could be done now, or an exit code if it could not."""
    skill = next(s for s in report["skills"] if s["skill_id"] == skill_id)
    original = deploy_gate.original_dir(skill, roots)
    found = deploy_gate.gather_rollback(
        state_dir=state_dir, skill_id=skill_id, original_hash=skill["content_hash"],
        original_dirs=[str(original)] if original is not None else [],
        scanned_dirs=[str(r.skills_dir) for r in roots], target_root=target_root, alias=alias,
    )  # fmt: skip
    stop = deployment.decide_rollback(found["facts"])
    if stop is not None:
        if not quiet:
            _error(f"refused ({stop['code']}): {escape(stop['message'])}. Nothing was recorded.")
        return _DEPLOY_EXIT.get(stop["code"], EXIT_REFUSED)
    return found


def _files_total(state_dir, shown_plan, document, rec) -> int:
    """How many files the candidate has, if its staging folder can be read (else 0)."""
    from scriptfy import staging  # noqa: PLC0415 - only the dialog of a deploy needs it

    folder = staging.staging_dir(state_dir, shown_plan[1], document["deploy"]["alias"])
    try:
        return len([p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()])
    except OSError:
        return 0


def run(
    skill_id: str,
    operation: str,
    minutes: int,
    roots: list[inventory.Root],
    state_dir: Path,
    as_json: bool,
    plan_path: str | None = None,
    candidate_hash: str | None = None,
    target_root: str | None = None,
    alias: str | None = None,
) -> int:
    """Ask the user at the terminal and, if they confirm, record the approval."""
    if plan_path is not None and operation not in ("plan", "convert", "validate", "deploy"):
        _error(
            "error: --plan goes only with --operation plan, convert, validate or deploy; "
            "nothing was recorded."
        )
        return EXIT_INPUT_ERROR
    if candidate_hash is not None and operation not in ("validate", "deploy"):
        _error(
            "error: --candidate-hash goes only with --operation validate or deploy; "
            "nothing was recorded."
        )
        return EXIT_INPUT_ERROR
    if target_root is not None and operation not in ("deploy", "rollback"):
        _error(
            "error: --target-root goes only with --operation deploy or rollback; "
            "nothing was recorded."
        )
        return EXIT_INPUT_ERROR
    if alias is not None and operation != "rollback":
        _error("error: --alias goes only with --operation rollback; nothing was recorded.")
        return EXIT_INPUT_ERROR
    if operation in ("validate", "deploy") and candidate_hash is None:
        _error(f"error: a {operation} approval needs --candidate-hash; nothing was recorded.")
        return EXIT_INPUT_ERROR
    if operation in ("deploy", "rollback") and target_root is None:
        _error(f"error: a {operation} approval needs --target-root; nothing was recorded.")
        return EXIT_INPUT_ERROR
    if candidate_hash is not None and not approvals.HASH.match(candidate_hash):
        _error("error: --candidate-hash must be sha256:<64 hex digits>; nothing was recorded.")
        return EXIT_INPUT_ERROR
    if operation in ("validate", "deploy") and plan_path is None:
        _error(f"error: a {operation} approval needs --plan; nothing was recorded.")
        return EXIT_INPUT_ERROR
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
    shown_plan = None
    if plan_path is not None:
        shown_plan = _read_plan(plan_path, skill_id, rec)
        if isinstance(shown_plan, int):
            return shown_plan

    deploy_view = None
    binding = None
    rollback_found = None
    if operation == "rollback":
        rollback_found = _rollback_check(
            skill_id, rec, report, roots, state_dir, target_root, alias
        )
        if isinstance(rollback_found, int):
            return rollback_found
        binding = rollback_found["binding"]
    if operation == "deploy":
        shown_now = _deploy_check(
            skill_id, shown_plan, rec, report, roots, state_dir, target_root, candidate_hash
        )
        if isinstance(shown_now, int):
            return shown_now
        deploy_view, binding = shown_now

    shown_rollback = _rollback_lines(rollback_found) if rollback_found is not None else None
    for line in _describe(
        rec, operation, minutes, shown_plan, candidate_hash, deploy_view, shown_rollback
    ):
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
    if not changed and shown_plan is not None:
        try:
            changed = plan.plan_hash(plan.read_file(plan_path)) != shown_plan[1]
        except plan.PlanError:
            changed = True
    if not changed and operation == "deploy" and answer != EXCLUDE:
        again_view = _deploy_check(
            skill_id, shown_plan, rec_now, again, roots, state_dir, target_root, candidate_hash,
            quiet=True,
        )  # fmt: skip
        changed = isinstance(again_view, int) or again_view[1] != binding
    if not changed and operation == "rollback" and answer != EXCLUDE:
        again_found = _rollback_check(
            skill_id, rec_now, again, roots, state_dir, target_root, alias, quiet=True
        )
        changed = isinstance(again_found, int) or again_found["binding"] != binding
    if changed:
        _error("the skill, the plan or the judgement about it changed while you were deciding. "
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
                plan_hash=(
                    rollback_found["approval"]["plan_hash"]
                    if rollback_found is not None
                    else (shown_plan[1] if shown_plan is not None else None)
                ),
                candidate_hash=(
                    rollback_found["approval"]["candidate_hash"]
                    if rollback_found is not None
                    else candidate_hash
                ),
                basis_hash=rec_now["basis_hash"],
                expires_at=now + timedelta(minutes=minutes),
                now=now,
                binding_hash=binding,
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
