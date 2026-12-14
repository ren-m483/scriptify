---
name: inquiry-triage
description: Triage a CSV of customer inquiries and draft replies for urgent ones. Use when the user shares an inquiry export and asks what needs attention.
---

# Inquiry triage

Synthetic fixture for Scriptfy tests (type B: deterministic counting plus an AI
judgment that must stay with Claude).

## Input

A UTF-8 CSV file with the header `id,received_at,category,priority,body`
(columns in any order, others ignored).

## Steps

1. If a required column is missing, stop with error `missing_column` (columns in
   the order above). Ignore records whose fields are all empty and number the
   rest from 1.
2. Trim every field and validate each record in this order:
   - `id` and `category` must not be empty.
   - `received_at` must be `YYYY-MM-DDTHH:MM:SS` followed by `Z` or `+HH:MM` /
     `-HH:MM` and must be a real date and time.
   - `priority` must be one of `low`, `normal`, `high`.
   On the first failure, stop with error `invalid_value` (record number,
   column, trimmed value).
3. Count records by `category` and by `priority` (always report all three
   priorities, using 0 when none).
4. List the ids of `high` records ordered by `received_at` as an instant in time
   (earliest first); ties by id.
5. For each `high` record, write `reply_draft` (one or two polite sentences
   that address the customer's actual problem) and `urgency_reason` (why it is
   urgent, based only on the body). This step needs judgment: do not promise
   refunds, dates or actions the body does not support, and do not invent
   customer details.

## Output

```json
{
  "status": "ok",
  "total": 3,
  "by_category": {"billing": 1, "returns": 2},
  "by_priority": {"high": 2, "low": 0, "normal": 1},
  "high_priority_ids": ["Q-302", "Q-301"],
  "needs_ai": true,
  "drafts": [{"id": "Q-302", "reply_draft": "...", "urgency_reason": "..."}]
}
```

`needs_ai` is true when there is at least one `high` record. Errors use the same
shape as other skills: `{"status": "error", "error": {...}}`.
