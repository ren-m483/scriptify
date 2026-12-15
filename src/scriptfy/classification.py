"""Type A/B/C/D, scores and the conversion ranking, derived by Scriptfy (STEP 02-03).

The analysis documents (``scriptfy.analysis``) supply a skill's steps, three judgments and
blockers. Everything that decides something is derived here, by fixed rules:

* the technical type (A, B or C) comes from the units, not from the analyst's claim;
* eligibility (``eligible`` / ``held`` / ``excluded``) comes from the rights gate
  (``scriptfy.policy``), the scan's safety warnings and the blockers; D is how a held skill
  is shown, and it is kept apart from the technical type;
* the determinism score comes from the share of deterministic units; the frequency is only
  what the user states, and unknown stays unknown (a range of points, never an invented
  value);
* a score never offsets a right or a safety blocker, and the analysis can add blockers but
  never remove one Scriptfy found;
* an analysis is accepted only through the gate: the skill's ``analyze`` operation must be
  allowed or approved (or its one-time approval already used for it);
* analyses of one skill that differ are not merged and none is chosen: a person decides.

Pure functions plus ``build``; nothing here reads a file, writes a file or runs anything.
See docs/specs/classification.md.
"""

from datetime import datetime

from scriptfy import analysis, declarations, policy

SCHEMA_VERSION = 1
SAFETY_WARNINGS = ("dynamic_command", "hooks", "broad_allowed_tools", "instruction_in_filename")
MAX_ANALYSES_PER_SKILL = 4
FREQUENCY_WORDS = {"daily": 5, "weekly": 4, "monthly": 3, "quarterly": 2, "yearly": 1, "rarely": 0}
STEPS = ("determinism", "frequency", "effect", "verifiability", "maintainability")
# design 8.2: 30/20/20/20/10 points for a 0-5 step, as whole points per step
POINTS_PER_STEP = {"determinism": 6, "frequency": 4, "effect": 4, "verifiability": 4,
                   "maintainability": 2}  # fmt: skip
BANDS = ("hold", "individual", "priority")
PRIORITY_FROM = 70
INDIVIDUAL_FROM = 50
NOT_COLLECTED = ["usage_frequency_from_logs", *policy.NOT_COLLECTED]


class NotAccepted(Exception):
    """An analysis or a frequency cannot be used. ``reason`` is a gate reason or one of
    ``unknown_skill``, ``not_selected``, ``analysis_stale``, ``too_many_analyses``."""

    def __init__(self, skill_id: str, reason: str) -> None:
        super().__init__(f"{skill_id}: {reason}")
        self.skill_id = skill_id
        self.reason = reason


# ------------------------------------------------------------------ the rules


def parse_frequency(text: str) -> tuple[str, int | None]:
    """``SKILL_ID=word`` as the user typed it: (skill ID, 0-5 or None for unknown)."""
    skill_id, separator, word = text.partition("=")
    if not separator or not skill_id or "=" in word:
        raise ValueError("expected SKILL_ID=daily|weekly|monthly|quarterly|yearly|rarely|unknown")
    if word == "unknown":
        return skill_id, None
    if word not in FREQUENCY_WORDS:
        raise ValueError(f"{word!r} is not one of {', '.join([*FREQUENCY_WORDS, 'unknown'])}")
    return skill_id, FREQUENCY_WORDS[word]


def _counts(units: list[dict]) -> dict[str, int]:
    kinds = [u["determinism"] for u in units]
    return {
        "total": len(kinds),
        "deterministic": kinds.count("deterministic"),
        "judgment": kinds.count("judgment"),
        "unclear": kinds.count("unclear"),
    }


def derive_type(units: list[dict]) -> tuple[str, list[str]]:
    """(A, B or C, the reason) from the units. The analyst's own claim plays no part."""
    count = _counts(units)
    if count["unclear"]:
        return "C", ["spec_insufficient"]  # a gap in the specification is not guessed away
    if count["judgment"] == 0:
        return "A", ["all_deterministic"]
    if count["deterministic"] == 0:
        return "C", ["judgment_centered"]
    return "B", ["deterministic_and_judgment"]


def determinism_value(units: list[dict]) -> int:
    """0-5: the share of deterministic units, rounded half up, in whole numbers."""
    count = _counts(units)
    return (10 * count["deterministic"] + count["total"]) // (2 * count["total"])


def total(values: dict[str, int]) -> int:
    return sum(POINTS_PER_STEP[name] * values[name] for name in STEPS)


def band(points: int) -> str:
    if points >= PRIORITY_FROM:
        return "priority"
    return "individual" if points >= INDIVIDUAL_FROM else "hold"


def band_of_range(low: int, high: int) -> tuple[str, list[str]]:
    """(the one band both ends are in, or ``undetermined``; the bands that are possible)."""
    first, last = BANDS.index(band(low)), BANDS.index(band(high))
    possible = list(BANDS[first : last + 1])
    return (possible[0] if len(possible) == 1 else "undetermined"), possible


def score(
    *, determinism: int, effect: int, verifiability: int, maintainability: int,
    frequency: int | None,
) -> dict:  # fmt: skip
    """The points of a skill. An unknown frequency gives a range, never one invented number."""
    known = {
        "determinism": determinism,
        "effect": effect,
        "verifiability": verifiability,
        "maintainability": maintainability,
    }
    points = {name: POINTS_PER_STEP[name] * value for name, value in known.items()}
    points["frequency"] = None if frequency is None else POINTS_PER_STEP["frequency"] * frequency
    base = sum(v for v in points.values() if v is not None)
    if frequency is None:
        low, high = base, base + 5 * POINTS_PER_STEP["frequency"]
    else:
        low = high = base
    chosen, possible = band_of_range(low, high)
    return {
        "frequency": "unknown" if frequency is None else frequency,
        "points": {name: points[name] for name in STEPS},
        "min": low,
        "max": high,
        "band": chosen,
        "possible_bands": possible,
    }


# ------------------------------------------------------------------ one analysis


def summarize(document: dict) -> dict:
    """What the rules derive from one analysis document."""
    units = document["units"]
    kind, reasons = derive_type(units)
    scores = document["scores"]
    counts = _counts(units)
    return {
        "analyst": document["analyst"]["label"],
        "analyst_kind": document["analyst"]["kind"],
        "technical_type": kind,
        "type_reasons": reasons,
        "claim_differs": document["claimed_type"] != kind,
        "determinism": determinism_value(units),
        "units": counts,
        "effect": scores["effect"]["value"],
        "verifiability": scores["verifiability"]["value"],
        "maintainability": scores["maintainability"]["value"],
        "rationale": {
            "technical_type": ", ".join(reasons),
            "determinism": f"{counts['deterministic']} of {len(units)} units are deterministic",
            **{name: scores[name]["rationale"] for name in analysis.SCORED},
        },
        "blockers": [
            {"category": b["category"], "code": f"analyst_{b['category']}", "detail": b["detail"]}
            for b in document["blockers"]
        ],
        "techniques": [
            {"technique": t["technique"], "unit_ids": list(t["unit_ids"])}
            for t in document["techniques"]
        ],
        "remaining": [
            {"unit_id": u["unit_id"], "note": u["judgment_note"]}
            for u in units
            if u["determinism"] == "judgment"
        ],
    }


COMPARED = ("technical_type", "determinism", "effect", "verifiability", "maintainability")


def compare(summaries: list[dict]) -> list[dict]:
    """The fields in which the analyses differ, each with every analyst's value and reason."""
    differences = []
    for field in (*COMPARED, "blockers"):
        values = [
            sorted({b["category"] for b in s["blockers"]}) if field == "blockers" else s[field]
            for s in summaries
        ]
        if all(v == values[0] for v in values):
            continue
        differences.append(
            {
                "field": field,
                "values": [
                    {
                        "analyst": s["analyst"],
                        "value": value,
                        "rationale": (
                            "; ".join(b["detail"] for b in s["blockers"]) or "no blocker"
                            if field == "blockers"
                            else s["rationale"][field]
                        ),
                    }
                    for s, value in zip(summaries, values, strict=True)
                ],
            }
        )
    return differences


# ------------------------------------------------------------------ eligibility and the gate


def _blockers(rec: dict, warnings: list[str], analysts: list[dict]) -> list[dict]:
    found = []
    refusal = policy.refusal_before_approval(rec, "convert")
    if refusal is not None:
        why = ", ".join(rec["rights"]["reasons"]) or "none"
        detail = (
            f"{policy.REFUSALS[refusal]} (origin {rec['origin']}; rights "
            f"{rec['rights']['status']}: {why})"
        )
        found.append({"category": "rights", "code": refusal, "detail": detail})
    for warning in SAFETY_WARNINGS:
        if warning in warnings:
            found.append(
                {"category": "safety", "code": warning, "detail": f"the scan found {warning}"}
            )
    return found + analysts


def _authorized(rec: dict, approvals_store, now: datetime) -> str | None:
    """None if an analysis of this skill may be accepted, else the gate's reason."""
    decision = policy.authorize(rec, "analyze", approvals_store, now)
    if decision["allowed"] or decision["reason"] == "approval_used":
        return None
    return decision["reason"]


# ------------------------------------------------------------------ the result


def _empty_analysis() -> dict:
    return {
        "status": "not_provided", "count": 0, "agreement": None, "review_required": False,
        "flags": [], "analysts": [], "units": None,
    }  # fmt: skip


def _record(rec, skill, docs, frequency, approvals_store, now) -> dict:
    sid = rec["skill_id"]
    out = {
        "skill_id": sid,
        "scope": rec["storage"]["scope"],
        "origin": rec["origin"],
        "display_type": None,
        "technical_type": None,
        "type_reasons": [],
        "eligibility": {"status": "eligible", "blockers": []},
        "analysis": _empty_analysis(),
        "score": None,
        "rank": None,
        "order_certain": None,
        "not_ranked_reason": None,
        "differences": [],
        "techniques": [],
        "remaining_ai_judgment": [],
    }
    if rec["exclusion"] is not None:
        if docs:
            raise NotAccepted(sid, "excluded")
        out["eligibility"]["status"] = "excluded"
        out["display_type"] = "excluded"
        out["not_ranked_reason"] = "excluded"
        return out
    summaries = []
    if docs:
        reason = _authorized(rec, approvals_store, now)
        if reason is not None:
            raise NotAccepted(sid, reason)
        for document in docs:
            if document["source_hash"] != rec["source_hash"]:
                raise NotAccepted(sid, "analysis_stale")
            analysis.check_files(document, skill.get("files") or [])
        summaries = [summarize(d) for d in docs]
    differences = compare(summaries) if len(summaries) > 1 else []
    disagree = bool(differences)
    chosen = None if disagree or not summaries else summaries[0]
    flags = ["claimed_type_differs"] if any(s["claim_differs"] for s in summaries) else []

    out["eligibility"]["blockers"] = _blockers(
        rec, skill.get("warnings") or [], chosen["blockers"] if chosen else []
    )
    held = bool(out["eligibility"]["blockers"])
    out["eligibility"]["status"] = "held" if held else "eligible"
    review = disagree or bool(flags)
    if summaries:
        out["analysis"] = {
            "status": "review_required" if disagree else "accepted",
            "count": len(summaries),
            "agreement": "disagree" if disagree else ("single" if len(summaries) == 1 else "agree"),
            "review_required": review,
            "flags": flags,
            "analysts": [{"kind": s["analyst_kind"], "label": s["analyst"]} for s in summaries],
            "units": None if disagree else summaries[0]["units"],
        }
        out["differences"] = differences
    if chosen is not None:
        out["technical_type"] = chosen["technical_type"]
        out["type_reasons"] = chosen["type_reasons"]
        out["techniques"] = chosen["techniques"]
        out["remaining_ai_judgment"] = chosen["remaining"]
        out["score"] = score(
            determinism=chosen["determinism"],
            effect=chosen["effect"],
            verifiability=chosen["verifiability"],
            maintainability=chosen["maintainability"],
            frequency=frequency,
        )
    if held:
        out["display_type"] = "D"
    elif chosen is not None:
        out["display_type"] = chosen["technical_type"]
    out["not_ranked_reason"] = _unranked_reason(out, bool(summaries), held, review)
    return out


def _unranked_reason(out: dict, analysed: bool, held: bool, review: bool) -> str | None:
    if held:
        return "held"
    if not analysed:
        return "not_analyzed"
    if review:
        return "review_required"
    if out["technical_type"] == "C":
        return "type_c"
    if out["score"]["band"] == "hold":
        return "below_threshold"
    return None


def _rank(records: list[dict]) -> list[str]:
    candidates = [r for r in records if r["not_ranked_reason"] is None]
    candidates.sort(key=lambda r: (-r["score"]["min"], -r["score"]["max"], r["skill_id"]))
    for index, rec in enumerate(candidates):
        rec["rank"] = index + 1
        lower = candidates[index + 1 :]
        rec["order_certain"] = all(rec["score"]["min"] >= o["score"]["max"] for o in lower)
    return [r["skill_id"] for r in candidates]


def _count(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def compact(result: dict) -> dict:
    """The form ``classify`` prints as JSON, so a whole installation fits in 16 KiB (N05).

    A skill without an analysis keeps only what is decided about it; its empty lists and null
    scores are left out. The policy's own blockers (rights, safety) keep their code but not
    the explanation (docs/specs/classification.md has it); an analyst's blocker keeps its text.
    """
    skills = []
    for rec in result["skills"]:
        entry = dict(rec)
        entry["eligibility"] = {
            "status": rec["eligibility"]["status"],
            "blockers": [
                b if b["code"].startswith("analyst_") else
                {"category": b["category"], "code": b["code"]}
                for b in rec["eligibility"]["blockers"]
            ],
        }  # fmt: skip
        if rec["analysis"]["count"] == 0:
            for key in ("type_reasons", "order_certain", "differences", "techniques",
                        "remaining_ai_judgment"):  # fmt: skip
                del entry[key]
            entry["analysis"] = {"status": "not_provided"}
        skills.append(entry)
    return result | {"skills": skills}


def build(
    report: dict,
    declarations_store: declarations.Store,
    approvals_store: declarations.Store,
    now: datetime,
    analyses=(),
    frequencies: dict[str, int | None] | None = None,
    only: set[str] | None = None,
) -> dict:
    """Classify the skills of an inventory ``report``; ``analyses`` are parsed documents.

    Raises ``NotAccepted`` (an analysis or a frequency that cannot be used) or
    ``analysis.AnalysisError`` (a reference to a file the skill does not have).
    """
    frequencies = frequencies or {}
    skills = {s["skill_id"]: s for s in report["skills"]}
    grouped: dict[str, list[dict]] = {}
    for document in analyses:
        grouped.setdefault(document["skill_id"], []).append(document)
    for sid in [*grouped, *frequencies]:
        if sid not in skills:
            raise NotAccepted(sid, "unknown_skill")
        if only is not None and sid not in only:
            raise NotAccepted(sid, "not_selected")
    for sid, docs in grouped.items():
        if len(docs) > MAX_ANALYSES_PER_SKILL:
            raise NotAccepted(sid, "too_many_analyses")
    result = policy.build(report, declarations_store, approvals_store, now, only)
    records = [
        _record(
            rec, skills[rec["skill_id"]], grouped.get(rec["skill_id"], []),
            frequencies.get(rec["skill_id"]), approvals_store, now,
        )
        for rec in result["skills"]
    ]  # fmt: skip
    ranking = _rank(records)
    return {
        "schema_version": SCHEMA_VERSION,
        "scan_id": result["scan_id"],
        "tool": result["tool"],
        "store": result["store"],
        "approvals": result["approvals"],
        "coverage": result["coverage"],
        "skills": records,
        "ranking": ranking,
        "counts": {
            "skills": len(records),
            "by_display_type": _count(r["display_type"] or "none" for r in records),
            "analyzed": sum(1 for r in records if r["analysis"]["count"]),
            "review_required": sum(1 for r in records if r["analysis"]["review_required"]),
            "ranked": len(ranking),
        },
        "not_collected": list(NOT_COLLECTED),
    }
