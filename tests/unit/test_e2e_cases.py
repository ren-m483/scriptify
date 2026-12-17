"""AT-0405-03: the large-input cases of the STEP 04-05 end-to-end run.

The expected results were made when the inputs were made (by integer cents, without reading the
CSV again). These tests read each input again with the standard library (``csv`` and
``Decimal``) and by hand-written rules of SKILL.md, and compare. Nothing here runs a candidate.
"""

import csv
import hashlib
import importlib.util
import io
import json
from decimal import Decimal

import pytest

from tests.conftest import REPO_ROOT

E2E = REPO_ROOT / "docs" / "evidence" / "STEP-04-05"
CASES = E2E / "cases" / "csv-sales-summary"
MAKER = E2E / "e2e" / "make_cases.py"
REQUIRED = ["date", "region", "product", "quantity", "unit_price"]
LARGE = [
    "csv-l1-normal-3200",
    "csv-l2-quoted-unicode-ties-3200",
    "csv-l3-bad-quantity-deep-3200",
    "csv-h1-independent-normal-3200",
    "csv-h2-independent-negative-deep-3200",
]
SMALL = ["csv-s1-header-only", "csv-s2-missing-columns"]
HELD_OUT = ["csv-h1-independent-normal-3200", "csv-h2-independent-negative-deep-3200"]


def index() -> dict:
    return {c["id"]: c for c in json.loads((CASES / "cases.json").read_text())["cases"]}


def input_of(case_id: str) -> bytes:
    return (CASES / index()[case_id]["input"]).read_bytes()


def expected_of(case_id: str) -> dict:
    return json.loads((CASES / index()[case_id]["expected"]).read_text())


def reference(raw: bytes) -> dict:
    """SKILL.md applied with the standard library, written apart from the generator."""
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8"), newline="")))
    header = [h.strip() for h in rows[0]]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        return {"status": "error", "error": {"code": "missing_column", "columns": missing}}
    where = {c: header.index(c) for c in REQUIRED}
    groups: dict[str, list] = {}
    number = 0
    for record in rows[1:]:
        if all(not f.strip() for f in record):
            continue
        number += 1
        field = {c: record[where[c]].strip() for c in REQUIRED}
        if not field["region"]:
            return invalid(number, "region", field["region"])
        if not (field["quantity"].isascii() and field["quantity"].isdigit()):
            return invalid(number, "quantity", field["quantity"])
        price = field["unit_price"]
        whole, _, cents = price.partition(".")
        decimals_ok = not _ or (cents.isdigit() and len(cents) <= 2)
        if not (whole.isascii() and whole.isdigit() and decimals_ok):
            return invalid(number, "unit_price", price)
        quantity = int(field["quantity"])
        groups.setdefault(field["region"], []).append((quantity, Decimal(price) * quantity))
    regions = [
        {
            "region": name,
            "row_count": len(items),
            "quantity": sum(q for q, _ in items),
            "revenue": f"{sum(r for _, r in items):.2f}",
        }
        for name, items in groups.items()
    ]
    regions.sort(key=lambda g: (-Decimal(g["revenue"]), g["region"]))
    return {
        "status": "ok",
        "row_count": sum(len(i) for i in groups.values()),
        "total_quantity": sum(q for items in groups.values() for q, _ in items),
        "total_revenue": f"{sum(r for items in groups.values() for _, r in items):.2f}",
        "regions": regions,
    }


def invalid(row: int, column: str, value: str) -> dict:
    return {
        "status": "error",
        "error": {"code": "invalid_value", "row": row, "column": column, "value": value},
    }


def data_rows(raw: bytes) -> int:
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8"), newline="")))
    return sum(1 for r in rows[1:] if any(f.strip() for f in r))


# --- what is in the folder


def test_the_case_folder_lists_seven_cases_two_of_them_held_out():
    cases = index()
    assert set(cases) == {*LARGE, *SMALL}
    assert {c for c, v in cases.items() if v["independent"]} == set(HELD_OUT)
    assert len(cases) == 7


def test_every_case_has_its_files_inside_the_folder():
    for case in index().values():
        for key in ("input", "expected"):
            path = CASES / case[key]
            assert path.is_file() and not path.is_symlink()
            assert CASES.resolve() in path.resolve().parents


@pytest.mark.parametrize("case_id", LARGE)
def test_the_large_inputs_have_about_3200_data_records(case_id):
    count = data_rows(input_of(case_id))
    assert 3000 <= count <= 3400, count
    assert 70_000 <= len(input_of(case_id)) <= 400_000


@pytest.mark.parametrize("case_id", SMALL)
def test_the_small_inputs_are_small(case_id):
    assert len(input_of(case_id)) < 400


def test_the_categories_cover_normal_boundary_and_abnormal():
    categories = {}
    for case in json.loads((CASES / "cases.json").read_text())["cases"]:
        categories.setdefault(case["category"], []).append(case["id"])
    assert set(categories) == {"normal", "boundary", "abnormal"}


# --- the expected results are right, made without the program under test


@pytest.mark.parametrize("case_id", [*LARGE, *SMALL])
def test_the_expected_result_equals_an_independent_reading_of_the_input(case_id):
    assert expected_of(case_id) == reference(input_of(case_id))


@pytest.mark.parametrize("case_id", [*LARGE, *SMALL])
def test_the_expected_files_are_strict_json_with_exact_money_text(case_id):
    text = (CASES / index()[case_id]["expected"]).read_text()
    document = json.loads(text, parse_float=lambda s: pytest.fail("a float: " + s))
    if document["status"] == "ok":
        assert isinstance(document["total_revenue"], str)
        assert all(isinstance(g["revenue"], str) for g in document["regions"])


def test_the_normal_cases_have_several_regions_and_no_trivial_total():
    for case_id in ("csv-l1-normal-3200", "csv-h1-independent-normal-3200"):
        result = expected_of(case_id)
        assert result["status"] == "ok" and len(result["regions"]) >= 6
        assert Decimal(result["total_revenue"]) > 1000
        assert result["row_count"] == data_rows(input_of(case_id))


def test_the_quoted_case_has_quotes_unicode_blank_lines_an_extra_column_and_ties():
    raw = input_of("csv-l2-quoted-unicode-ties-3200").decode("utf-8")
    assert '""' in raw and "\n\n" in raw and ',"' in raw
    assert any(ord(ch) > 0x3000 for ch in raw)
    header = raw.splitlines()[0].split(",")
    assert set(REQUIRED) < {h.strip() for h in header} and len(header) > 5
    revenues = [g["revenue"] for g in expected_of("csv-l2-quoted-unicode-ties-3200")["regions"]]
    assert len(set(revenues)) < len(revenues)  # at least one tie, sorted by name


def test_the_error_cases_fail_where_they_say_and_after_a_long_valid_run():
    deep = expected_of("csv-l3-bad-quantity-deep-3200")["error"]
    assert deep["code"] == "invalid_value" and deep["column"] == "quantity" and deep["row"] > 2000
    negative = expected_of("csv-h2-independent-negative-deep-3200")["error"]
    assert negative["column"] == "quantity" and negative["value"].startswith("-")
    assert negative["row"] > 2000
    assert expected_of("csv-s2-missing-columns")["error"]["columns"] == ["region", "unit_price"]
    assert expected_of("csv-s1-header-only")["row_count"] == 0


def test_the_held_out_inputs_differ_from_every_other_input():
    hashes = {c: hashlib.sha256(input_of(c)).hexdigest() for c in index()}
    assert len(set(hashes.values())) == len(hashes)


# --- the generator makes these very files


def test_the_generator_makes_the_same_bytes_as_the_files_in_the_folder(tmp_path):
    spec = importlib.util.spec_from_file_location("make_cases", MAKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    made = module.build()  # {relative path: bytes}
    assert made
    for relative, data in made.items():
        assert (CASES / relative).read_bytes() == data, relative
    on_disk = {str(p.relative_to(CASES)) for p in CASES.rglob("*") if p.is_file()}
    assert on_disk == set(made)
