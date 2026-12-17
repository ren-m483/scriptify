"""Make the plan of STEP 04-06 from the plan of STEP 04-05 (deterministic).

    python make_plan.py           # write plan/csv-sales-summary-inline.json
    python make_plan.py --check   # say whether the file on disk is exactly what this makes

The plan is the one of STEP 04-05 (same requirements except R06's wording, cases, held-out
cases, comparison, checks, thresholds) with one change of contract (ADR 0010, proposal 5-B,
the part that the runtime contract allows): the standard-output summary may carry the result
itself, in an optional ``result`` key, when the result is at most 4,096 bytes.
"""

import argparse
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEP = HERE.parent
BASE = STEP.parent / "STEP-04-05" / "plan" / "csv-sales-summary-large.json"
PLAN = STEP / "plan" / "csv-sales-summary-inline.json"
LIMIT = 4096

R06 = (
    "The result file holds the JSON object of the Output section: status ok, row_count (records "
    "with quantity 0 included), total_quantity, total_revenue and regions. Money values are "
    "strings with exactly two decimals. Standard output holds the small summary of the design "
    "(schema_version, status, summary, artifacts, warnings, needs_ai) and, when the result "
    f"is at most {LIMIT:,} bytes as compact JSON, the same result in the optional key result "
    "(a larger result is only in the result file)."
)
DESCRIPTION = (
    "Standard output: one small JSON summary (design section 9.2). The ok or error result of "
    "SKILL.md is in the result file, which the summary lists in artifacts. When that result is "
    f"at most {LIMIT:,} bytes as compact JSON, the summary also carries it in the optional key "
    "result, so that a caller need not read the file."
)
STATEMENT = (
    "For large inputs (about 3,000 records or more), a Python program lowers the total tokens "
    "of a run while giving the same output. STEP 04-05 measured the first candidate: HOLD, "
    "tokens -8.84% (needs -30%). It needs 4 turns (write a request, run, read the result "
    "file). This plan puts the result in the summary, so 3 turns are expected (an estimate, "
    "not measured). The CSV path as an argument (ADR 0010, 5-A) is not in this plan. No gain "
    "is claimed for small inputs. Thresholds are unchanged."
)


def build() -> dict:
    document = copy.deepcopy(json.loads(BASE.read_text(encoding="utf-8")))
    for requirement in document["requirements"]:
        if requirement["id"] == "R06":
            requirement["statement"] = R06
    output = document["contract"]["output"]
    output["description"] = DESCRIPTION
    output["schema"]["properties"]["result"] = copy.deepcopy(output["result"]["schema"])
    document["efficiency_hypothesis"] = {
        "statement": STATEMENT,
        "metric": document["efficiency_hypothesis"]["metric"],
        "threshold": document["efficiency_hypothesis"]["threshold"],
        "status": "unverified",
        "measured_in": "STEP 04-06 (not yet measured)",
    }
    return document


def render(document: dict) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=1) + "\n").encode()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    made = render(build())
    if args.check:
        same = PLAN.is_file() and PLAN.read_bytes() == made
        print("the file on disk is exactly what this makes" if same else "the file differs")
        return 0 if same else 1
    PLAN.parent.mkdir(parents=True, exist_ok=True)
    PLAN.write_bytes(made)
    print("wrote the plan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
