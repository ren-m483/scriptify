"""``scriptfy declare``: the user states, at a terminal, where one skill came from (STEP 02-01).

A declaration is accepted only from a person at a terminal. The questions are written to
and the answers read from the controlling terminal (``/dev/tty``), never standard input or
output, so nothing can be piped, redirected or scripted in through those, and a program
without a terminal (such as an agent's shell) is refused before anything is scanned.
This is a check against slips and against a program declaring on the user's behalf, not a
security boundary: a program that can drive a pseudo-terminal can type (design section 7.3).

The user has to type the origin word itself, and a second confirmation when they say a skill
is their own although its files name someone else. After that the skill is scanned again,
and nothing is recorded if it, or the evidence about it, changed in the meantime.

Exit codes: 0 recorded, 2 a wrong request, 3 refused or not confirmed, 5 the store cannot be
used, 6 the skill changed while the user was deciding.
"""

import json
import os
import sys
from pathlib import Path

from scriptfy import declarations, inventory, provenance, reporting

EXIT_OK = 0
EXIT_INPUT_ERROR = 2
EXIT_REFUSED = 3
EXIT_STORE = 5
EXIT_CHANGED = 6

PROMPT_END = " > "  # every question ends like this; nothing else printed contains it
OVERRIDE_PHRASE = "I hold the copyright"
MAX_ANSWER = 200

REFUSALS = {
    "no_content_hash": (
        "this skill could not be read completely, so a declaration cannot be tied to its content"
    ),
    "excluded": (
        "Scriptfy does not convert skills it generated, or itself, so there is nothing to declare"
    ),
    "enterprise_managed": "this skill is managed by an organization; its origin cannot be declared",
    "official_evidence": (
        "the evidence says this skill is official (the sync manifest names its source). "
        "A declaration cannot override that, whether it says self_authored or third_party"
    ),
}


class NoTerminal(Exception):
    """There is no controlling terminal to ask on."""


def open_terminal():
    """Open the controlling terminal. Return (reader, writer). Raise ``NoTerminal``."""
    try:
        fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY | os.O_CLOEXEC)
    except OSError as exc:
        raise NoTerminal from exc
    if not os.isatty(fd):
        os.close(fd)
        raise NoTerminal
    reader = os.fdopen(os.dup(fd), "r", encoding="utf-8", errors="replace")
    writer = os.fdopen(fd, "w", encoding="utf-8", errors="replace")
    return reader, writer


def _error(message: str) -> None:
    print(f"scriptfy declare: {message}", file=sys.stderr)


def _refuse(code: str) -> int:
    _error(f"refused ({code}): {REFUSALS[code]}. Nothing was recorded.")
    return EXIT_REFUSED


def _evidence_lines(evidence: list[dict]) -> list[str]:
    if not evidence:
        return ["(none found in the files)"]
    lines = []
    for item in evidence:
        if item["kind"] == "synced_manifest":
            text = f"synced_manifest: source {item['source']}"
        elif item["kind"] == "plugin_manifest":
            text = f"plugin_manifest: author {item['author']}"
        else:
            holders = ", ".join(item["copyright_holders"]) or "no copyright holder found"
            text = f"license_file {item['file']}: {holders}"
        lines.append(reporting.escape(text))
    return lines


def _describe(record: dict, origin: str, overridden: list[str]) -> list[str]:
    """What the user is shown before being asked. Everything from the files is escaped."""
    detected = record["detected_origin"]
    basis = f" ({', '.join(record['basis'])})" if record["basis"] else ""
    evidence = _evidence_lines(record["evidence"])
    shown = record["source_hash"]
    shown = f"{shown[:19]}..." if shown else "(not readable)"
    lines = [
        "",
        "Scriptfy: declare where a skill came from",
        "",
        f"  skill      {reporting.escape(record['skill_id'])}",
        f"  content    {shown}",
        f"  stored in  {record['storage']['scope']}",
        f"  evidence   {evidence[0]}",
        *[f"             {line}" for line in evidence[1:]],
        f"  detected   {detected}{basis}",
        "",
    ]
    if origin == "unknown":
        lines += [
            "You are withdrawing your declaration for this skill.",
            "Its origin goes back to what the evidence alone says.",
        ]
    else:
        lines += [
            f"You are declaring this skill as: {origin}",
            "",
            "A declaration records what YOU state. It is not proof, and it does not give",
            "Scriptfy any right to analyze or convert the skill. It applies only to this",
            "exact content: if the skill changes, it stops applying.",
        ]
    if overridden:
        lines += [
            "",
            "The files of this skill name someone else (see evidence above).",
            "Declaring it self_authored overrides that evidence. The override is recorded,",
            "and a rights review is still required. Continue only if you hold the copyright.",
        ]
    lines.append("")
    return lines


def _ask(reader, writer, question: str) -> str | None:
    writer.write(question + PROMPT_END)
    writer.flush()
    line = reader.readline(MAX_ANSWER + 2)
    if not line:  # end of input: nobody answered
        return None
    return line.rstrip("\r\n")


def _find(report: dict, skill_id: str) -> dict | None:
    return next((s for s in report["skills"] if s["skill_id"] == skill_id), None)


def _assess_one(report: dict, store: declarations.Store, skill_id: str) -> dict | None:
    result = provenance.assess(report, store)
    return next((r for r in result["skills"] if r["skill_id"] == skill_id), None)


def run(
    skill_id: str,
    origin: str,
    roots: list[inventory.Root],
    state_dir: Path,
    as_json: bool,
) -> int:
    """Ask the user at the terminal and, if they confirm, record the declaration."""
    try:
        reader, writer = open_terminal()
    except NoTerminal:
        _error(
            "refused (no_terminal): a declaration is accepted only from a person at a terminal. "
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
    shown = reporting.escape(skill_id)
    store = declarations.read(state_dir)
    if store.status not in declarations.TRUSTED:
        _error(
            f"error: the declarations store is {store.status} ({store.reason}); "
            "no declaration can be added until it is fixed."
        )
        return EXIT_STORE
    record = _assess_one(report, store, skill_id)
    if record is None:
        _error(f"error: no skill {shown} in the folders you named (see `scriptfy inventory`).")
        return EXIT_INPUT_ERROR
    problem = provenance.check_declaration(record, origin)
    overridden = provenance.overridden_evidence(record, origin)
    needs_override = problem == "third_party_evidence_unconfirmed"
    if problem is not None and not needs_override:
        return _refuse(problem)

    for line in _describe(record, origin, overridden):
        writer.write(line + "\n")
    answer = _ask(reader, writer, f"Type the word {origin} to confirm, or press Enter to cancel")
    if answer != origin:
        _error("not confirmed. Nothing was recorded.")
        return EXIT_REFUSED
    if needs_override:
        answer = _ask(reader, writer, f"To override that evidence, type exactly: {OVERRIDE_PHRASE}")
        if answer != OVERRIDE_PHRASE:
            _error("the override was not confirmed. Nothing was recorded.")
            return EXIT_REFUSED

    # The skill is read again: the answer is for the content that was shown.
    again = inventory.scan(roots)
    store = declarations.read(state_dir)
    record_now = None if inventory.unscanned_roots(again) else _assess_one(again, store, skill_id)
    changed = (
        record_now is None
        or (origin != "unknown" and record_now["source_hash"] != record["source_hash"])
        or provenance.check_declaration(record_now, origin, override_confirmed=needs_override)
        or provenance.overridden_evidence(record_now, origin) != overridden
    )
    if changed:
        _error("the skill or its evidence changed while you were deciding. Nothing was recorded.")
        return EXIT_CHANGED
    fields = {
        "skill_id": skill_id,
        "source_hash": record_now["source_hash"],
        "origin": origin,
        "name": record_now["relative_path"],
        "scope": record_now["storage"]["scope"],
        "evidence_overridden": overridden,
        "method": declarations.METHOD,
    }
    try:
        saved = declarations.append(state_dir, fields)
    except declarations.StoreError as exc:
        _error(f"error: the declaration could not be stored ({exc.reason}). Nothing was recorded.")
        return EXIT_STORE
    if as_json:
        print(json.dumps(saved, ensure_ascii=False))
        return EXIT_OK
    print(f"Declared {origin}: {shown}")
    print(f"Declaration {saved['declaration_id']}, tied to content {saved['source_hash']}")
    if overridden:
        print(f"Overrode evidence: {', '.join(overridden)} (a rights review is still required)")
    return EXIT_OK
