"""The judgement of applying, updating and rolling back an alias skill (STEPs 04-03, 04-04). Pure.

This module reads no file, starts nothing and opens nothing: it is given facts (a skill's name,
what the ledgers say, what a folder looks like) and says whether an application may go ahead
and what it would do. The files are read and written by ``scriptfy.cli`` and
``scriptfy.deployer``.

An application puts a ``READY`` candidate (validated, and measured well enough: ADR 0006) under
its alias in a test skill root that the user names. In this version a real skill root is closed
(``real_root_closed``): it needs its own approval in STEP 04-05. Nothing here can force a check
to pass.

STEP 04-04 adds what happens after the first application: ``classify`` says what state the
applied skill is in (clean, edited by hand, gone, left half-done by a crash...), ``decide`` also
judges an update of a clean generation, ``decide_rollback`` judges taking a generation away or
bringing the previous one back, ``plan_recovery`` says what an unfinished transaction leaves on
the disk and what to do about it, and ``listing_diff`` says what changed in a folder.
"""

import hashlib
import json
import re

SCHEMA_VERSION = 1
SUFFIX = "-scriptfy"
MAX_ALIAS = 64
DIGITS = 8
# Reserved by Claude Code (ADR 0001 section 2.4) and by this tool's own skill.
RESERVED = frozenset({"synced", "anthropic-skills", "scriptfy"})
# The frontmatter keys of Claude Code that decide when or how a skill runs, or what it may use
# (ADR 0001 section 2.4). A candidate may carry only ``name`` and ``description``, so a skill
# that has any of these cannot be applied without dropping one of its restrictions.
RESTRICTION_KEYS = (
    "allowed-tools", "disallowed-tools", "disable-model-invocation", "user-invocable", "hooks",
    "paths", "context", "agent", "model", "effort", "shell", "when_to_use", "argument-hint",
    "arguments", "background",
)  # fmt: skip
FILES_SHOWN = 25
TRUSTED = ("ok", "absent")
STATES = (
    "UNTRUSTED", "INTERRUPTED", "UNMANAGED", "EDITED", "MISSING", "DEPLOYED", "NOT_APPLIED",
)  # fmt: skip
BINDING_KINDS = ("rollback", "recover")

EXIT_INPUT = 2
EXIT_REFUSED = 3
EXIT_FAILED = 4
EXIT_STORE = 5
EXIT_CHANGED = 6
EXIT_RUN_FAILED = 7
EXIT_UNSUPPORTED = 8

_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*\Z")
_REAL_ROOT_PARTS = (".claude",)

# code: (exit code, what is said). Every stop of ``decide`` and of the command is here.
STOPS = {
    "candidate_not_ready": (
        EXIT_FAILED, "the candidate is not sealed or has problems; check it and seal it again"
    ),
    "candidate_changed": (
        EXIT_CHANGED,
        "the candidate is not the one that was validated and measured; a changed candidate "
        "needs a new validation and a new benchmark",
    ),
    "ledger_untrusted": (
        EXIT_CHANGED, "a ledger cannot be trusted (changed, not private or unreadable)"
    ),
    "not_validated": (
        EXIT_FAILED,
        "there is no passing validation of this exact candidate; run `scriptfy convert validate`",
    ),
    "not_benchmarked": (
        EXIT_FAILED,
        "this candidate has no benchmark verdict yet; judge a recorded benchmark with "
        "`scriptfy convert benchmark`",
    ),
    "benchmark_hold": (
        EXIT_FAILED,
        "the benchmark verdict is HOLD: the candidate is not applied the usual way",
    ),
    "performance_unverified": (
        EXIT_FAILED,
        "the benchmark could not be verified (PERFORMANCE_UNVERIFIED): the candidate is not "
        "applied the usual way",
    ),
    "restrictions_not_carried": (
        EXIT_FAILED,
        "the original skill sets keys that decide when or how it runs, which a candidate "
        "cannot carry; applying it would loosen them",
    ),
    "alias_invalid": (EXIT_INPUT, "the alias of the plan cannot be used"),
    "alias_not_standard": (EXIT_INPUT, "the alias of the plan is not the one the rule gives"),
    "real_root_closed": (
        EXIT_UNSUPPORTED,
        "a real skill folder is closed in this version: only a test skill folder (a folder "
        "that is not a `.claude` folder) can be named; applying to a real one needs its own "
        "approval in STEP 04-05",
    ),
    "root_invalid": (EXIT_INPUT, "the target folder cannot be used"),
    "conflict": (
        EXIT_CHANGED,
        "something with this name is already in the target folder; Scriptfy never overwrites it",
    ),
    "name_conflict": (
        EXIT_CHANGED, "another skill already has this name; two skills must not share a name"
    ),
    "host_python_too_old": (
        EXIT_REFUSED,
        "the python3 on this computer is older than the candidate says it needs; use a newer "
        "python3 or a candidate that supports this one",
    ),
    "host_python_unknown": (
        EXIT_REFUSED,
        "the version of the python3 on this computer could not be read, so the candidate cannot "
        "be checked against the oldest Python it needs",
    ),
    "interrupted": (
        EXIT_CHANGED,
        "an earlier application or rollback of this skill did not finish (the journal has a "
        "start and no end); run `scriptfy rollback` to recover it",
    ),
    "stale": (
        EXIT_CHANGED,
        "the original skill changed since the plan was made (STALE): analyse it again, approve a "
        "new plan and validate a new candidate; nothing was applied",
    ),
    "edited": (
        EXIT_CHANGED,
        "the applied skill was edited by hand; Scriptfy does not write over edits (see the "
        "differences with `scriptfy rollback --preview`)",
    ),
    "missing": (
        EXIT_CHANGED,
        "the folder of the applied skill is gone from the target; `scriptfy rollback` closes "
        "the record, then it can be applied again",
    ),
    "already_applied": (
        EXIT_CHANGED,
        "this exact candidate is already applied; nothing was done and no approval was used",
    ),
    "original_not_found": (
        EXIT_INPUT,
        "the original skill is not in the folders you named, so its rights cannot be judged; "
        "nothing was changed",
    ),
    "ambiguous_alias": (
        EXIT_INPUT,
        "more than one alias of this skill is applied in this folder; name one with --alias",
    ),
    "nothing_to_roll_back": (
        EXIT_CHANGED, "no generation of this skill is applied in this folder; nothing to roll back"
    ),
    "not_managed": (
        EXIT_CHANGED,
        "something with this name is in the folder, but Scriptfy did not apply it; it is never "
        "touched",
    ),
    "archive_missing": (
        EXIT_CHANGED,
        "the stored copy of the generation is missing or does not match its hash; nothing was "
        "changed",
    ),
    "edit_not_savable": (
        EXIT_CHANGED,
        "the edits cannot be saved aside safely (a link, a special file, too many or too large "
        "files); Scriptfy never deletes what it cannot save, so nothing was changed",
    ),
    "recovery_unsafe": (
        EXIT_CHANGED,
        "the folder is not what an unfinished transaction would leave; nothing was changed",
    ),
    "state_changed": (
        EXIT_CHANGED,
        "the folder or the journal changed after the state was read; nothing was changed",
    ),
    "busy": (EXIT_CHANGED, "another application is running; try again when it has finished"),
    "journal_failed": (EXIT_STORE, "the journal of applications could not be written"),
    "copy_failed": (EXIT_RUN_FAILED, "the files could not be written; nothing was left behind"),
    "verify_failed": (
        EXIT_RUN_FAILED,
        "the copy did not read back as the validated candidate; nothing was left behind",
    ),
    "conflict_race": (
        EXIT_CHANGED,
        "the name was taken while the copy was being made; the other thing is untouched",
    ),
    "switch_failed": (
        EXIT_RUN_FAILED,
        "the folder could not be put in place; nothing was left behind",
    ),
    "post_verify_failed": (
        EXIT_RUN_FAILED,
        "the folder in place did not match the validated candidate; it was taken away again",
    ),
    "record_failed": (
        EXIT_STORE, "the application could not be recorded, so the folder was taken away again"
    ),
    "aborted": (EXIT_RUN_FAILED, "the application was interrupted; nothing was left behind"),
    "archive_failed": (
        EXIT_RUN_FAILED, "the generation could not be stored; nothing was left behind"
    ),
    "quarantine_failed": (
        EXIT_RUN_FAILED, "the edits could not be saved aside; nothing was changed"
    ),
}  # fmt: skip


# ------------------------------------------------------------------ the alias


def safe_alias(name) -> str:
    """The alias of a skill ``name``: ``<name>-scriptfy``, shortened if that is over 64.

    A name of up to 55 characters gives an alias of up to 64 and is used as it is. A longer one is
    cut and a hash of the whole name is put in: ``<start>-<8 hex digits>-scriptfy``. The result
    is always at most 64 characters, in ``a-z0-9-``, with no doubled or edge hyphen, and the same
    name always gives the same alias (a different name gives a different one, but for a
    collision of the 8 digits).
    """
    if not isinstance(name, str) or not _NAME.match(name) or len(name) > MAX_ALIAS:
        raise ValueError("the name must be a skill name: 1 to 64 of a-z, 0-9 and single hyphens")
    alias = name + SUFFIX
    if len(alias) <= MAX_ALIAS:
        return alias
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:DIGITS]
    room = MAX_ALIAS - len(SUFFIX) - 1 - DIGITS
    return f"{name[:room].rstrip('-')}-{digest}{SUFFIX}"


def alias_problems(alias, original_name) -> list[str]:
    """What is wrong with ``alias`` as the name of a derived skill (codes; empty if nothing)."""
    found = []
    if not isinstance(alias, str) or not _NAME.match(alias) or len(alias) > MAX_ALIAS:
        found.append("invalid_shape")
    if isinstance(alias, str) and alias in RESERVED:
        found.append("reserved")
    if isinstance(alias, str) and alias == original_name:
        found.append("same_as_original")
    if isinstance(alias, str) and not alias.endswith(SUFFIX):
        found.append("not_derived")
    return found


def standard_alias_problem(plan_alias, original_name) -> str | None:
    """Why the plan's alias is not the rule's value for the original's name, or ``None``."""
    try:
        wanted = safe_alias(original_name)
    except ValueError:
        return "the original skill has no usable name, so no alias can be derived from it"
    if plan_alias == wanted:
        return None
    return f"the plan names an alias that is not the one the rule gives; the rule gives {wanted}"


def restriction_keys(keys) -> list[str]:
    """The restricting frontmatter keys among ``keys``, once each, in a fixed order."""
    present = {k for k in keys if isinstance(k, str)}
    return [key for key in RESTRICTION_KEYS if key in present]


# ------------------------------------------------------------------ the target


def root_id(resolved: str) -> str:
    """A short stable id for a folder, so that a report need not show its path."""
    return "root:" + hashlib.sha256(resolved.encode("utf-8", "replace")).hexdigest()[:8]


def binding_hash(benchmark_record_hash: str, alias: str, target_root_id: str) -> str:
    """What a deploy approval is tied to: the benchmark record, the alias and the target."""
    body = json.dumps(
        {"alias": alias, "benchmark_record": benchmark_record_hash, "target_root": target_root_id},
        sort_keys=True, separators=(",", ":"),
    )  # fmt: skip
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def _parts(path: str) -> list[str]:
    return [p for p in path.split("/") if p]


def _inside(path: str, parent: str) -> bool:
    a, b = _parts(path), _parts(parent)
    return a[: len(b)] == b


def _overlaps(path: str, other: str) -> bool:
    return _inside(path, other) or _inside(other, path)


def _is_real_root(facts: dict, homes) -> bool:
    for candidate in (facts.get("given"), facts.get("resolved")):
        if not isinstance(candidate, str):
            continue
        lowered = [p.lower() for p in _parts(candidate)]
        if any(p in _REAL_ROOT_PARTS for p in lowered) or "synced" in lowered:
            return True
        if any(_inside(candidate, f"{home}/.claude") for home in homes):
            return True
    return False


def root_problem(facts: dict, ctx: dict) -> tuple[str, str] | None:
    """``(code, message)`` if the target folder cannot be used, else ``None``.

    ``facts``: given, resolved, exists, is_symlink, is_dir, uid, mode. ``ctx``: uid, homes,
    original_dirs, scanned_dirs, state_dir. No message shows a path.
    """
    if _is_real_root(facts, ctx["homes"]):
        return "real_root_closed", STOPS["real_root_closed"][1]
    if not facts["exists"] or not facts["is_dir"]:
        return "root_invalid", "the target is not an existing folder"
    if facts["is_symlink"]:
        return "root_invalid", "the target is a link, not a folder"
    if facts["uid"] != ctx["uid"]:
        return "root_invalid", "the target folder is not yours"
    if facts["mode"] & 0o022:
        return "root_invalid", "the target folder can be written by others"
    resolved = facts["resolved"]
    if any(_overlaps(resolved, original) for original in ctx["original_dirs"]):
        return "root_invalid", "the target folder overlaps the original skill's folder"
    if _overlaps(resolved, ctx["state_dir"]):
        return "root_invalid", "the target folder overlaps Scriptfy's state folder"
    if any(_overlaps(resolved, scanned) for scanned in ctx["scanned_dirs"]):
        return "root_invalid", "the target folder overlaps a folder that was scanned for skills"
    return None


def conflict_problem(entries, alias: str, scanned_names) -> tuple[str, str] | None:
    """``(code, message)`` if the alias is taken in the target (or elsewhere), else ``None``."""
    lowered = alias.casefold()
    if any(isinstance(e, str) and e.casefold() == lowered for e in entries):
        return "conflict", STOPS["conflict"][1]
    if any(isinstance(n, str) and n.casefold() == lowered for n in scanned_names):
        return "name_conflict", STOPS["name_conflict"][1]
    return None


# ------------------------------------------------------------------ the candidate


def candidate_state(inspected: dict, recorded) -> str:
    """``ok``, ``not_ready`` or ``changed`` for an inspected candidate.

    ``recorded`` is the set of candidate hashes the validation ledger has a pass for (for this
    skill and plan). A candidate that is not one of them, once something was recorded, is
    ``changed``; so is one edited after it was sealed.
    """
    digest = inspected.get("candidate_hash")
    edited = any("changed after it was sealed" in p for p in inspected.get("problems", []))
    differs = bool(recorded) and digest is not None and digest not in recorded
    if inspected["problems_total"] == 0 and inspected["sealed"]:
        return "changed" if differs else "ok"
    return "changed" if (edited or differs) else "not_ready"


# ------------------------------------------------------------------ the gates


def _stop(code: str, message: str | None = None) -> dict:
    exit_code, text = STOPS[code]
    return {"code": code, "message": message or text, "exit": exit_code}


def stop_for(code: str) -> dict:
    """The stop of ``code`` with its own message and exit code."""
    return _stop(code)


def _version(text) -> tuple[int, int] | None:
    parts = str(text).split(".")
    if len(parts) < 2 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0]), int(parts[1])


def host_python_fact(declared: str | None, probed: dict | None) -> dict:
    """What is known about the python3 of this computer against the candidate's minimum.

    ``status`` is ``not_declared`` (nothing to check), ``ok``, ``too_old`` or ``unknown`` (a
    minimum is declared but the version was not read). The numbers are compared as numbers.
    """
    fact = {"status": "not_declared", "declared": declared, "found": None, "reason": None}
    if declared is None:
        return fact
    wanted = _version(declared)
    found = (probed or {}).get("found")
    seen = _version(found) if found is not None else None
    if wanted is None or seen is None:
        reason = (probed or {}).get("reason") or "python3 was not asked for its version"
        return fact | {"status": "unknown", "reason": reason}
    return fact | {"status": "ok" if seen >= wanted else "too_old", "found": found}


def _host_python_stop(fact: dict | None) -> dict | None:
    if fact is None:
        return None
    if fact["status"] == "too_old":
        return _stop(
            "host_python_too_old",
            f"{STOPS['host_python_too_old'][1]} "
            f"(it needs {fact['declared']}, found {fact['found']})",
        )
    if fact["status"] == "unknown":
        return _stop("host_python_unknown", f"{STOPS['host_python_unknown'][1]} ({fact['reason']})")
    return None


def decide(facts: dict) -> dict | None:
    """The first reason an application may not go ahead, or ``None``.

    The gates run in a fixed order, so a stronger reason (a failed candidate) is never hidden
    behind a weaker one (a missing approval, which is asked for only after all of these).
    """
    if facts["candidate"] == "not_ready":
        return _stop("candidate_not_ready")
    if facts["candidate"] == "changed":
        return _stop("candidate_changed")
    if any(status not in TRUSTED for status in facts["ledgers"].values()):
        return _stop("ledger_untrusted")
    if facts["stale"]:
        return _stop("stale")
    if facts["validation"] is None:
        return _stop("not_validated")
    if not facts["ready"]:
        newest = facts["benchmark"]
        if newest is None:
            return _stop("not_benchmarked")
        if newest["verdict"] == "hold":
            return _stop("benchmark_hold")
        if newest["verdict"] == "unverified":
            return _stop("performance_unverified")
        return _stop("not_benchmarked")  # a pass that rests on no validation pass of this candidate
    if facts["restrictions"]:
        keys = ", ".join(facts["restrictions"])
        return _stop("restrictions_not_carried", f"{STOPS['restrictions_not_carried'][1]}: {keys}")
    alias = facts["alias"]
    problems = alias_problems(alias["plan"], alias["original_name"])
    if problems:
        return _stop("alias_invalid", f"{STOPS['alias_invalid'][1]}: {', '.join(problems)}")
    standard = standard_alias_problem(alias["plan"], alias["original_name"])
    if standard is not None:
        return _stop("alias_not_standard", standard)
    if facts["root"] is not None:
        code, message = facts["root"]
        return _stop(code, message)
    if facts["conflict"] is not None:
        code, message = facts["conflict"]
        return _stop(code, message)
    stop = _host_python_stop(facts.get("host_python"))
    if stop is not None:
        return stop
    state = facts["state"]
    if state == "EDITED":
        return _stop("edited")
    if state == "MISSING":
        return _stop("missing")
    if state == "DEPLOYED" and facts["candidate_hash"] == facts["live_candidate"]:
        return _stop("already_applied")
    if facts["interrupted"]:
        return _stop("interrupted")
    return None


# ------------------------------------------------------------------ the preview

RESTORE = (
    "the original skill is never changed; to undo this, run `scriptfy rollback` with this "
    "target folder (it asks for your approval; added in STEP 04-04)"
)


def permissions() -> list[str]:
    return [
        "when you use the applied skill, Claude Code runs `python3 scripts/run.py` on this "
        "computer, outside any container (the candidate was validated inside one)",
        "allowed-tools: none (the skill adds no permission and no hook)",
        "network: none declared by the plan; the script itself does not use the network "
        "(checked statically)",
        "when it runs, the program writes its result (for example `result.json`) into the "
        "output folder it is given, and a file of the same name already there is replaced "
        "without asking: give it a folder that holds no file of yours with that name",
    ]


def _file_changes(files: list[dict], previous: dict[str, str] | None) -> list[dict]:
    """The files of a candidate with what each does to the generation in place (``previous``:
    path -> sha256; ``None`` when nothing is in place): new, modified or unchanged; files that
    are in place and not in the candidate come last as removed."""
    rows = []
    for f in files:
        if previous is None or f["path"] not in previous:
            change = "new"
        else:
            change = "unchanged" if previous[f["path"]] == f["sha256"] else "modified"
        rows.append({"path": f["path"], "size": f["size"], "sha256": f["sha256"], "change": change})
    if previous is not None:
        kept = {f["path"] for f in files}
        rows += [
            {"path": path, "size": None, "sha256": digest, "change": "removed"}
            for path, digest in sorted(previous.items())
            if path not in kept
        ]
    return rows


def preview_body(
    *, alias, root, files, files_total, validation, benchmark, candidate_hash, binding,
    previous: dict[str, str] | None = None, replaces: int | None = None,
    host_python: dict | None = None,
) -> dict:  # fmt: skip
    """What an application (or an update of the generation ``replaces``) would do, for a person
    to read. No path, no file content."""
    shown = _file_changes(files, previous)[:FILES_SHOWN]
    tests = (
        {"record_id": validation["record_id"], "verdict": validation["verdict"],
         "at": validation["created_at"]}
        if validation is not None else None
    )  # fmt: skip
    measured = (
        {
            "record_id": benchmark["record_id"],
            "verdict": benchmark["verdict"],
            "token_reduction_percent": benchmark["token_reduction_percent"],
            "time_reduction_percent": benchmark["time_reduction_percent"],
        }
        if benchmark is not None
        else None
    )
    return {
        "alias": alias,
        "target": {"root_id": root["root_id"], "folder": root["folder"]},
        "files": shown,
        "files_total": files_total,
        "permissions": permissions(),
        "host_python": host_python,
        "tests": tests,
        "measurements": measured,
        "restore": RESTORE,
        "candidate_hash": candidate_hash,
        "binding_hash": binding,
        "change": "new" if replaces is None else "update",
        "replaces_generation": replaces,
    }


# ------------------------------------------------------------------ what is in place (STEP 04-04)


def classify(facts: dict) -> dict:
    """The state of an applied skill: ``{"state": one of STATES, "stale": bool | None}``.

    ``facts``: ``ledger`` (status of the journal), ``unfinished`` (a transaction of this skill has
    no end), ``live`` (the committed apply in place, or ``None``), ``folder`` (``absent``,
    ``other`` = not a folder, ``clean`` = as it was put, ``edited``), ``entry`` (something with
    the alias is in the target, whatever its case) and ``original_hash`` (the original's content
    hash now, ``None`` if it is not found). A stronger state hides a weaker one; ``stale`` is
    said beside the state, because an original that changed does not undo an edit.
    """
    live = facts["live"]
    if facts["ledger"] not in TRUSTED:
        state = "UNTRUSTED"
    elif facts["unfinished"]:
        state = "INTERRUPTED"
    elif live is None:
        state = "UNMANAGED" if facts["entry"] else "NOT_APPLIED"
    elif facts["folder"] == "absent":
        state = "MISSING"
    elif facts["folder"] == "clean":
        state = "DEPLOYED"
    else:
        state = "EDITED"
    stale = None if live is None else facts["original_hash"] != live["source_hash"]
    return {"state": state, "stale": stale}


def listing_diff(expected: dict, found: dict, unsupported) -> dict:
    """What differs between two listings (path -> sha256), by file name and hash, never content.

    Entries are sorted by path and cut at ``FILES_SHOWN``; ``total`` counts them all. A path in
    ``unsupported`` (a link or a special file in the folder) is said as such.
    """
    odd = {p for p in unsupported if isinstance(p, str)}
    entries = []
    for path in sorted(set(expected) | set(found) | odd):
        before, after = expected.get(path), found.get(path)
        if path in odd:
            change, before, after = "unsupported", None, None
        elif after is None:
            change = "removed"
        elif before is None:
            change = "added"
        elif before != after:
            change = "modified"
        else:
            continue
        entries.append(
            {"path": path, "change": change, "expected_sha256": before, "found_sha256": after}
        )
    shown = entries[:FILES_SHOWN]
    return {"entries": shown, "total": len(entries), "shown": len(shown)}


def state_hash(listing: dict, unsupported) -> str:
    """A hash of what is in a folder: its files (name and hash) and what in it is not a file."""
    body = json.dumps(
        {"files": dict(sorted(listing.items())), "unsupported": sorted(unsupported)},
        sort_keys=True, separators=(",", ":"),
    )  # fmt: skip
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def quarantine_name(folder_state_hash: str) -> str:
    """The name edits are kept under, from the state they were found in."""
    return "edited-" + folder_state_hash.split(":", 1)[1][:16]


def rollback_binding(
    kind: str, deployment_id: str, folder_state_hash: str, target_root_id: str
) -> str:
    """What a rollback approval is tied to: the generation in place (or the unfinished
    transaction), the state the folder was seen in, and the target."""
    if kind not in BINDING_KINDS:
        raise ValueError(f"the kind of a rollback binding must be one of {BINDING_KINDS}")
    body = json.dumps(
        {
            "deployment": deployment_id, "kind": kind, "purpose": "rollback",
            "state": folder_state_hash, "target_root": target_root_id,
        },
        sort_keys=True, separators=(",", ":"),
    )  # fmt: skip
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def decide_rollback(facts: dict) -> dict | None:
    """The first reason a rollback (or a recovery) may not go ahead, or ``None``.

    ``facts``: ``ledger``, ``original_found``, ``root`` (as for an application), ``ambiguous``
    (more than one alias is applied), ``state`` (``classify``), ``archive_ok`` (the stored copy
    that is needed, if any, is there and matches its hash), ``saveable`` (edits can be saved
    aside) and ``recovery`` (``plan_recovery`` of an unfinished transaction). The approval is
    asked for only after all of these.
    """
    if facts["ledger"] not in TRUSTED:
        return _stop("ledger_untrusted")
    if not facts["original_found"]:
        return _stop("original_not_found")
    if facts["root"] is not None:
        code, message = facts["root"]
        return _stop(code, message)
    if facts["ambiguous"]:
        return _stop("ambiguous_alias")
    state = facts["state"]["state"]
    if state == "NOT_APPLIED":
        return _stop("nothing_to_roll_back")
    if state == "UNMANAGED":
        return _stop("not_managed")
    if state == "INTERRUPTED":
        recovery = facts["recovery"]
        if recovery is not None and recovery["unsafe"] is not None:
            return _stop("recovery_unsafe")
        if not facts["archive_ok"]:
            return _stop("archive_missing")
        return None
    if not facts["archive_ok"]:
        return _stop("archive_missing")
    if state == "EDITED" and not facts["saveable"]:
        return _stop("edit_not_savable")
    return None


def plan_recovery(facts: dict) -> dict:
    """What to do about an unfinished transaction, from what it left on the disk.

    ``facts``: ``before`` (the content hash in place before it, ``None`` if none), ``untouched``
    (the target is exactly what it was when the transaction began), ``target`` (``absent``,
    ``empty`` or ``dir``), ``target_is_new`` (the target is exactly what the transaction was
    putting there), ``old`` (the folder moved aside for it is there) and ``tmp`` (its temporary
    folder is there). Returns ``{"steps": [...], "unsafe": None | "unexpected_target"}``. A target
    that is neither what was there nor what was being put there is not touched: it may hold
    something of the user's.
    """
    steps = ["remove_tmp"] if facts["tmp"] else []
    target, is_new, before = facts["target"], facts["target_is_new"], facts["before"]
    if facts["old"]:
        if target == "absent":
            steps.append("restore_old")
        elif is_new:
            steps += ["remove_target", "restore_old"]
        else:
            return {"steps": [], "unsafe": "unexpected_target"}
    elif facts["untouched"]:
        pass
    elif is_new:
        steps.append("remove_target")
        if before is not None:
            steps.append("restore_archive")
    elif target == "empty" and before is None:
        steps.append("rmdir_target")
    elif target == "absent" and before is not None:
        steps.append("restore_archive")
    else:
        return {"steps": [], "unsafe": "unexpected_target"}
    return {"steps": steps, "unsafe": None}
