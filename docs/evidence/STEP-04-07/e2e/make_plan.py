"""Make the plan of STEP 04-07 from the plan of STEP 04-06 (deterministic).

    python make_plan.py           # write plan/csv-sales-summary-direct.json
    python make_plan.py --check   # say whether the file on disk is exactly what this makes

The plan is the one of STEP 04-06 (cases, held-out cases, comparison, checks, thresholds and the
standard-output schema with the optional ``result``) with what ADR 0010 asks of the next
measurement: the original is also given Bash (inside an isolated container only), the candidate
takes the CSV path as an argument (``{input_path}``, 5-A), and the hypothesis tells what the
earlier measurements found. The thresholds and the metric are not changed.
"""

import argparse
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEP = HERE.parent
BASE = STEP.parent / "STEP-04-06" / "plan" / "csv-sales-summary-inline.json"
PLAN = STEP / "plan" / "csv-sales-summary-direct.json"

R10 = (
    "The program only reads the one input file it is given on the command line. It writes no "
    "file except the result file in the output folder it is given, starts no other program, "
    "opens no network connection and reads no environment value."
)
INPUT_DESCRIPTION = (
    "One JSON object naming the CSV file to summarize. A program that takes the path as an "
    "argument is given the value of csv_path itself; no request file is needed."
)
READ_PATH = "the one input file given on the command line"
STATEMENT = (
    "For large inputs (about 3,000 records or more), a Python program lowers the total tokens "
    "of a run while giving the same output. STEP 04-05 (original read-only) found HOLD: tokens "
    "-8.84% (needs -30%), 4 turns. The candidate now takes the CSV path as an argument and "
    "prints the result, so 2 turns are expected (an estimate). The original is also measured "
    "with Bash in an isolated container, the way it is used. No gain is claimed for small "
    "inputs. Thresholds are unchanged."
)
PROCEDURE = [
    "Copy the input of one case into a new empty temporary folder outside the repository and "
    "outside every skills folder.",
    "Start a new Claude Code session with no session persistence, in that folder only, with "
    "the tools Read, Write and Bash. Read and Write are limited to that folder. Bash may run "
    "only the sandbox program of Scriptfy, which runs one Python script of that folder in an "
    "isolated container (not root, read-only, no network, resource limits) and returns its "
    "output; nothing the model writes runs on the host.",
    "Give the model the original SKILL.md and the file, and ask for the result JSON only.",
    "Record the output, the token counts and the time. Compare with the frozen expected result; "
    "the expected result stays the authority, the original's output is not the only truth.",
    "Run each case at least 3 times in alternating order with the candidate; count failed runs "
    "and do not leave them out of the medians.",
]


def build() -> dict:
    document = copy.deepcopy(json.loads(BASE.read_text(encoding="utf-8")))
    for requirement in document["requirements"]:
        if requirement["id"] == "R10":
            requirement["statement"] = R10
    document["contract"]["input"]["description"] = INPUT_DESCRIPTION
    document["contract"]["allowed_paths"]["read"] = [READ_PATH]
    hypothesis = document["efficiency_hypothesis"]
    document["efficiency_hypothesis"] = {
        "statement": STATEMENT,
        "metric": hypothesis["metric"],
        "threshold": hypothesis["threshold"],
        "status": "unverified",
        "measured_in": "STEP 04-07 (not yet measured)",
    }
    document["original_execution"]["procedure"] = list(PROCEDURE)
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
