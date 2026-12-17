"""Summarize a sales CSV into per-region totals (Scriptfy candidate for csv-sales-summary).

    python3 scripts/run.py --input request.json --out OUTPUT_FOLDER

``request.json`` is ``{"csv_path": "<the CSV file>"}``. The result of the original skill (the ok
result or the error result of its SKILL.md) is written to ``OUTPUT_FOLDER/result.json``. Standard
output holds a small summary naming that file and, when the result is at most 4,096 bytes as
compact JSON, the same result in the key ``result`` (so that a caller need not read the file).
Exit code 0: the result is ok. Exit code 2:
an error result, or the input could not be read (then no result file is written).

Only the standard library is used. Money is counted in whole cents with integers, so nothing is
rounded and no binary floating point is involved.
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

REQUIRED = ("date", "region", "product", "quantity", "unit_price")
QUANTITY = re.compile(r"[0-9]+")
PRICE = re.compile(r"([0-9]+)(?:\.([0-9]{1,2}))?")
RESULT_NAME = "result.json"
INLINE_LIMIT = 4096  # bytes of the result as compact JSON; a larger result is only in the file
EXIT_OK = 0
EXIT_ERROR = 2


class InputError(Exception):
    """The input cannot be read at all; there is no result of the skill to write."""


class Failure(Exception):
    """The error result of the skill: ``body`` is the ``error`` object."""

    def __init__(self, body: dict) -> None:
        super().__init__(body["code"])
        self.body = body


def read_request(path: str) -> str:
    """The CSV path named by the request file; anything else in the request is refused."""
    try:
        with Path(path).open(encoding="utf-8") as handle:
            request = json.load(handle)
    except (OSError, ValueError):
        raise InputError("the request file cannot be read as JSON") from None
    if not isinstance(request, dict) or set(request) != {"csv_path"}:
        raise InputError("the request must be an object with only csv_path")
    csv_path = request["csv_path"]
    if not isinstance(csv_path, str) or not csv_path:
        raise InputError("csv_path must be a non-empty string")
    return csv_path


def to_cents(price: str) -> int:
    whole, fraction = PRICE.fullmatch(price).groups()
    return int(whole) * 100 + int((fraction or "").ljust(2, "0"))


def money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def summarize(csv_path: str) -> dict:
    """The ok result for the CSV file, or ``Failure`` with the first error of the skill."""
    try:
        with Path(csv_path).open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            if header is None:
                raise InputError("the file has no header record")
            names = [name.strip() for name in header]
            missing = [name for name in REQUIRED if name not in names]
            if missing:
                raise Failure({"code": "missing_column", "columns": missing})
            at = {name: names.index(name) for name in REQUIRED}
            return totals(reader, at)
    except (OSError, UnicodeDecodeError, csv.Error, ValueError, MemoryError) as exc:
        raise InputError(f"the file cannot be read ({type(exc).__name__})") from None


def field(record: list[str], index: int) -> str:
    return record[index].strip() if index < len(record) else ""


def totals(reader, at: dict) -> dict:
    groups: dict[str, list[int]] = {}
    rows = quantity_all = cents_all = 0
    for record in reader:
        if all(value == "" for value in record):
            continue
        rows += 1
        region = field(record, at["region"])
        quantity = field(record, at["quantity"])
        price = field(record, at["unit_price"])
        if not region:
            raise Failure({"code": "invalid_value", "row": rows, "column": "region", "value": ""})
        if not QUANTITY.fullmatch(quantity):
            raise Failure(
                {"code": "invalid_value", "row": rows, "column": "quantity", "value": quantity}
            )
        if not PRICE.fullmatch(price):
            raise Failure(
                {"code": "invalid_value", "row": rows, "column": "unit_price", "value": price}
            )
        count = int(quantity)
        cents = count * to_cents(price)
        group = groups.setdefault(region, [0, 0, 0])
        group[0] += 1
        group[1] += count
        group[2] += cents
        quantity_all += count
        cents_all += cents
    order = sorted(groups, key=lambda name: (-groups[name][2], name))
    return {
        "status": "ok",
        "row_count": rows,
        "total_quantity": quantity_all,
        "total_revenue": money(cents_all),
        "regions": [
            {
                "region": name,
                "row_count": groups[name][0],
                "quantity": groups[name][1],
                "revenue": money(groups[name][2]),
            }
            for name in order
        ],
    }


def describe(result: dict) -> str:
    if result["status"] == "ok":
        return f"Summarized {result['row_count']} rows into {len(result['regions'])} regions"
    error = result["error"]
    if error["code"] == "missing_column":
        return "Missing column: " + ", ".join(error["columns"])
    return f"Invalid {error['column']} in record {error['row']}"


def inline(result: dict | None) -> dict:
    """``{"result": result}`` when the compact JSON of ``result`` is small enough, else ``{}``."""
    if result is None:
        return {}
    size = len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return {"result": result} if size <= INLINE_LIMIT else {}


def emit(status: str, text: str, artifacts: list[str], result: dict | None = None) -> None:
    summary = {
        "schema_version": 1,
        "status": status,
        "summary": text,
        "artifacts": artifacts,
        "warnings": [],
        "needs_ai": False,
    } | inline(result)
    sys.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize a sales CSV into per-region totals.")
    parser.add_argument("--input", required=True, help="JSON file naming the CSV: {csv_path}")
    parser.add_argument("--out", required=True, help="folder that receives result.json")
    args = parser.parse_args(argv)
    try:
        result = summarize(read_request(args.input))
    except Failure as failure:
        result = {"status": "error", "error": failure.body}
    except InputError as exc:
        emit("error", str(exc), [])
        return EXIT_ERROR
    try:
        with (Path(args.out) / RESULT_NAME).open("w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False)
            handle.write("\n")
    except OSError:
        emit("error", "the result file cannot be written", [])
        return EXIT_ERROR
    emit(result["status"], describe(result), [RESULT_NAME], result)
    return EXIT_OK if result["status"] == "ok" else EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
