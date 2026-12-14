---
name: csv-sales-summary
description: Summarize a sales CSV into per-region totals. Use when the user gives a sales CSV and asks for totals by region.
---

# CSV sales summary

Synthetic fixture for Scriptfy tests (type A: every step is deterministic).

## Input

A UTF-8 CSV file. The first record is the header. Required columns, in any
order: `date`, `region`, `product`, `quantity`, `unit_price`. Other columns are
ignored. Fields may be quoted (RFC 4180).

## Steps

1. Read the header and trim spaces around each column name. If a required
   column is missing, stop and return error `missing_column` with the missing
   column names in the order listed above.
2. Ignore records whose fields are all empty (for example blank lines).
   Number the remaining data records from 1 (the header is not counted).
3. For each record, trim spaces around every field, then check in this order:
   - `region` must not be empty.
   - `quantity` must be a whole number of 0 or more (digits only).
   - `unit_price` must be a number of 0 or more with at most two decimals
     (digits, optionally `.` and one or two digits).
   On the first failure, stop and return error `invalid_value` with the record
   number, the column and the trimmed value.
4. Revenue of a record is `quantity * unit_price`, computed exactly in decimal.
5. Group records by `region` (case-sensitive, after trimming).

## Output

JSON:

```json
{
  "status": "ok",
  "row_count": 0,
  "total_quantity": 0,
  "total_revenue": "0.00",
  "regions": [
    {"region": "East", "row_count": 0, "quantity": 0, "revenue": "0.00"}
  ]
}
```

- `row_count` counts data records, including records with quantity 0.
- Money values are strings with exactly two decimals.
- `regions` is sorted by revenue, highest first; ties by region name in
  Unicode code point order.

Errors:

```json
{"status": "error", "error": {"code": "missing_column", "columns": ["unit_price"]}}
{"status": "error", "error": {"code": "invalid_value", "row": 2, "column": "quantity", "value": "abc"}}
```
