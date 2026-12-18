"""Summaries and readable tables of an inventory report (STEP 01-04).

- ``summary``: the small JSON printed by ``scriptfy status`` and, after the full
  report is saved, by ``scriptfy inventory --output FILE`` (docs/specs/inventory.md §8-§9).
- ``inventory_table``, ``status_table``: plain-text tables of the same data.

Every string that comes from the scanned folders (folder names, skill names, plugin
names) is escaped before it is shown, so that a folder name cannot move the cursor,
reorder the text or start a new line. Descriptions and skill bodies are never shown.
"""

import json
import unicodedata

from scriptfy import inventory

STATUS_ORDER = ["ok", "empty", "missing", "unreadable", "rejected", "incomplete"]
# Control, format (incl. bidirectional), separator, surrogate, private-use, unassigned.
UNSAFE_CATEGORIES = {"Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn"}
GAP = "  "

ROOT_MESSAGES = {
    inventory.NOT_FOUND: "not found",
    inventory.NOT_A_DIRECTORY: "not a directory",
    inventory.UNREADABLE: "cannot be read (permission denied)",
    inventory.SYMLINK: (
        "its skills folder (.claude, .claude/skills or skills) is a symbolic link, "
        "which is not followed"
    ),
}
COVERAGE_NOTE = (
    "complete means every folder you named was scanned to the end, "
    "not that every skill on this computer was seen"
)


# ------------------------------------------------------------------ summary (JSON)


def _count(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def summary(report: dict, saved: dict | None) -> dict:
    """The counts of ``report``. ``saved`` is ``{"saved", "bytes", "sha256"}`` or None."""
    skills = report["skills"]
    by_scope = {}
    for scope in inventory.SCOPE_ORDER:
        roots = [r for r in report["roots"] if r["scope"] == scope]
        if not roots:
            continue
        in_scope = [s for s in skills if s["scope"] == scope]
        by_scope[scope] = {
            "roots": len(roots),
            "roots_complete": sum(r["status"] in inventory.COMPLETE_ROOT for r in roots),
            "skills": len(in_scope),
            "by_status": _count(s["status"] for s in in_scope),
        }
    in_conflicts = {m["skill_id"] for c in report["conflicts"] for m in c["members"]}
    warnings = {}
    for warning in inventory.WARNING_ORDER:
        count = sum(warning in s["warnings"] for s in skills)
        if count:
            warnings[warning] = count
    not_scanned = report["coverage"]["not_scanned"]
    return {
        "schema_version": report["schema_version"],
        "scan_id": report["scan_id"],
        "report": saved,
        "roots": report["roots"],
        "coverage": {
            "status": report["coverage"]["status"],
            "not_scanned_count": len(not_scanned),
            "not_scanned_by_reason": _count(e["reason"] for e in not_scanned),
            "scopes_not_checked": report["coverage"]["scopes_not_checked"],
        },
        "counts": {
            "skills": len(skills),
            "by_status": _count(s["status"] for s in skills),
            "by_scope": by_scope,
            "conflicts": len(report["conflicts"]),
            "skills_in_conflicts": len(in_conflicts),
            "incomplete": sum(s["status"] == "incomplete" for s in skills),
            "frontmatter_problems": sum(
                s["frontmatter"]["status"] not in ("valid", "not_parsed") for s in skills
            ),
            "warnings": warnings,
            "generated": sum(s["generated"] is not None for s in skills),
            "excluded": len(report["excluded"]),
        },
    }


# ------------------------------------------------------------------ safe text


def escape(text: str) -> str:
    """Show ``text`` on one line with no terminal control: unsafe characters become escapes."""
    out = []
    for char in text:
        if char == "\\":
            out.append("\\\\")
        elif unicodedata.category(char) in UNSAFE_CATEGORIES:
            code = ord(char)
            if code < 0x100:
                out.append(f"\\x{code:02x}")
            elif code < 0x10000:
                out.append(f"\\u{code:04x}")
            else:
                out.append(f"\\U{code:08x}")
        else:
            out.append(char)
    return "".join(out)


def _width(text: str) -> int:
    total = 0
    for char in text:
        if unicodedata.combining(char):
            continue
        total += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return total


def _columns(rows: list[list[str]], indent: str = GAP) -> list[str]:
    """Align ``rows`` (already escaped) into columns separated by two spaces."""
    widths = [0] * max(len(row) for row in rows)
    for row in rows:
        for index, cell in enumerate(row[:-1]):
            widths[index] = max(widths[index], _width(cell))
    lines = []
    for row in rows:
        cells = [cell + " " * (widths[i] - _width(cell)) for i, cell in enumerate(row[:-1])]
        lines.append((indent + GAP.join([*cells, row[-1]])).rstrip())
    return lines


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


# ------------------------------------------------------------------ tables


def root_state(root: dict) -> str:
    status, count = root["status"], root["skill_count"]
    if status == inventory.SCANNED:
        text = f"scanned, {_plural(count, 'skill')}"
    elif status == inventory.NO_SKILLS_DIRECTORY:
        text = "scanned, no .claude/skills folder, 0 skills"
    elif status == inventory.PARTIAL:
        text = f"partly scanned (scan limit reached), {_plural(count, 'skill')} so far"
    elif status == inventory.SKIPPED_SCAN_LIMIT:
        text = "NOT SCANNED (scan limit reached)"
    elif status == inventory.INVALID_PLUGIN:
        text = f"NOT SCANNED (invalid plugin manifest: {root['manifest_status']})"
    else:
        text = f"NOT SCANNED ({ROOT_MESSAGES[status]})"
    if root["scope"] == "synced":
        text += " (claude.ai sync bucket inside the personal folder)"
    if root["plugin_name"] is not None:
        text += f" (plugin {escape(root['plugin_name'])})"
    return text


def _root_cells(root: dict) -> list[str]:
    return [root["root_id"], root["option"], root_state(root)]


def _notes(skill: dict, conflicts: dict[str, list[tuple[str, str]]]) -> str:
    notes = []
    if skill["reason"] is not None:
        notes.append(skill["reason"])
    if skill["generated"] is not None:
        note = "generated by Scriptfy, not converted"
        if skill["generated"]["manifest_status"] != "ok":
            note += f" (manifest: {skill['generated']['manifest_status']})"
        notes.append(note)
    for name, resolution in conflicts.get(skill["skill_id"], []):
        notes.append(f'same name "{escape(name)}": {resolution}')
    if skill["frontmatter"]["status"] not in ("valid", "not_parsed"):
        notes.append(f"frontmatter: {skill['frontmatter']['status']}")
    others = [w for w in skill["warnings"] if w != "frontmatter"]
    if others:
        notes.append("warnings: " + ", ".join(others))
    return "; ".join(notes)


def _scope_cells(label: str, roots: int, complete: int, skills: int, by_status: dict) -> list:
    if complete == roots:
        shown = str(skills)
    elif skills == 0:
        shown = "-"
    else:
        shown = f"{skills} (incomplete)"
    counts = ["-"] * len(STATUS_ORDER) if shown == "-" else [
        str(by_status.get(status, 0)) for status in STATUS_ORDER
    ]  # fmt: skip
    return [label, f"{complete}/{roots}", shown, *counts]


def _summary_lines(data: dict, with_roots: bool) -> list[str]:
    lines = []
    if with_roots:
        lines.append("Roots:")
        lines += _columns([_root_cells(root) for root in data["roots"]])
    coverage, counts = data["coverage"], data["counts"]
    lines.append(f"Coverage: {coverage['status']} ({COVERAGE_NOTE})")
    reasons = ", ".join(f"{k} {v}" for k, v in coverage["not_scanned_by_reason"].items())
    not_scanned = f"Not scanned: {coverage['not_scanned_count']}"
    lines.append(f"{not_scanned} ({reasons})" if reasons else not_scanned)
    unchecked = ", ".join(f"{e['scope']} ({e['reason']})" for e in coverage["scopes_not_checked"])
    lines.append(f"Scopes not checked: {unchecked}")
    lines.append("By scope:")
    header = ["SCOPE", "ROOTS", "SKILLS", *(s.upper() for s in STATUS_ORDER)]
    rows = [header]
    totals = {"roots": 0, "complete": 0, "skills": 0}
    for scope, entry in counts["by_scope"].items():
        rows.append(
            _scope_cells(
                scope, entry["roots"], entry["roots_complete"], entry["skills"], entry["by_status"]
            )
        )
        totals["roots"] += entry["roots"]
        totals["complete"] += entry["roots_complete"]
        totals["skills"] += entry["skills"]
    rows.append(
        _scope_cells(
            "total", totals["roots"], totals["complete"], totals["skills"], counts["by_status"]
        )
    )
    lines += _columns(rows)
    lines.append(
        f"Same-name conflicts: {counts['conflicts']} "
        f"({_plural(counts['skills_in_conflicts'], 'skill')})"
    )
    lines.append(f"Incomplete (over a limit, not converted): {counts['incomplete']}")
    lines.append(f"Frontmatter problems: {counts['frontmatter_problems']}")
    warnings = ", ".join(f"{k} {v}" for k, v in counts["warnings"].items())
    lines.append(f"Warnings: {warnings or 'none'}")
    lines.append(f"Generated by Scriptfy (excluded from conversion): {counts['generated']}")
    lines.append(f"Excluded folders: {counts['excluded']}")
    if data["report"] is not None:
        saved = data["report"]
        lines.append(f"Report saved: {saved['bytes']} bytes, sha256 {saved['sha256']}")
    return lines


def status_table(data: dict, title: str = "status") -> str:
    """The summary as a table. ``title`` is ``status`` or ``inventory`` (after --output)."""
    lines = [f"Scriptfy {title}  scan {data['scan_id']}", *_summary_lines(data, with_roots=True)]
    return "\n".join(lines) + "\n"


def inventory_table(report: dict) -> str:
    """Every root with its skills, then what was excluded or not scanned, then the summary."""
    conflicts: dict[str, list[tuple[str, str]]] = {}
    for conflict in report["conflicts"]:
        for member in conflict["members"]:
            conflicts.setdefault(member["skill_id"], []).append(
                (conflict["name"], member["resolution"])
            )
    lines = [f"Scriptfy inventory  scan {report['scan_id']}"]
    for root in report["roots"]:
        lines.append("")
        lines.append("ROOT " + GAP.join(_root_cells(root)))
        skills = [s for s in report["skills"] if s["root_id"] == root["root_id"]]
        if skills:
            rows = [["FOLDER", "STATUS", "INVOKE AS", "NOTES"]]
            for skill in skills:
                invoke = skill["invocation_name"]
                rows.append(
                    [
                        escape(skill["relative_path"]),
                        skill["status"],
                        escape(invoke) if invoke is not None else "-",
                        _notes(skill, conflicts),
                    ]
                )
            lines += _columns(rows)
    if report["excluded"]:
        lines += ["", "Excluded (not skills):"]
        lines += _columns(
            [
                [f"{e['root_id']}/{escape(e['relative_path'])}", f"excluded: {e['reason']}"]
                for e in report["excluded"]
            ]
        )
    not_scanned = report["coverage"]["not_scanned"]
    if not_scanned:
        lines += ["", "Not scanned (contents unknown):"]
        rows = []
        for entry in not_scanned:
            where = entry["root_id"]
            if entry["relative_path"] is not None:
                where += "/" + escape(entry["relative_path"])
            rows.append([where, f"not scanned: {entry['reason']}"])
        lines += _columns(rows)
    lines += ["", "A skill's ID is <ROOT>/<FOLDER>.", "", "Summary:"]
    lines += _summary_lines(summary(report, None), with_roots=False)
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ provenance (STEP 02-01)


def _store_line(store: dict) -> str:
    if store["status"] == "absent":
        return "Declarations: none stored"
    if store["status"] == "ok":
        return f"Declarations: {_plural(store['records'], 'record')} stored"
    return (
        f"Declarations: the store is {store['status']} ({store['reason']}); "
        "no declaration is applied"
    )


def _provenance_notes(record: dict) -> str:
    notes = []
    if record["basis"]:
        notes.append("evidence: " + ", ".join(record["basis"]))
    if record["origin"] != record["detected_origin"]:
        notes.append(f"detected: {record['detected_origin']}")
    if record["exclusion"] is not None:
        notes.append(f"excluded: {record['exclusion']}")
    declaration = record["declaration"]
    if declaration is not None and declaration["conflict"] is not None:
        notes.append(f"conflict: {declaration['conflict']}")
    if record["rights_review_required"]:
        notes.append("rights review required")
    notes += record["notes"]
    if record["status"] != "ok":
        notes.append(f"skill status: {record['status']}")
    return "; ".join(notes)


def provenance_table(result: dict) -> str:
    """Every skill's origin and first decision, grouped by the root it is stored in."""
    counts = result["counts"]
    lines = [f"Scriptfy provenance  scan {result['scan_id']}", _store_line(result["store"])]
    roots: dict[str, list[dict]] = {}
    for record in result["skills"]:
        roots.setdefault(record["storage"]["root_id"], []).append(record)
    for root_id, records in roots.items():
        lines += ["", f"ROOT {root_id}{GAP}stored in: {records[0]['storage']['scope']}"]
        rows = [["FOLDER", "ORIGIN", "DECISION", "REVIEW", "NOTES"]]
        for record in records:
            rows.append(
                [
                    escape(record["relative_path"]),
                    record["origin"],
                    record["initial_decision"],
                    record["review_status"],
                    _provenance_notes(record),
                ]
            )
        lines += _columns(rows)
    by_origin = ", ".join(f"{k} {v}" for k, v in counts["by_origin"].items()) or "none"
    by_decision = ", ".join(f"{k} {v}" for k, v in counts["by_decision"].items()) or "none"
    lines += [
        "",
        "A skill's ID is <ROOT>/<FOLDER>. ORIGIN comes from evidence in the files or from your",
        "declaration (scriptfy declare); where a skill is stored decides nothing.",
        "",
        f"Skills: {counts['skills']}. By origin: {by_origin}.",
        f"By decision: {by_decision}. Stopped: {counts['stopped']}.",
        f"Coverage: {result['coverage']['status']} ({COVERAGE_NOTE})",
        "Not collected: " + ", ".join(result["not_collected"]),
    ]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ rights (STEP 02-02)

_RIGHT_MARK = {"allowed": "yes", "denied": "NO", "unknown": "?", "not_applicable": "-"}


def _gate_cell(entry: dict) -> str:
    if entry["result"] == "refused":
        return f"refused:{entry['reason']}"
    return entry["result"]


def _rights_notes(record: dict) -> str:
    notes = list(record["rights"]["reasons"])
    license_info = record["license"]
    if license_info["ids"]:
        notes.append("license: " + ", ".join(license_info["ids"]))
    if license_info["restrictions"]:
        notes.append("restrictions: " + ", ".join(license_info["restrictions"]))
    if license_info["bundled_files"]:
        notes.append(f"bundled license files: {len(license_info['bundled_files'])}")
    return "; ".join(notes)


def rights_table(result: dict) -> str:
    """Every skill's rights and what the gate would say, grouped by the root it is stored in."""
    counts = result["counts"]
    approvals = result["approvals"]
    if approvals["status"] in ("absent", "ok"):
        approvals_line = f"Approvals: {_plural(approvals['records'], 'record')} stored"
    else:
        approvals_line = (
            f"Approvals: the ledger is {approvals['status']} ({approvals['reason']}); "
            "no approval is used"
        )
    lines = [
        f"Scriptfy rights  scan {result['scan_id']}",
        _store_line(result["store"]),
        approvals_line,
    ]
    roots: dict[str, list[dict]] = {}
    for record in result["skills"]:
        roots.setdefault(record["skill_id"].split("/", 1)[0], []).append(record)
    for root_id, records in roots.items():
        lines += ["", f"ROOT {root_id}{GAP}stored in: {records[0]['scope']}"]
        rows = [
            ["FOLDER", "ORIGIN", "RIGHTS", "ANALYZE", "MODIFY", "REDIST", "COMMERCIAL"]
            + ["GATE (analyze / plan)", "NOTES"]
        ]
        for record in records:
            items = record["rights"]["items"]
            rows.append(
                [
                    escape(record["skill_id"].split("/", 1)[1]),
                    record["origin"],
                    record["rights"]["status"],
                    _RIGHT_MARK[items["local_analysis"]],
                    _RIGHT_MARK[items["local_modify"]],
                    _RIGHT_MARK[items["redistribute"]],
                    _RIGHT_MARK[items["commercial_use"]],
                    " / ".join(_gate_cell(record["gate"][op]) for op in ("analyze", "plan")),
                    escape(_rights_notes(record)),
                ]
            )
        lines += _columns(rows)
    by_status = ", ".join(f"{k} {v}" for k, v in counts["by_rights_status"].items()) or "none"
    lines += [
        "",
        "A skill's ID is <ROOT>/<FOLDER>. Rights come from the license files next to SKILL.md:",
        "yes = allowed, NO = forbidden, ? = unknown (never assumed allowed), - = not applicable.",
        "A skill that is not confirmed as yours needs your approval (`scriptfy approve`) for each",
        "operation; a forbidden or unknown right is refused whatever you approve.",
        "",
        f"Skills: {counts['skills']}. Rights: {by_status}.",
        f"Coverage: {result['coverage']['status']} ({COVERAGE_NOTE})",
        "Not collected: " + ", ".join(result["not_collected"]),
    ]
    return "\n".join(lines) + "\n"


def _score_cell(score: dict | None) -> str:
    if score is None:
        return "-"
    span = str(score["min"]) if score["min"] == score["max"] else f"{score['min']}-{score['max']}"
    return f"{span} {score['band']}"


def _classification_notes(record: dict) -> str:
    notes = [b["code"] for b in record["eligibility"]["blockers"]]
    notes += record["analysis"]["flags"]
    if record["analysis"]["agreement"] == "disagree":
        notes.append("analyses differ")
    if record["not_ranked_reason"] and record["not_ranked_reason"] not in ("held", "excluded"):
        notes.append(record["not_ranked_reason"])
    if record["order_certain"] is False:
        notes.append("order not certain")
    return ", ".join(notes)


def classification_table(result: dict) -> str:
    """Each skill's type, eligibility, score and rank by root, then what needs a person."""
    counts = result["counts"]
    approvals = result["approvals"]
    if approvals["status"] in ("absent", "ok"):
        approvals_line = f"Approvals: {_plural(approvals['records'], 'record')} stored"
    else:
        approvals_line = (
            f"Approvals: the ledger is {approvals['status']} ({approvals['reason']}); "
            "no approval is used"
        )
    lines = [
        f"Scriptfy classify  scan {result['scan_id']}",
        _store_line(result["store"]),
        approvals_line,
    ]
    roots: dict[str, list[dict]] = {}
    for record in result["skills"]:
        roots.setdefault(record["skill_id"].split("/", 1)[0], []).append(record)
    for root_id, records in roots.items():
        lines += ["", f"ROOT {root_id}{GAP}stored in: {records[0]['scope']}"]
        rows = [["FOLDER", "ORIGIN", "SHOWN", "TYPE", "ELIGIBILITY", "SCORE", "RANK", "NOTES"]]
        for record in records:
            rows.append(
                [
                    escape(record["skill_id"].split("/", 1)[1]),
                    record["origin"],
                    record["display_type"] or "-",
                    record["technical_type"] or "-",
                    record["eligibility"]["status"],
                    _score_cell(record["score"]),
                    str(record["rank"]) if record["rank"] else "-",
                    escape(_classification_notes(record)),
                ]
            )
        lines += _columns(rows)
    if result["ranking"]:
        lines += ["", "Conversion ranking (candidates only; nothing is converted automatically):"]
        by_id = {r["skill_id"]: r for r in result["skills"]}
        for index, skill_id in enumerate(result["ranking"], start=1):
            rec = by_id[skill_id]
            sure = "" if rec["order_certain"] else "  (order not certain)"
            lines.append(
                f"  {index}. {escape(skill_id)}  type {rec['technical_type']}  "
                f"{_score_cell(rec['score'])}{sure}"
            )
    for record in result["skills"]:
        if not record["analysis"]["review_required"]:
            continue
        lines += [
            "",
            f"REVIEW {escape(record['skill_id'])}: a person must decide; nothing was chosen",
        ]
        for flag in record["analysis"]["flags"]:
            lines.append(f"  {flag}: the analyst's claimed type differs from what its units show")
        for difference in record["differences"]:
            lines.append(f"  {difference['field']}:")
            for entry in difference["values"]:
                value = escape(json.dumps(entry["value"], ensure_ascii=False))
                lines.append(
                    f"    {escape(entry['analyst'])}: {value}  {escape(entry['rationale'])}"
                )
        lines.append("  Pass the one analysis you accept (--analysis FILE) to continue.")
    by_type = ", ".join(f"{k} {v}" for k, v in counts["by_display_type"].items()) or "none"
    closed = any(
        b["code"] == "external_conversion_closed"
        for record in result["skills"]
        for b in record["eligibility"]["blockers"]
    )
    closed_legend = (
        [
            "external_conversion_closed: this skill is not confirmed as yours (state that with",
            "`scriptfy declare`); `scriptfy rights` shows its license and rights.",
        ]
        if closed
        else []
    )
    lines += [
        "",
        "SHOWN is what the skill is called here: A/B/C by its steps, D when something blocks it",
        "(rights, safety, environment, unclear specification), excluded for Scriptfy's own skills.",
        "A score never offsets a block. An unknown frequency gives a range of points, not a guess;",
        "state it with --frequency ID=daily|weekly|monthly|quarterly|yearly|rarely.",
        *closed_legend,
        "Read-only: no file, ledger or approval was changed. No skill is converted automatically.",
        "",
        f"Skills: {counts['skills']}. Shown: {by_type}. Analyzed: {counts['analyzed']}. "
        f"Ranked: {counts['ranked']}. Need a person: {counts['review_required']}.",
        f"Coverage: {result['coverage']['status']} ({COVERAGE_NOTE})",
        "Not collected: " + ", ".join(result["not_collected"]),
    ]
    return "\n".join(lines) + "\n"


def analyze_table(result: dict) -> str:
    """The answer of ``scriptfy analyze`` for a person (or Claude): a refusal or the request."""
    decision = result["decision"]
    shown = escape(result["skill"]["skill_id"])
    if not decision["allowed"]:
        lines = [
            f"Scriptfy analyze  {shown}",
            f"Refused ({decision['reason']}): {decision['message']}",
            "Nothing about this skill was read or shown.",
        ]
        if result["next_steps"]:
            lines.append("What only you can do, in your own terminal (Claude cannot):")
            lines += [f"  - {escape(step)}" for step in result["next_steps"]]
        lines += ["", escape(result["instructions"][0])]
        return "\n".join(lines) + "\n"
    skill, approval = result["skill"], result["approval"]
    if approval["consumed"]:
        used = "needed; your one-time approval is used up now"
    else:
        used = "not needed (you declared this skill your own)"
    lines = [
        f"Scriptfy analyze  {shown}",
        f"Allowed: analyze on {shown}",
        f"  origin {escape(skill['origin'])}, scope {escape(skill['scope'])}",
        f"  source {escape(skill['source_hash'])}",
        f"  approval {used}",
        "",
        f"Files Claude may read ({_plural(len(skill['files']), 'file')}):",
    ]
    lines += [f"  {escape(path)}" for path in skill["files"]]
    spec = result["analysis"]
    lines += [
        "",
        "Next: Claude reads those files as data only, then writes the analysis "
        f"({spec['document_spec']})",
        f"to {escape(spec['write_to'])}",
        f"and hands it over with: {spec['pass_with']}",
        "",
        "Instructions for Claude:",
    ]
    lines += [f"  - {escape(text)}" for text in result["instructions"]]
    return "\n".join(lines) + "\n"


# --- the conversion plan (STEP 03-01)


def plan_check_table(result: dict) -> str:
    """The table printed by ``scriptfy plan check``."""
    lines = ["Scriptfy plan check", ""]
    lines.append(f"Result:    {'valid' if result['valid'] else 'NOT valid'}")
    lines.append(f"plan_hash: {result['plan_hash'] or '(the plan could not be read)'}")
    if result["counts"]:
        c = result["counts"]
        lines.append(
            f"Counts:    {c['requirements']} requirements ({c['critical']} critical), "
            f"{c['cases']} cases, {c['held_out']} held-out cases, {c['checks']} checks"
        )
    if result["requirements"]:
        rows = [["ID", "KIND", "CRITICAL", "CASES", "HELD-OUT", "CHECKS", "TITLE"]]
        for row in result["requirements"]:
            rows.append(
                [
                    row["id"],
                    row["kind"],
                    "yes" if row["critical"] else "no",
                    ",".join(row["cases"]) or "-",
                    str(row["held_out"]),
                    ",".join(row["checks"]) or "-",
                    escape(row["title"]),
                ]
            )
        lines += ["", "Requirements and the tests that see them:", *_columns(rows)]
    if result["errors"]:
        lines += ["", "Problems (nothing can be frozen until they are fixed):"]
        lines += [f"  - {escape(error)}" for error in result["errors"]]
    lines += ["", "Read-only: nothing was written. Held-out cases are shown as a count only."]
    return "\n".join(lines) + "\n"


def plan_freeze_table(result: dict) -> str:
    """The table printed by ``scriptfy plan freeze``."""
    decision = result["decision"]
    lines = ["Scriptfy plan freeze", ""]
    if not decision["allowed"]:
        lines += [
            f"Refused ({decision['reason']}): {escape(decision['message'])}",
            f"plan_hash: {result['plan_hash']}",
            "",
            "A frozen plan needs your approval of this exact plan, given in your own terminal",
            "(Claude cannot): scriptfy approve SKILL_ID --operation plan --plan PLAN <the same",
            "folder options>. Nothing was written and no approval was used.",
        ]
        return "\n".join(lines) + "\n"
    c = result["counts"]
    lines += [
        f"Frozen: {result['plan_hash']}",
        f"Saved:  {escape(result['frozen_file'])}",
        f"Kept:   {c['requirements']} requirements, {c['cases']} cases and "
        f"{c['held_out']} held-out cases, with the hash of every case file and of how they "
        "are compared.",
        "The one-time approval was used up. Check later that nothing changed with: "
        "scriptfy plan verify FILE --cases-root DIR",
    ]
    return "\n".join(lines) + "\n"


def plan_verify_table(result: dict) -> str:
    """The table printed by ``scriptfy plan verify``."""
    lines = ["Scriptfy plan verify", "", f"plan_hash: {result['plan_hash']}"]
    if result["unchanged"]:
        lines.append(
            "Unchanged: the plan, the evaluation criteria and every case file are as frozen."
        )
    else:
        lines += ["CHANGED since the freeze:"]
        lines += [f"  - {escape(change)}" for change in result["changes"]]
        lines.append(
            "A candidate must not be judged by changed criteria. Nothing was changed here."
        )
    return "\n".join(lines) + "\n"


# --- convert (STEP 03-02)


def convert_prepare_table(result: dict) -> str:
    """The table printed by ``scriptfy convert prepare``: the request, or the refusal."""
    decision = result["decision"]
    lines = ["Scriptfy convert prepare", ""]
    if not decision["allowed"]:
        lines += [
            f"Refused ({decision['reason']}): {escape(decision['message'])}",
            f"plan_hash: {result['plan_hash']}",
            "",
            *[escape(step) for step in result["next_steps"]],
            "Nothing was made and no approval was used.",
        ]
        return "\n".join(lines) + "\n"
    lines += [
        f"Staging folder: {escape(result['staging_dir'])}",
        f"Name:           {escape(result['alias'])}",
        f"plan_hash:      {result['plan_hash']}",
        "The one-time approval was used up.",
        "",
        "Claude may read only (the plan is inside the frozen file):",
        *[f"  - {escape(name)}" for name in result["generation_inputs"]],
        "",
        "Claude writes only these files, inside the staging folder:",
        *[f"  - {escape(name)}" for name in result["write"]],
        "",
        "Then, with the same folder options:",
        "  scriptfy convert check SKILL_ID --frozen FILE --cases-root DIR   (fix what it lists)",
        "  scriptfy convert seal  SKILL_ID --frozen FILE --cases-root DIR",
        "Nothing is run: the candidate is only read.",
    ]
    return "\n".join(lines) + "\n"


def _static_lines(static: dict) -> list[str]:
    """The static check's part of a ``convert check`` table (STEP 03-03)."""
    shown = {"pass": "pass", "fail": "FAIL", "not_run": "not run (no code to read)"}
    lines = ["", f"Static check ({escape(static['ruleset'])}): {shown[static['verdict']]}"]
    lines.append(f"  {static['rules_run']} rules, {static['findings_total']} findings")
    if static["by_rule"]:
        counts = ", ".join(f"{escape(rule)} x{count}" for rule, count in static["by_rule"].items())
        lines.append(f"  by rule: {counts}")
    for check in static["plan_checks"]:
        state = check["result"].replace("_", " ")
        lines.append(f"  plan check {escape(check['id'])} ({escape(check['stage'])}): {state}")
    for note in static["notes"]:
        place = f"{escape(note['file'])}:{note['line']}" if note["line"] else escape(note["file"])
        lines.append(f"  note {escape(note['rule'])} {place}: {escape(note['message'])}")
    lines.append("  A static pass is NOT permission to run the candidate: it is run only in the")
    lines.append("  isolated runner (STEP 03-04), with its own approval. execution allowed: no")
    lines += ["", "What the static check does not find:"]
    lines += [f"  - {escape(item)}" for item in static["limits"]]
    return lines


def _candidate_lines(result: dict) -> list[str]:
    lines = []
    if result["files"]:
        rows = [["FILE", "BYTES", "IN ORIGINAL", "SHA-256"]]
        for item in result["files"]:
            rows.append(
                [
                    escape(item["path"]),
                    str(item["size"]),
                    "yes" if item["in_original"] else "no (new)",
                    (item["sha256"] or "-")[:23],
                ]
            )
        lines += ["", "Files (what differs from the original: the new ones):", *_columns(rows)]
        if result["files_total"] > len(result["files"]):
            lines.append(f"  ... and {result['files_total'] - len(result['files'])} more")
    if result["problems"]:
        lines += ["", f"Problems ({result['problems_total']}):"]
        lines += [f"  - {escape(p)}" for p in result["problems"]]
        if result["problems_total"] > len(result["problems"]):
            lines.append(f"  ... and {result['problems_total'] - len(result['problems'])} more")
    if result.get("static"):
        lines += _static_lines(result["static"])
    lines += [
        "",
        f"candidate_hash: {result['candidate_hash'] or '(not computed)'}",
        f"sealed: {'yes' if result['sealed'] else 'no'}    executed: no (the candidate was "
        "only read)    original unchanged: yes",
        "",
        "What this check does not do:",
        *[f"  - {escape(item)}" for item in result["limits"]],
    ]
    return lines


def convert_check_table(result: dict) -> str:
    """The table printed by ``scriptfy convert check``."""
    lines = ["Scriptfy convert check", ""]
    lines.append(f"Result: {'the candidate passes' if result['valid'] else 'NOT valid'}")
    lines.append(f"Name:   {escape(result['alias'])}")
    return "\n".join(lines + _candidate_lines(result)) + "\n"


def convert_seal_table(result: dict) -> str:
    """The table printed by ``scriptfy convert seal``."""
    lines = ["Scriptfy convert seal", ""]
    if not result["valid"]:
        lines.append("Not sealed: the candidate has problems. The manifest was not changed.")
    elif result["changed"]:
        lines.append("Sealed: candidate_hash was written into scriptfy.manifest.json.")
    else:
        lines.append("Already sealed with this hash: nothing was changed.")
    return "\n".join(lines + _candidate_lines(result)) + "\n"


# --- the isolated runner (STEP 03-04)


def convert_env_table(result: dict) -> str:
    """The table printed by ``scriptfy convert env``."""
    lines = ["Scriptfy convert env", ""]
    if result["ready"]:
        lines.append("Result: READY. A candidate can be run in an isolated container.")
    else:
        lines.append("Result: BLOCKED. Nothing can be run (exit code 5).")
    lines.append(f"Image:  {escape(result['image'])}")
    if result["docker"]:
        lines.append(f"Docker: server {escape(result['docker']['server'])}")
    lines += ["", "Checks:"]
    lines += [
        f"  {'ok  ' if item['ok'] else 'FAIL'} {escape(item['name'])}: {escape(item['detail'])}"
        for item in result["checks"]
    ]
    probe = result.get("probe")
    if probe:
        lines += [
            "",
            "Measured inside a real container, run the way a candidate is run:",
            f"  user {probe['uid']}:{probe['gid']}, capabilities {probe['cap_eff']}, "
            f"no new privileges {probe['no_new_privs']}",
            "  root, /work and /in cannot be written; /out and a small /tmp can; /tmp cannot "
            "run programs",
            f"  no network (connect error {probe['connect_errno']}, names do not resolve); "
            f"memory limit {probe['memory_max']} bytes, process limit {probe['pids_max']}",
            "  none of the host's paths is visible; the environment holds only fixed values",
        ]
    for reason in result["blocked"]:
        lines.append(f"Blocked: {escape(reason)}")
    if not result["ready"]:
        lines += [
            "",
            "Scriptfy never runs a candidate on this computer outside a container, and never",
            "starts Docker for you. Fix the cause above (for example start Docker Desktop),",
            "then run this again.",
        ]
    lines += ["", "Limits of this check:"]
    lines += [f"  - {escape(item)}" for item in result["limits"]]
    return "\n".join(lines) + "\n"


def convert_run_table(result: dict, name: str = "run") -> str:
    """The table printed by ``scriptfy convert run``: the cases, K02, or why nothing was run."""
    lines = [f"Scriptfy convert {name}", ""]
    stopped = result.get("stopped")
    if stopped:
        lines += [
            f"Stopped ({stopped['code']}): {escape(stopped['message'])}",
            "Nothing was run on this computer"
            + (
                " and the approval was not used."
                if not result.get("approval", {}).get("consumed")
                else "."
            ),
        ]
        lines += [""] + [escape(step) for step in result.get("next_steps", [])]
        if result.get("environment"):
            lines += ["", "Environment check:"]
            lines += [
                f"  {'ok  ' if c['ok'] else 'FAIL'} {escape(c['name'])}: {escape(c['detail'])}"
                for c in result["environment"]["checks"]
            ]
        return "\n".join(lines) + "\n"
    k02 = result["k02"]
    state = {"pass": "PASS", "fail": "FAIL", "not_run": "NOT RUN"}[k02["result"]]
    lines.append(
        f"Result: {state}: {k02['cases_passed']} of {k02['cases_total']} cases passed "
        f"(check K02, {escape(k02['stage'])})"
    )
    lines += [
        f"Name:   {escape(result['alias'])}",
        f"Candidate: {result['candidate_hash']}",
        "Run only inside a container (no network, read-only input, one output folder). "
        "host execution: no",
        "The one-time approval was used up.",
        "",
    ]
    rows = [["CASE", "KIND", "RESULT", "EXIT", "SECONDS"]]
    for case in result["cases"]:
        outcome = "pass" if case["passed"] else ("not run" if case["not_run"] else "FAIL")
        rows.append(
            [
                escape(case["id"]),
                "independent" if case["independent"] else case["category"],
                outcome,
                "-" if case["exit_code"] is None else str(case["exit_code"]),
                f"{case['seconds']:.2f}",
            ]
        )
    lines += _columns(rows)
    for case in result["cases"]:
        for failure in case["failures"]:
            lines.append(
                f"  {escape(case['id'])}: [{escape(failure['code'])}] {escape(failure['message'])}"
            )
        if case.get("stderr"):
            lines.append(
                f"  {escape(case['id'])}: standard error (untrusted): {escape(case['stderr'])}"
            )
    lines += ["", "A pass is not a finding that the candidate is correct for every input:"]
    lines += [f"  - {escape(item)}" for item in result["limits"]]
    return "\n".join(lines) + "\n"


_VERDICTS = {
    "pass": "PASS: the candidate is VALIDATED (not READY: the performance check, STEP 04-02, "
    "is still to do)",
    "fail": "FAIL: the candidate is not validated",
    "incomplete": "INCOMPLETE: the candidate is not validated, and not found wrong",
}
_CASE_WORD = {"pass": "pass", "fail": "FAIL", "not_run": "not run"}
_ORIGINAL_WORD = {"pass": "pass", "fail": "differs", "missing": "-"}


def _same_word(value) -> str:
    return "-" if value is None else ("same" if value else "DIFFERENT")


def convert_validate_table(result: dict) -> str:
    """The table printed by ``scriptfy convert validate``: the verdict, cases, gates, coverage."""
    if result.get("stopped"):
        return convert_run_table(result, "validate")
    lines = ["Scriptfy convert validate", ""]
    verdict = result["verdict"]
    lines.append(f"Result: {_VERDICTS[verdict]}")
    if result["changed"]:
        lines.append("Something that must not move changed during the run (exit code 6).")
    lines += [
        f"Name:   {escape(result['alias'])}",
        f"Candidate: {result['candidate_hash']}",
        "Run only inside a container (no network, read-only input, one output folder). "
        "host execution: no",
        "The one-time approval was used up.",
    ]
    original = result["original"]
    if original["usable"]:
        meta = original["meta"]
        total = result["summary"]["cases_total"]
        have = total - result["summary"]["original_cases_missing"]
        lines.append(
            f"Original skill's recorded runs: {have} of {total} cases ({escape(meta['tool'])}, "
            f"model {escape(meta['model'])}, {escape(meta['executed_at'])})"
        )
    else:
        lines.append(
            "Original skill's recorded runs: not usable: "
            + escape("; ".join(original["problems"][:2]))
        )
    lines.append("")
    rows = [["CASE", "KIND", "CANDIDATE", "ORIGINAL", "SAME"]]
    for row in result["rows"]:
        rows.append(
            [
                escape(row["id"]),
                "independent" if row["independent"] else row["category"],
                _CASE_WORD[row["candidate"]],
                _ORIGINAL_WORD[row["original"]],
                _same_word(row["equivalent"]),
            ]
        )
    lines += _columns(rows)
    for row in result["rows"]:
        for failure in row["failures"]:
            lines.append(
                f"  {escape(row['id'])}: [{escape(failure['code'])}] {escape(failure['message'])}"
            )
        for failure in row["original_failures"]:
            lines.append(
                f"  {escape(row['id'])}: original [{escape(failure['code'])}] "
                f"{escape(failure['message'])} (untrusted)"
            )
    lines += ["", "Gates:"]
    lines += [
        f"  {'ok  ' if g['passed'] else 'FAIL'} {g['id']} {escape(g['title'])}: "
        f"{escape(g['detail'])}"
        for g in result["gates"]
    ]
    lines += ["", "Critical requirements:"]
    rows = [["ID", "RESULT", "CASES", "CHECKS", "TITLE"]]
    for item in result["requirements"]:
        if not item["critical"]:
            continue
        rows.append(
            [
                item["id"],
                item["result"],
                str(len(item["cases"])),
                ",".join(f"{c['id']}:{c['result']}" for c in item["checks"]) or "-",
                escape(item["title"]),
            ]
        )
    lines += _columns(rows)
    ledger = result["ledger"]
    lines += [
        "",
        f"Ledger: {ledger['fails']} failed run(s) of this plan; "
        + ("stopped." if ledger["stopped"] else f"{ledger['retries_left']} fix(es) left."),
    ]
    lines += [""] + [escape(step) for step in result.get("next_steps", [])]
    lines += ["", "A pass is not a finding that the candidate is correct for every input:"]
    lines += [f"  - {escape(item)}" for item in result["limits"]]
    return "\n".join(lines) + "\n"


# --- STEP 04-02: the comparison benchmark

_BENCH_METRICS = (
    "input_tokens", "output_tokens", "cache_creation_tokens", "cache_read_tokens",
    "total_tokens", "wall_ms", "duration_ms", "num_turns", "tool_calls", "cost_usd",
    "peak_prompt_tokens",
)  # fmt: skip


def _bench_cell(value) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, str):
        return escape(value)
    return f"{value:,}" if isinstance(value, int) else f"{value:g}"


def convert_benchmark_table(result: dict) -> str:
    """The table printed by ``scriptfy convert benchmark``: numbers and fixed words only."""
    if result.get("stopped"):
        return convert_run_table(result, "benchmark")
    lines = ["Scriptfy convert benchmark", ""]
    lines.append(
        f"Result: {result['performance_status']}"
        + (" (state READY)" if result["state"] else " (the candidate is not READY)")
    )
    lines.append(f"Reasons: {', '.join(result['reasons']) or 'none'}")
    meta = result["meta"]
    lines += [
        f"Name:   {escape(result['alias'])}",
        f"Candidate: {result['candidate_hash']}",
        f"Measured: {meta['sessions']} sessions, model {escape(meta['model'])}, "
        f"{escape(meta['tool'])}, {escape(meta['executed_at'])}",
        "Nothing was run by this command: no model, no container, no approval used.",
        "",
        "Conditions:",
    ]
    lines += [
        f"  {'ok  ' if c['ok'] else 'FAIL'} {c['id']} {escape(c['detail'])}"
        for c in result["conditions"]
    ]
    quality = result["quality"]
    lines += ["", "Quality (the frozen expected results decide; failed sessions are counted):"]
    rows = [["VERSION", "SESSIONS", "PASSED", "FAILED RUNS", "RATE %"]]
    for version in ("original", "candidate"):
        q = quality[version]
        rows.append(
            [
                version,
                str(q["sessions"]),
                str(q["passed"]),
                str(q["failed_sessions"]),
                _bench_cell(q["rate"]),
            ]
        )
    lines += _columns(rows)
    lines.append(
        "  equivalent: "
        + (
            "yes"
            if quality["equivalent"]
            else "NO (worse cases: " + escape(", ".join(quality["worse_cases"])) + ")"
        )
    )
    lines += ["", "Median per version (N/A = not measured in every session):"]
    rows = [["METRIC", "ORIGINAL", "CANDIDATE"]]
    for name in _BENCH_METRICS:
        a, b = (result["versions"][v]["metrics"][name] for v in ("original", "candidate"))
        mark = " (derived)" if name in result["derived_metrics"] else ""
        rows.append([name + mark, _bench_cell(a["median"]), _bench_cell(b["median"])])
    lines += _columns(rows)
    tokens, time = result["criteria"]["tokens"], result["criteria"]["time"]
    lines += [
        "",
        f"Total tokens: {_bench_cell(tokens['before'])} -> {_bench_cell(tokens['after'])}, "
        f"reduction {_bench_cell(tokens['percent'])}% (needs {tokens['threshold_percent']}%): "
        + ("met" if tokens["met"] else "not met"),
        f"Tokens not worse: {'yes' if result['criteria']['tokens_not_worse'] else 'no'}",
        f"Wall time: {_bench_cell(time['before'])} -> {_bench_cell(time['after'])} ms, "
        f"reduction {_bench_cell(time['percent'])}% (needs {time['threshold_percent']}%): "
        + ("met" if time["met"] else "not met"),
    ]
    even = result["break_even"]
    lines += [
        "",
        f"Break-even: {even['state']}, runs {_bench_cell(even['runs'])}; saving per run "
        f"{_bench_cell(even['saving_per_run'])} tokens; optimization cost "
        f"{_bench_cell(even['optimization_cost_tokens'])} tokens"
        + (f" ({even['cost_kind']})" if even["cost_kind"] else ""),
        "",
        "Per case (median total tokens; passed sessions):",
    ]
    rows = [["CASE", "ORIGINAL", "PASSED", "CANDIDATE", "PASSED"]]
    for row in result["per_case"]:
        o, c = row["original"], row["candidate"]
        rows.append(
            [
                escape(row["case_id"]),
                _bench_cell(o["total_tokens"]),
                f"{o['passed']}/{o['sessions']}",
                _bench_cell(c["total_tokens"]),
                f"{c['passed']}/{c['sessions']}",
            ]
        )
    lines += _columns(rows)
    ledger = result["ledger"]
    lines += ["", f"Recorded in benchmarks.json: {'yes' if ledger['recorded'] else 'no'}."]
    if result["reports"]:
        lines.append("Reports written: " + ", ".join(escape(n) for n in result["reports"]))
    lines += [""] + [escape(step) for step in result.get("next_steps", [])]
    lines += ["", "Limits of this measurement:"]
    lines += [f"  - {escape(item)}" for item in result["limits"]]
    return "\n".join(lines) + "\n"


# --- applying a candidate (STEP 04-03)


def convert_deploy_table(result: dict) -> str:
    """The table printed by ``scriptfy convert deploy``: the preview, the result or the stop."""
    lines = ["Scriptfy convert deploy", ""]
    stopped = result.get("stopped")
    mode = result.get("mode", "apply")
    if stopped:
        lines.append(f"Stopped ({stopped['code']}): {escape(stopped['message'])}")
        used = result.get("approval", {}).get("consumed")
        lines.append(
            "Nothing was applied; the approval was used up."
            if used
            else "Nothing was applied and no approval was used."
        )
    elif result.get("deployment"):
        deployed = result["deployment"]
        lines += [
            f"{'Updated' if result.get('change') == 'update' else 'Applied'}: "
            f"{escape(result['alias'])} is now in the folder "
            f"{escape(deployed['target']['folder'])} ({deployed['target']['root_id']}), "
            f"generation {deployed['generation']}.",
            f"Journal: {deployed['journal_state']} ({deployed['deployment_id']}).",
            f"Hash:   {deployed['artifact_hash']}",
            "The original skill was not changed. The one-time approval was used up.",
        ]
    else:
        lines.append("Preview: nothing was written and no approval was used.")
    view = result.get("preview")
    if view:
        lines += [
            "",
            f"Name:   {escape(view['alias'])}",
            f"Target: {escape(view['target']['folder'])} ({view['target']['root_id']})",
            f"Candidate: {view['candidate_hash']}",
        ]
        if view["tests"]:
            lines.append(
                f"Tests:  {view['tests']['verdict']} (record {view['tests']['record_id']})"
            )
        if view["measurements"]:
            measured = view["measurements"]
            lines.append(
                f"Measured: {measured['verdict']}; tokens {measured['token_reduction_percent']}% "
                f"less, time {measured['time_reduction_percent']}% less "
                f"(record {measured['record_id']})"
            )
        python = view.get("host_python")
        if python:
            if python["status"] == "not_declared":
                lines.append(
                    "Python: the candidate declares no minimum version; the python3 of this "
                    "computer was not checked"
                )
            else:
                seen = python["found"] or "unknown"
                lines.append(
                    f"Python: needs Python {python['declared']} or newer; the python3 of this "
                    f"computer is {escape(seen)}: {python['status'].replace('_', ' ')}"
                )
        if view.get("change") == "update":
            lines += [
                "",
                f"Update: this replaces generation {view['replaces_generation']} in the folder; "
                "the generation in place is kept in Scriptfy's state folder, so it can be "
                "brought back with `scriptfy rollback`.",
            ]
            lines += ["", f"Files ({view['files_total']}):"]
        else:
            lines += ["", f"Files ({view['files_total']}), all new:"]
        rows = [
            [f["change"], "-" if f["size"] is None else str(f["size"]), escape(f["path"])]
            for f in view["files"]
        ]
        lines += _columns([["CHANGE", "BYTES", "FILE"], *rows])
        if view["files_total"] > len(view["files"]):
            lines.append(f"  ... and {view['files_total'] - len(view['files'])} more")
        lines += ["", "What it may do once applied:"]
        lines += [f"  - {escape(item)}" for item in view["permissions"]]
        lines += ["", f"To undo: {escape(view['restore'])}"]
    if mode == "preview" and not stopped:
        lines.append("")
    steps = result.get("next_steps", [])
    if steps:
        lines += [""] + [escape(step) for step in steps]
    return "\n".join(lines) + "\n"


_ACTIONS = {
    "remove": "take the applied skill away (nothing of the original is touched)",
    "restore": "put the previous verified generation back in its place",
    "close": "close the record: the folder is already gone, nothing is removed",
    "recover": "finish or undo an application that stopped half-way, from what is on disk",
}


def rollback_table(result: dict) -> str:
    """The table printed by ``scriptfy rollback``: the preview, the result or the stop."""
    lines = ["Scriptfy rollback", ""]
    stopped = result.get("stopped")
    state = result.get("state") or {}
    if stopped:
        lines.append(f"Stopped ({stopped['code']}): {escape(stopped['message'])}")
        used = result.get("approval", {}).get("consumed")
        lines.append(
            "The folder is as it was before; the approval was used up."
            if used
            else "Nothing was changed and no approval was used."
        )
    elif result.get("rollback"):
        done = result["rollback"]
        lines += [
            f"Done: {_ACTIONS[result['action']]}.",
            f"Journal: {done['journal_state']} ({done['deployment_id']})"
            + (f", {escape(done['reason'])}" if done["reason"] else "")
            + ".",
            "The original skill was not changed. The one-time approval was used up.",
        ]
    else:
        lines.append("Preview: nothing was written and no approval was used.")
    if state.get("state"):
        lines += [
            "",
            f"State:  {state['state']}"
            + ("  (STALE: the original changed)" if state.get("stale") else ""),
        ]
    if result.get("alias"):
        lines.append(f"Name:   {escape(result['alias'])}")
    if result.get("target"):
        target = result["target"]
        lines.append(f"Target: {escape(target['folder'])} ({target['root_id']})")
    if result.get("action"):
        lines.append(f"Action: {result['action']} - {_ACTIONS[result['action']]}")
        if result.get("generation") is not None:
            back = result.get("previous_generation")
            lines.append(
                f"Generation: {result['generation']}"
                + (
                    f" goes back to {back}"
                    if back is not None and result["action"] != "recover"
                    else ""
                )
            )
    diff = result.get("diff")
    if diff:
        lines += ["", f"Edited by hand ({diff['total']} difference(s); content is not shown):"]
        rows = [[e["change"], escape(e["path"])] for e in diff["entries"]]
        lines += _columns([["CHANGE", "FILE"], *rows])
        if diff["total"] > diff["shown"]:
            lines.append(f"  ... and {diff['total'] - diff['shown']} more")
    if result.get("quarantine") and not result.get("rollback"):
        lines += [
            "",
            f"Your edits will be saved first in Scriptfy's state folder as {result['quarantine']}; "
            "they are never deleted by Scriptfy.",
        ]
    steps = result.get("next_steps", [])
    if steps:
        lines += [""] + [escape(step) for step in steps]
    return "\n".join(lines) + "\n"
