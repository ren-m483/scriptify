"""Make the large-input cases and the plan of STEP 04-05 (deterministic; fixed seeds).

    python make_cases.py            # write cases/csv-sales-summary/ and the plan file
    python make_cases.py --check    # say whether the files on disk are exactly what this makes

The expected results are made together with the inputs, from the rows this program chooses, in
integer cents. The CSV is never read again here, and neither the original skill nor the candidate
is involved; ``tests/unit/test_e2e_cases.py`` reads each input again with the standard library.
"""

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEP = HERE.parent
REPO = STEP.parents[2]
CASES = STEP / "cases" / "csv-sales-summary"
PLAN = STEP / "plan" / "csv-sales-summary-large.json"
FIRST_PLAN = REPO / "docs" / "examples" / "plan" / "csv-sales-summary.json"
HEADER = "date,region,product,quantity,unit_price"
ROWS = 3200

CASE_LIST = [
    # id, category, independent, requirement ids, purpose
    ("csv-l1-normal-3200", "normal", False, ["R01", "R02", "R03", "R04", "R05", "R06", "R07"],
     "About 3,200 records, eight regions, prices with cents that sum across records, "
     "sort by revenue."),
    ("csv-l2-quoted-unicode-ties-3200", "boundary", False, ["R02", "R05", "R06", "R07", "R08"],
     "About 3,200 records: columns in another order plus an extra one, quoted commas, quotes and "
     "line breaks, blank lines, spaces, quantity 0, Japanese region names, and three regions with "
     "the same revenue sorted by code point."),
    ("csv-l3-bad-quantity-deep-3200", "abnormal", False, ["R02", "R03", "R09"],
     "About 3,200 records with blank lines in the first part; a quantity that is not a whole "
     "number at record 2,417 (blank lines are not counted)."),
    ("csv-s1-header-only", "boundary", False, ["R02", "R06"],
     "No data records: zeros and an empty list."),
    ("csv-s2-missing-columns", "abnormal", False, ["R01", "R09"],
     "Two required columns missing; they are named in the listed order."),
    ("csv-h1-independent-normal-3200", "normal", True, ["R04", "R05", "R06", "R07"], ""),
    ("csv-h2-independent-negative-deep-3200", "abnormal", True, ["R03", "R09"], ""),
]  # fmt: skip


def money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def expected_ok(rows: list[tuple[str, int, int]]) -> bytes:
    """``rows``: (region, quantity, price in cents) of the valid data records."""
    groups: dict[str, list[int]] = {}
    for region, quantity, price in rows:
        entry = groups.setdefault(region, [0, 0, 0])
        entry[0] += 1
        entry[1] += quantity
        entry[2] += quantity * price
    order = sorted(groups, key=lambda name: (-groups[name][2], name))
    lines = [
        '    {"region": '
        + json.dumps(name, ensure_ascii=False)
        + f', "row_count": {groups[name][0]}, "quantity": {groups[name][1]}, '
        + f'"revenue": "{money(groups[name][2])}"}}'
        for name in order
    ]
    body = ",\n".join(lines)
    text = (
        "{\n"
        '  "status": "ok",\n'
        f'  "row_count": {len(rows)},\n'
        f'  "total_quantity": {sum(q for _, q, _ in rows)},\n'
        f'  "total_revenue": "{money(sum(q * p for _, q, p in rows))}",\n'
        f'  "regions": [{chr(10) + body + chr(10) + "  " if body else ""}]\n'
        "}\n"
    )
    return text.encode("utf-8")


def expected_error(error: dict) -> bytes:
    return (json.dumps({"status": "error", "error": error}, ensure_ascii=False) + "\n").encode()


def quote(text: str) -> str:
    if any(ch in text for ch in ',"\n\r'):
        return '"' + text.replace('"', '""') + '"'
    return text


def price_text(cents: int) -> str:
    return money(cents)


def plain_rows(rng: random.Random, regions: list[str], count: int, *, edgy: bool = False):
    rows = []
    for _ in range(count):
        cents = (
            rng.choice([99, 1, 5, 995, 1999, 4999])
            if edgy and rng.random() < 0.5
            else rng.randrange(1, 10000)
        )
        rows.append((rng.choice(regions), rng.randrange(0, 50), cents))
    return rows


def line(index: int, region: str, quantity, price, product=None, date=None) -> str:
    day = date or f"2026-{1 + index % 12:02d}-{1 + index % 28:02d}"
    return f"{day},{region},{product or f'Item-{index % 40:03d}'},{quantity},{price}"


def case_l1() -> tuple[bytes, bytes]:
    rng = random.Random(11)  # noqa: S311 - fixed seed, test data
    regions = ["East", "West", "North", "South", "Central", "Highland", "Coastal", "Metro"]
    rows = plain_rows(rng, regions, ROWS)
    lines = [HEADER] + [line(i, r, q, price_text(p)) for i, (r, q, p) in enumerate(rows)]
    return ("\n".join(lines) + "\n").encode(), expected_ok(rows)


def case_l2() -> tuple[bytes, bytes]:
    rng = random.Random(22)  # noqa: S311 - fixed seed, test data
    tie_regions = ["関西", "関東", "Kyushu"]
    others = ["East", "West", "札幌", "Okinawa"]
    base = [(rng.randrange(0, 20), rng.randrange(100, 5000)) for _ in range(100)]
    rows: list[tuple[str, int, int]] = []
    for name in tie_regions:
        shuffled = base[:]
        rng.shuffle(shuffled)
        rows += [(name, q, p) for q, p in shuffled]
    rows += plain_rows(rng, others, ROWS - len(rows))
    rng.shuffle(rows)
    notes = ["", "gift, wrapped", 'He said "ok"', "line one\nline two", "plain"]
    products = ["Cable, USB-C", 'Pad "XL"', "Mouse", "Keyboard"]
    out = ["note, product ,unit_price,region,date,quantity"]
    for i, (region, quantity, price) in enumerate(rows):
        if i and i % 400 == 0:
            out.append("")  # a blank line
        shown = f"  {region} " if i % 7 == 0 else region
        qty = f" {quantity} " if i % 11 == 0 else str(quantity)
        out.append(
            ",".join(
                [
                    quote(notes[i % len(notes)]),
                    quote(products[i % len(products)]),
                    price_text(price),
                    shown,
                    f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}",
                    qty,
                ]
            )
        )
    if len({g for g in _revenues(rows).values()}) == len(_revenues(rows)):
        raise SystemExit("the tie of csv-l2 was lost")
    return ("\n".join(out) + "\n").encode(), expected_ok(rows)


def _revenues(rows) -> dict[str, int]:
    totals: dict[str, int] = {}
    for region, quantity, price in rows:
        totals[region] = totals.get(region, 0) + quantity * price
    return totals


def case_l3() -> tuple[bytes, bytes]:
    rng = random.Random(33)  # noqa: S311 - fixed seed, test data
    rows = plain_rows(rng, ["East", "West", "North", "South", "Central", "Metro"], ROWS)
    bad = 2417
    out = [HEADER]
    for i, (region, quantity, price) in enumerate(rows):
        if i < 2000 and i % 500 == 499:
            out.append("")
        record = i + 1
        shown = " 12x " if record == bad else quantity
        out.append(line(i, region, shown, price_text(price)))
    return ("\n".join(out) + "\n").encode(), expected_error(
        {"code": "invalid_value", "row": bad, "column": "quantity", "value": "12x"}
    )


def case_s1() -> tuple[bytes, bytes]:
    return (HEADER + "\n").encode(), expected_ok([])


def case_s2() -> tuple[bytes, bytes]:
    data = "date,product,quantity\n2026-11-01,Pen,3\n2026-11-02,Ink,1\n"
    return data.encode(), expected_error(
        {"code": "missing_column", "columns": ["region", "unit_price"]}
    )


def case_h1() -> tuple[bytes, bytes]:
    rng = random.Random(44)  # noqa: S311 - fixed seed, test data
    regions = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf"]
    rows = plain_rows(rng, regions, ROWS, edgy=True)
    out = ["date,product,region,quantity,unit_price"]
    for i, (region, quantity, price) in enumerate(rows):
        day = f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}"
        out.append(f"{day},Item-{i % 40:03d},{region},{quantity},{price_text(price)}")
    return ("\n".join(out) + "\n").encode(), expected_ok(rows)


def case_h2() -> tuple[bytes, bytes]:
    rng = random.Random(55)  # noqa: S311 - fixed seed, test data
    rows = plain_rows(rng, ["North", "South", "East", "West", "Hub"], ROWS)
    bad, later = 3111, 3150
    out = [HEADER]
    for i, (region, quantity, price) in enumerate(rows):
        number = i + 1
        shown_quantity = "-1" if number == bad else quantity
        shown_price = f"{price_text(price)}7" if number == later else price_text(price)
        out.append(line(i, region, shown_quantity, shown_price))
    return ("\n".join(out) + "\n").encode(), expected_error(
        {"code": "invalid_value", "row": bad, "column": "quantity", "value": "-1"}
    )


MAKERS = {
    "csv-l1-normal-3200": case_l1,
    "csv-l2-quoted-unicode-ties-3200": case_l2,
    "csv-l3-bad-quantity-deep-3200": case_l3,
    "csv-s1-header-only": case_s1,
    "csv-s2-missing-columns": case_s2,
    "csv-h1-independent-normal-3200": case_h1,
    "csv-h2-independent-negative-deep-3200": case_h2,
}


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def build() -> dict[str, bytes]:
    """``{relative path under cases/csv-sales-summary: bytes}``: every file of the cases folder."""
    files: dict[str, bytes] = {}
    index = []
    for case_id, category, independent, _, purpose in CASE_LIST:
        data, expected = MAKERS[case_id]()
        files[f"{case_id}/input.csv"] = data
        files[f"{case_id}/expected.json"] = expected
        entry = {
            "id": case_id, "category": category, "independent": independent,
            "input": f"{case_id}/input.csv", "expected": f"{case_id}/expected.json",
            "purpose": purpose or "Held out.",
        }  # fmt: skip
        index.append(entry)
    head = (
        '{\n  "skill_id": "personal/csv-sales-summary",\n'
        '  "spec": "home/dot-claude/skills/csv-sales-summary/SKILL.md",\n'
        '  "comparison": "Parsed JSON must be equal. Money values are compared as strings.",\n'
        '  "cases": [\n'
    )
    body = ",\n".join("    " + json.dumps(e, ensure_ascii=False) for e in index)
    files["cases.json"] = (head + body + "\n  ]\n}\n").encode()
    return files


def build_plan(files: dict[str, bytes]) -> dict:
    document = json.loads(FIRST_PLAN.read_text(encoding="utf-8"))
    cases, held_out = [], []
    for case_id, category, independent, requirement_ids, purpose in CASE_LIST:
        hashes = {
            "input_sha256": sha(files[f"{case_id}/input.csv"]),
            "expected_sha256": sha(files[f"{case_id}/expected.json"]),
        }
        if independent:
            held_out.append(
                {"id": case_id, "category": category, "requirement_ids": requirement_ids} | hashes
            )
        else:
            cases.append(
                {
                    "id": case_id, "category": category, "requirement_ids": requirement_ids,
                    "purpose": purpose,
                } | hashes
            )  # fmt: skip
    document["cases"], document["held_out"] = cases, held_out
    document["planner"] = {"kind": "llm", "label": "claude-code-session"}
    document["efficiency_hypothesis"] = {
        "statement": (
            "For large inputs (about 3,000 data records or more), running a Python program for "
            "the five steps, instead of the model reading the whole file and reasoning through "
            "the records, lowers the total tokens of a run while giving the same output. For "
            "small inputs (a few records) the first plan was measured in STEP 04-02 and the "
            "candidate was heavier (HOLD); this plan claims no gain for small inputs. A sizing "
            "probe before the measurement (one run of each version on 2,500 records, not part of "
            "the results) showed 22% fewer tokens, so the large inputs here have about 3,200 "
            "records."
        ),
        "metric": document["efficiency_hypothesis"]["metric"],
        "threshold": document["efficiency_hypothesis"]["threshold"],
        "status": "unverified",
        "measured_in": "STEP 04-05",
    }
    return document


def render_plan(document: dict) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=1) + "\n").encode()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = build()
    plan = render_plan(build_plan(files))
    if args.check:
        same = all(
            (CASES / name).is_file() and (CASES / name).read_bytes() == data
            for name, data in files.items()
        )
        same = same and PLAN.is_file() and PLAN.read_bytes() == plan
        print("the files on disk are exactly what this makes" if same else "the files differ")
        return 0 if same else 1
    for name, data in files.items():
        target = CASES / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    PLAN.parent.mkdir(parents=True, exist_ok=True)
    PLAN.write_bytes(plan)
    print(f"wrote {len(files)} case files and the plan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
