"""Where a skill came from: evidence, origin and the user's declaration (STEP 02-01).

Evidence and a declaration are kept apart. Evidence is what the files say: the claude.ai
sync manifest's ``source``, a plugin's ``author``, the copyright holders in a LICENSE or
NOTICE file next to ``SKILL.md``. A declaration is what the user states, at a terminal,
about one exact version of one skill (``scriptfy.declarations``).

The origin is decided like this (docs/specs/provenance.md):

- Only evidence can make a skill ``generated``, ``enterprise_managed``, ``official`` or
  ``third_party``. Nothing but a declaration can make it ``self_authored``. Where a skill
  is stored (personal, project, a synced folder, a plugin) decides nothing, and neither do
  the words in its files.
- A declaration that official evidence contradicts is refused, and one that becomes
  wrong later stops the skill. Third-party evidence can be overridden only by a declaration
  made with an extra confirmation, which is recorded and always needs a rights review.
- Skills Scriptfy generated and Scriptfy itself are excluded from conversion.

Nothing here reads a file: the inventory hands over the bytes it already read for the hash.
Rights and licences are not judged here (STEP 02-02); copyright holders are only collected.
"""

import os
import re
import unicodedata

from scriptfy import declarations

SCHEMA_VERSION = 1
ORIGINS = ("self_authored", "official", "third_party", "enterprise_managed", "unknown", "generated")
DECLARABLE = ("self_authored", "third_party", "unknown")
# Values of the synced manifest's ``source`` seen on Claude Code 2.1.333 (ADR 0001 §2.2).
OFFICIAL_SYNC_SOURCES = frozenset({"anthropic", "anthropic-example"})
SCRIPTFY_NAME = "scriptfy"
NOT_COLLECTED = ["license_terms", "git_remote", "installed_plugin_metadata"]

LICENSE_READ_BYTES = 64 * 1024
MAX_HOLDERS = 5
MAX_HOLDER_CHARS = 200
MAX_AUTHOR_CHARS = 200

# A license file is named LICENSE, LICENCE, COPYING, NOTICE or COPYRIGHT, optionally with
# a .txt/.md/.rst extension and a -SUFFIX (LICENSE-MIT, LICENSE-APACHE-2.0).
_LICENSE_NAME = re.compile(
    r"^(?:license|licence|copying|notice|copyright)(?:-[a-z0-9+]+)*(?:\.[0-9]+)*$"
)
_LICENSE_EXTENSIONS = {"txt", "md", "rst"}
_COPYRIGHT_LINE = re.compile(
    r"^[\s#*/;>\-]*(?P<lead>copyright|©|\(c\))(?P<mark>\s*(?:\(c\)|©))?\s*"
    r"(?P<years>(?:19|20)\d{2}(?:\s*[-–—,]\s*(?:19|20)\d{2})*)?\s*[,:]?\s*"
    r"(?P<holder>.*?)\s*$",
    re.IGNORECASE,
)
_RESERVED = re.compile(r"\s*all rights reserved\.?\s*$", re.IGNORECASE)
_PLACEHOLDER = re.compile(
    r"name of (?:the )?(?:copyright|author|owner)|copyright (?:holders?|owners?)"
    r"|\byyyy\b|\byour name\b|<year>",
    re.IGNORECASE,
)

# Evidence kinds that make a skill third party, in the order they are listed.
THIRD_PARTY_KINDS = ("plugin_manifest", "license_file")


# ------------------------------------------------------------------ evidence


def is_license_name(name: str) -> bool:
    """True for a top-level file name that is a license or notice file."""
    if "/" in name:
        return False
    lower = name.lower()
    stem, dot, extension = lower.rpartition(".")
    if dot and extension in _LICENSE_EXTENSIONS:
        lower = stem
    return bool(_LICENSE_NAME.match(lower))


def _holder(line: str) -> str | None:
    found = _COPYRIGHT_LINE.match(line)
    if found is None:
        return None
    lead = found["lead"].casefold()
    if lead == "copyright" and not (found["mark"] or found["years"]):
        return None  # "Copyright notice ..." and the like
    if lead == "(c)" and not found["years"]:
        return None  # "(c) You must retain ..." in the Apache License
    holder = _RESERVED.sub("", found["holder"]).strip().rstrip(" ,;")
    if not holder or len(holder) > MAX_HOLDER_CHARS:
        return None
    if holder[0] in "[<{" or _PLACEHOLDER.search(holder):
        return None  # a template such as "[name of copyright owner]"
    return holder


def copyright_holders(text: str) -> list[str]:
    """The holders named on copyright lines of ``text`` (at most five, in order, no repeats)."""
    holders: list[str] = []
    for line in text.splitlines():
        holder = _holder(line)
        if holder is not None and holder not in holders:
            holders.append(holder)
            if len(holders) == MAX_HOLDERS:
                break
    return holders


def _decode(raw: bytes) -> str | None:
    """The first 64 KiB of ``raw`` as UTF-8, or None if it is not UTF-8."""
    data = raw[:LICENSE_READ_BYTES]
    cuts = range(4) if len(raw) > LICENSE_READ_BYTES else range(1)  # a cut may split a character
    for cut in cuts:
        try:
            return (data[: len(data) - cut] if cut else data).decode("utf-8")
        except UnicodeDecodeError:
            continue
    return None


def license_evidence(files: dict[str, bytes]) -> list[dict]:
    """``license_file`` evidence for the top-level license files among ``files``.

    ``files`` maps a path relative to the skill folder to the first bytes of the file.
    Files in subfolders (bundled assets) are not used: they do not say who made the skill.
    """
    names = sorted((n for n in files if is_license_name(n)), key=os.fsencode)
    evidence = []
    for name in names:
        text = _decode(files[name])
        holders = copyright_holders(text) if text is not None else []
        evidence.append({"kind": "license_file", "file": name, "copyright_holders": holders})
    return evidence


def plugin_author(value: object) -> str | None:
    """The author named in a plugin manifest: a string, or the ``name`` of an object."""
    if isinstance(value, dict):
        value = value.get("name")
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if 0 < len(value) <= MAX_AUTHOR_CHARS else None


# ------------------------------------------------------------------ what the evidence says


def is_scriptfy(skill: dict, plugin_name: str | None) -> bool:
    """True if the folder, the name, the invocation name or the plugin is ``scriptfy``.

    A skill that only claims this name is excluded too, which is the safe side.
    """
    invocation = skill.get("invocation_name")
    names = [
        skill.get("relative_path"),
        skill.get("name"),
        invocation.rsplit(":", 1)[-1] if isinstance(invocation, str) else None,
        plugin_name,
    ]
    return any(
        isinstance(name, str) and unicodedata.normalize("NFKC", name).casefold() == SCRIPTFY_NAME
        for name in names
    )


def _basis(evidence: list[dict], kinds: tuple[str, ...]) -> list[str]:
    """The evidence kinds in ``kinds`` that carry a name, in order, once each."""
    basis: list[str] = []
    for item in evidence:
        kind = item["kind"]
        if kind not in kinds or kind in basis:
            continue
        if kind == "license_file" and not item["copyright_holders"]:
            continue
        basis.append(kind)
    return basis


def detect(skill: dict, plugin_name: str | None) -> dict:
    """What the evidence alone says: ``origin``, ``basis``, ``exclusion`` and ``notes``."""
    evidence = skill["evidence"]
    exclusion = None
    if skill["generated"] is not None:
        exclusion = "generated"
    elif is_scriptfy(skill, plugin_name):
        exclusion = "scriptfy_self"
    official = [
        e
        for e in evidence
        if e["kind"] == "synced_manifest" and e["source"] in OFFICIAL_SYNC_SOURCES
    ]
    third_party = _basis(evidence, THIRD_PARTY_KINDS)
    basis: list[str] = []
    if skill["generated"] is not None:
        origin = "generated"
    elif skill["scope"] == "enterprise":
        origin = "enterprise_managed"
    elif official:
        origin, basis = "official", ["synced_manifest"]
    elif third_party:
        origin, basis = "third_party", third_party
    else:
        origin = "unknown"
    notes = []
    if skill["scope"] == "synced" and origin != "official":
        # Being stored in the sync folder says nothing about who made the skill.
        has_source = any(e["kind"] == "synced_manifest" for e in evidence)
        notes.append("synced_source_unrecognized" if has_source else "synced_without_source")
    return {"origin": origin, "basis": basis, "exclusion": exclusion, "notes": notes}


# ------------------------------------------------------------------ declarations


def _problem(
    detected: str, exclusion: str | None, basis: list[str], origin: str, named
) -> str | None:
    """Why a declaration of ``origin`` cannot stand, or None.

    ``named`` is the evidence kinds the declaration says it overrode.
    """
    if exclusion is not None:
        return "excluded"
    if detected == "enterprise_managed":
        return "enterprise_managed"
    if detected == "official":
        return "official_evidence"
    if origin == "self_authored" and detected == "third_party" and not set(basis) <= set(named):
        return "third_party_evidence_unconfirmed"
    return None


def check_declaration(record: dict, origin: str, *, override_confirmed: bool = False) -> str | None:
    """None if ``origin`` may be declared for this record, or the reason it may not.

    ``record`` is a record of ``assess``. Withdrawing a declaration (``unknown``) is always
    accepted. ``override_confirmed`` says the user also typed the extra confirmation for
    overriding third-party evidence.
    """
    if origin not in DECLARABLE:
        return "origin_not_declarable"
    if origin == "unknown":
        return None
    if record["source_hash"] is None:
        return "no_content_hash"
    named = record["basis"] if override_confirmed else []
    return _problem(record["detected_origin"], record["exclusion"], record["basis"], origin, named)


def overridden_evidence(record: dict, origin: str) -> list[str]:
    """The evidence kinds that declaring ``origin`` for this record would override."""
    if origin == "self_authored" and record["detected_origin"] == "third_party":
        return list(record["basis"])
    return []


def _initial_decision(origin: str, exclusion: str | None) -> str:
    if exclusion is not None:
        return "excluded"
    return {
        "enterprise_managed": "not_convertible",
        "official": "individual_review",
        "third_party": "individual_review",
    }.get(origin, "hold")


def _apply(record: dict, declared: dict | None, trusted: bool, source_hash: str | None) -> None:
    """Fill ``declaration``, ``origin``, ``review_status`` and ``initial_decision``."""
    detected, exclusion = record["detected_origin"], record["exclusion"]
    record["origin"] = detected
    record["rights_review_required"] = False
    record["initial_decision"] = _initial_decision(detected, exclusion)
    record["declaration"] = None
    if not trusted:
        record["review_status"] = "not_assessable"
        return
    if declared is None:
        record["review_status"] = "evidence_only"
        return
    entry = {
        "declaration_id": declared["declaration_id"],
        "origin": declared["origin"],
        "declared_at": declared["declared_at"],
        "source_hash": declared["source_hash"],
        "evidence_overridden": declared["evidence_overridden"],
        "state": "applied",
        "conflict": None,
    }
    record["declaration"] = entry
    if source_hash is None or declared["source_hash"] != source_hash:
        entry["state"] = "stale"
        record["review_status"] = "declaration_stale"
        return
    conflict = _problem(
        detected, exclusion, record["basis"], declared["origin"], declared["evidence_overridden"]
    )
    if conflict is not None:
        entry["state"], entry["conflict"] = "conflict", conflict
        record["review_status"] = "declaration_conflict"
        record["initial_decision"] = "stop"
        return
    record["origin"] = declared["origin"]
    if declared["origin"] == "third_party":
        record["review_status"] = "declared"
        record["initial_decision"] = "individual_review"
    elif detected == "third_party":
        record["review_status"] = "declared_over_evidence"
        record["initial_decision"] = "individual_review"
        record["rights_review_required"] = True
    else:
        record["review_status"] = "declared"
        record["initial_decision"] = "candidate"


def _count(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def assess(report: dict, store: declarations.Store, only: set[str] | None = None) -> dict:
    """The provenance of every skill in an inventory ``report``, given the declaration store.

    ``only`` limits the result to those skill IDs.

    A store that cannot be trusted (``invalid``, ``insecure``, ``rejected``, ``unreadable``)
    applies no declaration at all, and every skill is ``not_assessable``.
    """
    trusted = store.status in ("ok", "absent")
    current = declarations.current(store.records) if trusted else {}
    plugin_names = {r["root_id"]: r.get("plugin_name") for r in report["roots"]}
    records = []
    for skill in report["skills"]:
        if only is not None and skill["skill_id"] not in only:
            continue
        detection = detect(skill, plugin_names.get(skill["root_id"]))
        record = {
            "skill_id": skill["skill_id"],
            "relative_path": skill["relative_path"],
            "storage": {"scope": skill["scope"], "root_id": skill["root_id"]},
            "status": skill["status"],
            "source_hash": skill["content_hash"],
            "detected_origin": detection["origin"],
            "basis": detection["basis"],
            "evidence": skill["evidence"],
            "exclusion": detection["exclusion"],
            "notes": detection["notes"],
        }
        _apply(record, current.get(skill["skill_id"]), trusted, skill["content_hash"])
        records.append(record)
    return {
        "schema_version": SCHEMA_VERSION,
        "scan_id": report["scan_id"],
        "tool": report["tool"],
        "store": {"status": store.status, "reason": store.reason, "records": len(store.records)},
        "coverage": {
            "status": report["coverage"]["status"],
            "not_scanned_count": len(report["coverage"]["not_scanned"]),
        },
        "skills": records,
        "counts": {
            "skills": len(records),
            "by_origin": _count(r["origin"] for r in records),
            "by_decision": _count(r["initial_decision"] for r in records),
            "by_review_status": _count(r["review_status"] for r in records),
            "stopped": sum(r["initial_decision"] == "stop" for r in records),
        },
        "not_collected": list(NOT_COLLECTED),
    }
