"""STEP 01-03 acceptance tests (AT-0103-12): comparing an inventory with Claude Code's list.

The Claude Code side is a synthetic ``system/init`` event written in the test; Claude Code
itself is never started here.
"""

import json

import pytest

from scriptfy import crosscheck


def _skill(scope, rel, invocation, status="ok", root="r"):
    return {
        "skill_id": f"{scope}:{root}/{rel}",
        "scope": scope,
        "relative_path": rel,
        "status": status,
        "invocation_name": invocation,
    }


REPORT = {
    "roots": [
        {"scope": "personal", "plugin_name": None},
        {"scope": "synced", "plugin_name": None},
        {"scope": "plugin", "plugin_name": "named-plugin"},
    ],
    "skills": [
        _skill("personal", "mine", "mine"),
        _skill("personal", "gone", "gone"),
        _skill("personal", "broken", None),
        _skill("personal", "rejected-one", None, status="rejected"),
        _skill("synced", "docx", "anthropic-skills:docx"),
        _skill("plugin", "helper", "named-plugin:helper"),
    ],
    "conflicts": [],
}

INIT = {
    "type": "system",
    "subtype": "init",
    "claude_code_version": "2.1.333",
    "skills": [
        "mine",
        "anthropic-skills:docx",
        "named-plugin:helper",
        "other-plugin:thing",
        "design",
    ],
}


def test_compare_sorts_names_into_matched_and_one_sided():
    result = crosscheck.compare(REPORT, INIT)
    assert result == {
        "claude_code_version": "2.1.333",
        "matched": ["anthropic-skills:docx", "mine", "named-plugin:helper"],
        "only_in_claude_code": [
            {"name": "design", "likely_reason": "not_in_named_roots"},
            {"name": "other-plugin:thing", "likely_reason": "plugin_not_named"},
        ],
        "only_in_scriptfy": ["gone"],
        "not_comparable": [
            {"skill_id": "personal:r/broken", "reason": "invocation_name_unknown"},
            {"skill_id": "personal:r/rejected-one", "reason": "status_rejected"},
        ],
        "counts": {"claude_code": 5, "scriptfy": 6, "matched": 3},
    }


def test_shadowed_skills_are_not_expected_under_the_shared_name():
    report = json.loads(json.dumps(REPORT))
    report["skills"].append(_skill("project", "mine", "mine", root="p"))
    report["conflicts"] = [
        {
            "name": "mine",
            "winner": "personal:r/mine",
            "members": [
                {"skill_id": "personal:r/mine", "scope": "personal", "resolution": "runs"},
                {"skill_id": "project:p/mine", "scope": "project", "resolution": "shadowed"},
            ],
        }
    ]
    result = crosscheck.compare(report, INIT)
    assert "mine" in result["matched"]
    assert {"skill_id": "project:p/mine", "reason": "shadowed"} in result["not_comparable"]


def test_init_event_is_found_in_stream_json_lines():
    lines = [
        json.dumps({"type": "system", "subtype": "hook_started"}),
        "",
        json.dumps(INIT),
        json.dumps({"type": "result", "total_cost_usd": 0.01}),
    ]
    assert crosscheck.find_init_event(lines) == INIT


def test_missing_init_event_is_an_error_not_an_empty_list():
    with pytest.raises(crosscheck.CrosscheckError):
        crosscheck.find_init_event([json.dumps({"type": "result"})])
    with pytest.raises(crosscheck.CrosscheckError):
        crosscheck.find_init_event(["not json"])


def test_main_prints_the_comparison(tmp_path, capsys):
    report_file = tmp_path / "report.json"
    report_file.write_text(json.dumps(REPORT))
    events = tmp_path / "events.jsonl"
    events.write_text(json.dumps(INIT) + "\n")
    code = crosscheck.main(["--report", str(report_file), "--events", str(events)])
    out, err = capsys.readouterr()
    assert code == 0
    assert json.loads(out)["counts"] == {"claude_code": 5, "scriptfy": 6, "matched": 3}


def test_main_with_no_init_event_exits_2(tmp_path, capsys):
    report_file = tmp_path / "report.json"
    report_file.write_text(json.dumps(REPORT))
    events = tmp_path / "events.jsonl"
    events.write_text("")
    assert crosscheck.main(["--report", str(report_file), "--events", str(events)]) == 2
    assert capsys.readouterr().out == ""
