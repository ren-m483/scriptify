"""Acceptance tests AT-0003-14 and AT-0003-15 (acceptance matrix and test policy)."""

import re

from tests import fixturelib
from tests.conftest import REPO_ROOT

PLAN = REPO_ROOT / "docs" / "02_Scriptfy_実装計画書.md"
MATRIX = REPO_ROOT / "docs" / "acceptance-matrix.md"
POLICY = REPO_ROOT / "docs" / "decisions" / "0002-test-policy.md"
ROW = re.compile(r"^\|\s*(AT-(\d{2})-\d{2})\s*\|(.*)\|\s*$")


def _plan_steps():
    return set(re.findall(r"^### STEP (\d{2}-\d{2})", PLAN.read_text(encoding="utf-8"), re.M))


def _known_fixture_ids():
    catalog = fixturelib.load_catalog()
    ids = {s["id"] for s in catalog["skills"]} | {g["id"] for g in catalog["generated"]}
    for name in ("csv-sales-summary", "file-inventory", "inquiry-triage"):
        ids |= {c["id"] for c in fixturelib.load_cases(name)["cases"]}
    return ids


def _rows():
    rows = []
    for line in MATRIX.read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            cells = [c.strip() for c in match.group(3).split("|")]
            rows.append((match.group(1), match.group(2), cells))
    return rows


# AT-0003-14
def test_matrix_covers_every_tracking_id():
    rows = _rows()
    ids = [r[0] for r in rows]
    assert len(ids) == len(set(ids)), "duplicate case ids"
    groups = {r[1] for r in rows}
    assert groups == {f"{n:02d}" for n in range(1, 17)}


# AT-0003-14
def test_matrix_rows_name_real_steps_and_fixtures():
    steps, fixtures = _plan_steps(), _known_fixture_ids()
    problems = []
    for case_id, _, cells in _rows():
        assert len(cells) == 5, f"{case_id}: expected 6 columns"
        _req, step_cell, _kind, fixture_cell, expected = cells
        for step in re.findall(r"\d{2}-\d{2}", step_cell):
            if step not in steps:
                problems.append(f"{case_id}: unknown STEP {step}")
        if not re.findall(r"\d{2}-\d{2}", step_cell):
            problems.append(f"{case_id}: no STEP")
        for ref in re.findall(r"`([^`]+)`", fixture_cell):
            if ref not in fixtures:
                problems.append(f"{case_id}: unknown fixture {ref}")
        if not expected:
            problems.append(f"{case_id}: empty expected result")
    assert not problems, "\n".join(problems)


# AT-0003-15
def test_policy_document_has_required_sections_and_approval_state():
    text = POLICY.read_text(encoding="utf-8")
    for heading in ("脅威モデル", "閾値", "隔離方式", "fixture の規則", "期待値の凍結"):
        assert re.search(rf"^##+ .*{heading}", text, re.M), f"missing section: {heading}"
    # The approval state of thresholds and isolation must be written down: pending before
    # the user approves, approved (with the date) after.
    assert re.search(r"閾値（.*(承認待ち|\d{4}-\d{2}-\d{2} 承認済み)）", text)
    assert re.search(r"隔離方式（.*(承認待ち|\d{4}-\d{2}-\d{2} 承認済み)）", text)
