"""Compare an inventory report with the skills Claude Code says it loaded (STEP 01-03).

Claude Code lists the skills it loaded in the ``system``/``init`` event of
``claude -p ... --output-format stream-json --verbose`` (checked on 2.1.333 in
STEP 00-01; not documented, so it may change between versions). This module only
reads a saved copy of that output: it never starts Claude Code itself. The steps
are in docs/procedures/skills-crosscheck.md.

    python -m scriptfy.crosscheck --report REPORT.json --events EVENTS.jsonl
"""

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

SYNCED_PREFIX = "anthropic-skills"
NOT_EXPECTED = {"shadowed": "shadowed", "prefixed": "prefixed", "unknown": "conflict_unknown"}


class CrosscheckError(Exception):
    """The input cannot be compared (for example, no init event was found)."""


def find_init_event(lines: Iterable[str]) -> dict:
    """Return the first ``system``/``init`` event in stream-json output lines."""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and (event.get("type"), event.get("subtype")) == (
            "system",
            "init",
        ):
            if not isinstance(event.get("skills"), list):
                raise CrosscheckError("the init event has no skills list")
            return event
    raise CrosscheckError("no system/init event was found")


def _not_expected(report: dict) -> dict[str, str]:
    """Skills that should not answer to their own name, because of a conflict."""
    result = {}
    for conflict in report.get("conflicts", []):
        for member in conflict["members"]:
            reason = NOT_EXPECTED.get(member["resolution"])
            if reason is not None:
                result[member["skill_id"]] = reason
    return result


def compare(report: dict, init: dict) -> dict:
    """Sort skill names into matched, only in Claude Code and only in Scriptfy."""
    claude = sorted({name for name in init["skills"] if isinstance(name, str)})
    blocked = _not_expected(report)
    expected: set[str] = set()
    not_comparable = []
    for skill in report["skills"]:
        sid = skill["skill_id"]
        if skill["status"] != "ok":
            not_comparable.append({"skill_id": sid, "reason": f"status_{skill['status']}"})
        elif sid in blocked:
            not_comparable.append({"skill_id": sid, "reason": blocked[sid]})
        elif skill["invocation_name"] is None:
            not_comparable.append({"skill_id": sid, "reason": "invocation_name_unknown"})
        else:
            expected.add(skill["invocation_name"])
    plugins = {r["plugin_name"] for r in report["roots"] if r.get("plugin_name")}
    synced = any(r["scope"] == "synced" for r in report["roots"])

    def likely_reason(name: str) -> str:
        prefix = name.split(":", 1)[0] if ":" in name else None
        if prefix is None or (prefix == SYNCED_PREFIX and not synced):
            return "not_in_named_roots"
        if prefix != SYNCED_PREFIX and prefix not in plugins:
            return "plugin_not_named"
        return "not_in_named_roots"

    matched = sorted(expected & set(claude))
    return {
        "claude_code_version": init.get("claude_code_version"),
        "matched": matched,
        "only_in_claude_code": [
            {"name": name, "likely_reason": likely_reason(name)}
            for name in claude
            if name not in expected
        ],
        "only_in_scriptfy": sorted(expected - set(claude)),
        "not_comparable": sorted(not_comparable, key=lambda item: item["skill_id"]),
        "counts": {
            "claude_code": len(claude),
            "scriptfy": len(report["skills"]),
            "matched": len(matched),
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scriptfy.crosscheck",
        description="Compare a saved inventory report with Claude Code's init event.",
    )
    parser.add_argument("--report", required=True, help="a report saved with --output")
    parser.add_argument("--events", required=True, help="saved stream-json output of claude -p")
    args = parser.parse_args(argv)
    try:
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
        with Path(args.events).open(encoding="utf-8") as lines:
            init = find_init_event(lines)
    except (OSError, ValueError, CrosscheckError) as exc:
        print(f"crosscheck: error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(compare(report, init), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
