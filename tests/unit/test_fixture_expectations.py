"""Acceptance tests AT-0003-06, 07 and 08.

The expected outputs in tests/fixtures/cases were written by hand from each
skill's SKILL.md. The functions below are a second, independent reading of the
same specification. They exist only to catch arithmetic or transcription
mistakes in the hand-written files; they are not the reference answer.
"""

import csv
import json
import os
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from tests import fixturelib

# ---------------------------------------------------------------- csv-sales-summary

SALES_COLUMNS = ["date", "region", "product", "quantity", "unit_price"]


def _records(path, required):
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = [cell.strip() for cell in next(reader)]
        missing = [c for c in required if c not in header]
        rows = [row for row in reader if any(cell.strip() for cell in row)]
    return header, missing, rows


def _error(code, **detail):
    return {"status": "error", "error": {"code": code, **detail}}


def summarize_sales(path):
    header, missing, rows = _records(path, SALES_COLUMNS)
    if missing:
        return _error("missing_column", columns=missing)
    col = {name: header.index(name) for name in SALES_COLUMNS}
    regions = {}
    for number, row in enumerate(rows, start=1):
        region = row[col["region"]].strip()
        quantity = row[col["quantity"]].strip()
        price = row[col["unit_price"]].strip()
        if not region:
            return _error("invalid_value", row=number, column="region", value=region)
        if not re.fullmatch(r"[0-9]+", quantity):
            return _error("invalid_value", row=number, column="quantity", value=quantity)
        if not re.fullmatch(r"[0-9]+(\.[0-9]{1,2})?", price):
            return _error("invalid_value", row=number, column="unit_price", value=price)
        entry = regions.setdefault(region, [0, 0, Decimal(0)])
        entry[0] += 1
        entry[1] += int(quantity)
        entry[2] += int(quantity) * Decimal(price)
    cent = Decimal("0.01")
    ordered = sorted(regions.items(), key=lambda kv: (-kv[1][2], kv[0]))
    return {
        "status": "ok",
        "row_count": len(rows),
        "total_quantity": sum(v[1] for v in regions.values()),
        "total_revenue": str(sum((v[2] for v in regions.values()), Decimal(0)).quantize(cent)),
        "regions": [
            {"region": k, "row_count": v[0], "quantity": v[1], "revenue": str(v[2].quantize(cent))}
            for k, v in ordered
        ],
    }


# ---------------------------------------------------------------- file-inventory


def inventory(root):
    root = Path(root)
    if not root.exists() and not root.is_symlink():
        return _error("not_found")
    if root.is_symlink() or not root.is_dir():
        return _error("not_a_directory")
    files, skipped = [], []

    def walk(directory, prefix):
        for entry in os.scandir(directory):
            if entry.name.startswith("."):
                continue
            rel = prefix + entry.name
            if entry.is_symlink():
                skipped.append({"path": rel, "reason": "symlink"})
            elif entry.is_dir():
                walk(entry.path, rel + "/")
            elif entry.is_file():
                files.append({"path": rel, "bytes": entry.stat().st_size})

    walk(root, "")
    files.sort(key=lambda f: f["path"])
    skipped.sort(key=lambda s: s["path"])
    by_ext = {}
    for item in files:
        name = item["path"].rsplit("/", 1)[-1]
        dot = name.rfind(".")
        ext = name[dot:].lower() if 0 < dot < len(name) - 1 else ""
        by_ext[ext] = by_ext.get(ext, 0) + 1
    return {
        "status": "ok",
        "file_count": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "by_extension": dict(sorted(by_ext.items())),
        "files": files,
        "skipped": skipped,
    }


# ---------------------------------------------------------------- inquiry-triage

INQUIRY_COLUMNS = ["id", "received_at", "category", "priority", "body"]
PRIORITIES = ("high", "low", "normal")


def _instant(text):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})", text):
        return None
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return value if value.tzinfo else None


def triage(path):
    header, missing, rows = _records(path, INQUIRY_COLUMNS)
    if missing:
        return _error("missing_column", columns=missing)
    col = {name: header.index(name) for name in INQUIRY_COLUMNS}
    by_category, by_priority, high = {}, dict.fromkeys(PRIORITIES, 0), []
    for number, row in enumerate(rows, start=1):
        values = {name: row[col[name]].strip() for name in INQUIRY_COLUMNS}
        for name in ("id", "category"):
            if not values[name]:
                return _error("invalid_value", row=number, column=name, value=values[name])
        when = _instant(values["received_at"])
        if when is None:
            return _error(
                "invalid_value", row=number, column="received_at", value=values["received_at"]
            )
        if values["priority"] not in PRIORITIES:
            return _error("invalid_value", row=number, column="priority", value=values["priority"])
        by_category[values["category"]] = by_category.get(values["category"], 0) + 1
        by_priority[values["priority"]] += 1
        if values["priority"] == "high":
            high.append((when, values["id"]))
    high.sort()
    return {
        "status": "ok",
        "total": len(rows),
        "by_category": dict(sorted(by_category.items())),
        "by_priority": by_priority,
        "high_priority_ids": [ident for _, ident in high],
        "needs_ai": bool(high),
    }


# ---------------------------------------------------------------- tests


def _cases(name):
    data = fixturelib.load_cases(name)
    return [pytest.param(name, case, id=case["id"]) for case in data["cases"]]


def _expected(name, case):
    path = fixturelib.FIXTURES_DIR / "cases" / name / case["expected"]
    return json.loads(path.read_text(encoding="utf-8"))


# AT-0003-06
@pytest.mark.parametrize(("name", "case"), _cases("csv-sales-summary"))
def test_csv_expected_matches_independent_computation(name, case):
    source = fixturelib.FIXTURES_DIR / "cases" / name / case["input"]
    assert summarize_sales(source) == _expected(name, case)


# AT-0003-07
@pytest.mark.parametrize(("name", "case"), _cases("file-inventory"))
def test_file_inventory_expected_matches_independent_walk(tmp_path, name, case):
    target = fixturelib.build_file_inventory_input(case, tmp_path / "work")
    assert inventory(target) == _expected(name, case)


# AT-0003-08
@pytest.mark.parametrize(("name", "case"), _cases("inquiry-triage"))
def test_inquiry_deterministic_part_matches_independent_computation(name, case):
    source = fixturelib.FIXTURES_DIR / "cases" / name / case["input"]
    assert triage(source) == _expected(name, case)


# AT-0003-08
@pytest.mark.parametrize(("name", "case"), _cases("inquiry-triage"))
def test_ai_rubric_is_referenced_exactly_when_ai_is_needed(name, case):
    expected = _expected(name, case)
    needs_ai = expected.get("needs_ai", False)
    assert ("ai_rubric" in case) == needs_ai
    if needs_ai:
        rubric_path = fixturelib.FIXTURES_DIR / "cases" / name / case["ai_rubric"]
        rubric = json.loads(rubric_path.read_text(encoding="utf-8"))
        assert set(rubric["criteria"]) == {"required", "accuracy", "format", "safety"}
        assert all(rubric["criteria"][k] for k in rubric["criteria"])
        assert rubric["runs_required"] >= 3 and rubric["human_review_required"] is True


# AT-0003-06/07/08 (the independent implementations really reject bad input)
def test_independent_checkers_reject_mismatches(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("date,region,product,quantity,unit_price\n2026-01-01,E,P,1,1.005\n")
    assert summarize_sales(bad)["error"]["column"] == "unit_price"
    assert inventory(tmp_path / "nope") == _error("not_found")
    naive = tmp_path / "naive.csv"
    naive.write_text("id,received_at,category,priority,body\nQ,2026-01-01T09:00:00,a,low,b\n")
    assert triage(naive)["error"]["column"] == "received_at"
