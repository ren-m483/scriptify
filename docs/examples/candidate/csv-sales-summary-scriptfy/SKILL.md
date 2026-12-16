---
name: csv-sales-summary-scriptfy
description: Summarize a sales CSV into per-region totals with a script. A Scriptfy-generated variant of csv-sales-summary.
---

# csv-sales-summary (scripted)

Do not add up the rows yourself: run the program.

1. Write a JSON file `{"csv_path": "<the sales CSV>"}`.
2. Run `python3 scripts/run.py --input <that file> --out <an empty folder>`.
3. Read `result.json` in that folder. It is the result of the original skill: the ok result,
   or the error result (`missing_column` or `invalid_value`). The line printed by the program
   only says whether it worked and names that file.

Exit code 2 means an error result, or, when no file is listed, that the CSV could not be read.
Tell the user; do not guess a result.
