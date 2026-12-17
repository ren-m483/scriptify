"""The judgement of applying a candidate as an alias skill (STEP 04-03). Pure.

This module reads no file, starts nothing and opens nothing: it is given facts (a skill's name,
what the ledgers say, what a folder looks like) and says whether an application may go ahead
and what it would do. The files are read and written by ``scriptfy.cli`` and
``scriptfy.deployer``.

An application puts a ``READY`` candidate (validated, and measured well enough: ADR 0006) under
its alias in a test skill root that the user names. In this version a real skill root is closed
(``real_root_closed``): it needs its own approval in STEP 04-05. Nothing here can force a check
to pass.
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
    "interrupted": (
        EXIT_CHANGED,
        "an earlier application of this skill did not finish (the journal has a start and no "
        "end); recovery is STEP 04-04",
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
    if facts["interrupted"]:
        return _stop("interrupted")
    return None


# ------------------------------------------------------------------ the preview

RESTORE = (
    "the original skill is never changed; to undo this, remove the new folder by hand "
    "(restoring and removing with Scriptfy arrive in STEP 04-04)"
)


def permissions() -> list[str]:
    return [
        "when you use the applied skill, Claude Code runs `python3 scripts/run.py` on this "
        "computer, outside any container (the candidate was validated inside one)",
        "allowed-tools: none (the skill adds no permission and no hook)",
        "network: none declared by the plan; the script itself does not use the network "
        "(checked statically)",
    ]


def preview_body(
    *, alias, root, files, files_total, validation, benchmark, candidate_hash, binding
) -> dict:
    """What an application would do, for a person to read. No path, no file content."""
    shown = [
        {"path": f["path"], "size": f["size"], "sha256": f["sha256"], "change": "new"}
        for f in files[:FILES_SHOWN]
    ]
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
        "tests": tests,
        "measurements": measured,
        "restore": RESTORE,
        "candidate_hash": candidate_hash,
        "binding_hash": binding,
    }
