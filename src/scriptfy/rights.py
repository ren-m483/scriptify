"""What a skill's license lets the user do (STEP 02-02, design section 7.2).

Origin and rights are two separate things. The origin (``scriptfy.provenance``) says who made
a skill; the rights say what may be done with it: ``local_analysis``, ``local_modify``,
``redistribute`` and ``commercial_use``, each ``allowed``, ``denied``, ``unknown`` or
``not_applicable``, and an overall ``rights_status`` of ``confirmed``, ``review_required`` or
``denied``. The rights are judged from the license files next to ``SKILL.md`` only. A
README or the body of a skill decides nothing, a missing or unreadable license never
means "allowed", and the user's word cannot lift a prohibition.

The license text is read as data, never run or sent anywhere:

- A few well-known permissive licenses are recognised by their wording (MIT, Apache-2.0,
  BSD-2-Clause, BSD-3-Clause, ISC). Anything else is not guessed at: ``license_id`` is null.
- Phrases that forbid modification, redistribution, commercial use or analysis are found
  whatever the license is. A prohibition is a known fact; the lack of one is not a grant.

``read_terms`` and ``license_terms`` turn file bytes into small records (done by the
inventory, which already holds the bytes). ``file_rights`` and ``assess`` work on those
records only, so they read nothing.
"""

import hashlib
import json
import os
import re
import unicodedata

from scriptfy import provenance

POLICY_VERSION = 1
RIGHTS = ("local_analysis", "local_modify", "redistribute", "commercial_use")
LICENSE_READ_BYTES = provenance.LICENSE_READ_BYTES
MAX_BUNDLED = 20


def _normal(text: str) -> str:
    """Lower-case words separated by single spaces, with a space at each end."""
    lowered = unicodedata.normalize("NFKC", text).casefold()
    return " " + re.sub(r"[^a-z0-9]+", " ", lowered).strip() + " "


def _phrases(*phrases: str) -> tuple[str, ...]:
    return tuple(_normal(p) for p in phrases)


_APACHE = _phrases("apache license", "version 2 0")
_APACHE_ANY = _phrases(
    "you may not use this file except in compliance with the license",
    "terms and conditions for use reproduction and distribution",
)
_MIT = _phrases(
    "permission is hereby granted free of charge to any person obtaining a copy",
    "to deal in the software without restriction",
    "the above copyright notice and this permission notice shall be included",
)
_BSD = _phrases(
    "redistribution and use in source and binary forms with or without modification "
    "are permitted provided that"
)
_BSD3 = _phrases("neither the name of")
_BSD2 = _phrases(
    "redistributions of source code must retain", "redistributions in binary form must reproduce"
)
_ISC = _phrases(
    "permission to use copy modify and or distribute this software for any purpose "
    "with or without fee is hereby granted"
)

CONDITIONS = {
    "MIT": "keep the copyright notice and the permission notice in all copies",
    "Apache-2.0": "keep the copyright, license and NOTICE files and state significant changes",
    "BSD-2-Clause": "keep the copyright notice and the disclaimer in source and binary copies",
    "BSD-3-Clause": (
        "keep the copyright notice and the disclaimer; do not use the names of the "
        "contributors to endorse derived products"
    ),
    "ISC": "keep the copyright notice and the permission notice in all copies",
}

# restriction code -> (the right it takes away, the phrases that state it)
RESTRICTIONS = {
    "no_modification": (
        "local_modify",
        _phrases(
            "no modification",
            "no modifications",
            "no derivative",
            "no derivatives",
            "may not modify",
            "must not modify",
            "shall not modify",
            "not to modify",
        ),
    ),  # fmt: skip
    "no_redistribution": (
        "redistribute",
        _phrases(
            "no redistribution",
            "may not redistribute",
            "must not redistribute",
            "shall not redistribute",
            "not to redistribute",
            "may not distribute",
            "must not distribute",
            "shall not distribute",
            "no distribution",
            "personal use only",
            "internal use only",
        ),
    ),  # fmt: skip
    "no_commercial_use": (
        "commercial_use",
        _phrases(
            "non commercial",
            "noncommercial",
            "no commercial use",
            "not for commercial",
            "may not be used commercially",
            "personal use only",
        ),
    ),  # fmt: skip
    "no_analysis": (
        "local_analysis",
        _phrases(
            "may not analyze", "may not be analyzed", "not be used to train", "no ai analysis"
        ),
    ),
}


def _has_all(text: str, phrases: tuple[str, ...]) -> bool:
    return all(p in text for p in phrases)


def _license_id(text: str) -> str | None:
    if _has_all(text, _APACHE) and any(p in text for p in _APACHE_ANY):
        return "Apache-2.0"
    if _has_all(text, _MIT):
        return "MIT"
    if _has_all(text, _BSD):
        if _has_all(text, _BSD3):
            return "BSD-3-Clause"
        if _has_all(text, _BSD2):
            return "BSD-2-Clause"
        return None
    if _has_all(text, _ISC):
        return "ISC"
    return None


def read_terms(raw: bytes) -> dict:
    """The terms in the bytes of one license file: kind, restrictions, and whether it was read.

    A file longer than 64 KiB (the inventory reads one byte more to know) or not UTF-8 is
    ``complete: false`` and says nothing: its kind is not guessed and no phrase is looked for.
    """
    if len(raw) > LICENSE_READ_BYTES:
        return {"license_id": None, "restrictions": [], "complete": False}
    try:
        text = _normal(raw.decode("utf-8"))
    except UnicodeDecodeError:
        return {"license_id": None, "restrictions": [], "complete": False}
    found = sorted(
        code for code, (_, phrases) in RESTRICTIONS.items() if any(p in text for p in phrases)
    )
    return {"license_id": _license_id(text), "restrictions": found, "complete": True}


def license_terms(files: dict[str, bytes]) -> list[dict]:
    """The terms of the top-level license files among ``files`` (name -> first bytes).

    The same files that give ``license_file`` evidence. Files below the top level (bundled
    assets) are not read; ``bundled_license_files`` only notes that they exist.
    """
    names = sorted((n for n in files if provenance.is_license_name(n)), key=os.fsencode)
    return [{"file": name, **read_terms(files[name])} for name in names]


def bundled_license_files(files: list[str] | None) -> list[str]:
    """License-named files below the top level of a skill (a bundled library's license)."""
    if not files:
        return []
    found = [
        name for name in files if "/" in name and provenance.is_license_name(name.rsplit("/", 1)[1])
    ]
    return sorted(found, key=os.fsencode)[:MAX_BUNDLED]


def _is_notice(name: str) -> bool:
    return name.casefold().startswith("notice")


def file_rights(terms: list[dict]) -> dict:
    """The four rights the license files give, as they are written (no skill origin yet).

    ``items`` maps each right to ``allowed``, ``denied`` or ``unknown``. ``reasons``:
    ``license_missing`` (no file), ``restrictions_found``, ``license_not_recognized``.
    """
    restrictions = sorted({r for t in terms for r in t["restrictions"]})
    ids = sorted({t["license_id"] for t in terms if t["license_id"]})
    conditions = [CONDITIONS[i] for i in ids]
    if not terms:
        return {
            "items": dict.fromkeys(RIGHTS, "unknown"),
            "reasons": ["license_missing"],
            "ids": [],
            "restrictions": [],
            "conditions": [],
        }
    clean = [t for t in terms if t["license_id"] and t["complete"] and not t["restrictions"]]
    blocking = [t for t in terms if not _is_notice(t["file"]) and t not in clean]
    granted = bool(clean) and not blocking
    denied = {RESTRICTIONS[code][0] for code in restrictions}
    items = {
        right: "denied" if right in denied else ("allowed" if granted else "unknown")
        for right in RIGHTS
    }
    if restrictions:
        reasons = ["restrictions_found"]
    elif not granted:
        reasons = ["license_not_recognized"]
    else:
        reasons = []
    return {
        "items": items,
        "reasons": reasons,
        "ids": ids,
        "restrictions": restrictions,
        "conditions": conditions,
    }


ORIGIN_REASONS = {
    "official": "official_individual_review",
    "third_party": "third_party_individual_review",
    "unknown": "origin_unknown",
}
SELF_RIGHTS = {
    "local_analysis": "allowed",
    "local_modify": "allowed",
    "redistribute": "not_applicable",
    "commercial_use": "not_applicable",
}


def _result(status: str, items: dict, reasons: list[str]) -> dict:
    return {"status": status, "items": items, "reasons": reasons}


def _rights(rec: dict, file_result: dict, bundled: list[str]) -> dict:
    """The status, the four rights and the reasons for one skill (docs/specs/rights.md §3)."""
    if rec["exclusion"] is not None:
        return _result("denied", dict.fromkeys(RIGHTS, "not_applicable"), ["excluded"])
    if rec["origin"] == "enterprise_managed":
        return _result("denied", dict.fromkeys(RIGHTS, "denied"), ["enterprise_policy"])
    if rec["initial_decision"] == "stop":
        return _result("denied", dict.fromkeys(RIGHTS, "unknown"), ["declaration_conflict"])
    unknown = dict.fromkeys(RIGHTS, "unknown")
    if rec["review_status"] == "not_assessable":
        return _result("review_required", unknown, ["provenance_not_assessable"])
    if rec["source_hash"] is None:
        return _result("review_required", unknown, ["content_not_readable"])
    if rec["origin"] == "self_authored" and rec["review_status"] == "declared":
        if bundled:
            return _result("review_required", dict(SELF_RIGHTS), ["bundled_license_present"])
        return _result("confirmed", dict(SELF_RIGHTS), [])
    items = file_result["items"]
    if rec["review_status"] == "declared_over_evidence":
        reasons = ["rights_review_required"]
    else:
        reasons = [ORIGIN_REASONS.get(rec["origin"], "origin_unknown")]
    reasons += file_result["reasons"]
    blocked = items["local_analysis"] == "denied" or items["local_modify"] == "denied"
    return _result("denied" if blocked else "review_required", dict(items), reasons)


def assess(rec: dict, skill: dict) -> dict:
    """The rights of one skill: ``rights``, ``license`` and ``basis_hash``.

    ``rec`` is the skill's provenance record, ``skill`` its inventory entry.
    """
    terms = [dict(t) for t in skill.get("license_terms") or []]
    file_result = file_rights(terms)
    bundled = bundled_license_files(skill.get("files"))
    rights = _rights(rec, file_result, bundled)
    license_info = {
        "ids": file_result["ids"],
        "restrictions": file_result["restrictions"],
        "conditions": file_result["conditions"],
        "files": terms,
        "bundled_files": bundled,
    }
    basis = {
        "origin": rec["origin"],
        "review_status": rec["review_status"],
        "rights": rights,
        "license_files": terms,
        "bundled_files": bundled,
        "policy_version": POLICY_VERSION,
    }
    text = json.dumps(basis, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return {
        "rights": rights,
        "license": license_info,
        "basis_hash": "sha256:" + hashlib.sha256(text.encode("ascii")).hexdigest(),
    }
