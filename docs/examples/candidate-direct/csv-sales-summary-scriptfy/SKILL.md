---
name: csv-sales-summary-scriptfy
description: Summarize a sales CSV into per-region totals with a script. A Scriptfy-generated variant of csv-sales-summary.
---

# csv-sales-summary (scripted)

Do not add up the rows yourself: run the program.

1. Run `python3 scripts/run.py --csv <the sales CSV> --out <the folder that holds the sales CSV>`.
   The folder must already exist: the program does not make it, and stops with exit code 2 if
   it is missing. The program writes `result.json` into it and replaces a file of that name.
2. The program prints one line of JSON. Its `result` is the result of the original skill: the
   ok result, or the error result (`missing_column` or `invalid_value`). Reply with that
   `result` exactly as printed. Only if the line has no `result` (the result was large), read
   `result.json` in the folder and reply with it.

Exit code 2 means an error result, or, when no file is listed, that the CSV could not be read.
Tell the user; do not guess a result.
