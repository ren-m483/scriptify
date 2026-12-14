# Hand calculation for csv-sales-summary

Worked out by hand from SKILL.md before any test code checked it.
Revenue per record = quantity × unit_price.

## csv-01-normal

| record | region | qty | price | revenue |
|---|---|---|---|---|
| 1 | East | 3 | 120.00 | 360.00 |
| 2 | West | 10 | 1.50 | 15.00 |
| 3 | East | 4 | 1.50 | 6.00 |
| 4 | North | 2 | 8.25 | 16.50 |
| 5 | West | 1 | 120.00 | 120.00 |
| 6 | East | 1 | 8.25 | 8.25 |

- East: records 1, 3, 6. qty 3 + 4 + 1 = 8. revenue 360.00 + 6.00 + 8.25 = 374.25
- West: records 2, 5. qty 10 + 1 = 11. revenue 15.00 + 120.00 = 135.00
- North: record 4. qty 2. revenue 16.50
- Total qty 8 + 11 + 2 = 21. Total revenue 374.25 + 135.00 + 16.50 = 525.75
- Order by revenue: East, West, North.

## csv-02-header-only

No data records: row_count 0, totals 0 and "0.00", regions [].

## csv-03-quoted-unicode-ties

The blank third line is ignored, so there are 4 data records. `  関西 ` trims to `関西`.

| record | region | qty | price | revenue |
|---|---|---|---|---|
| 1 | 関西 | 2 | 15.00 | 30.00 |
| 2 | 関東 | 1 | 30.00 | 30.00 |
| 3 | 関西 | 0 | 30.00 | 0.00 |
| 4 | Kyushu | 4 | 7.50 | 30.00 |

- 関西: 2 records, qty 2, revenue 30.00. 関東: 1, 1, 30.00. Kyushu: 1, 4, 30.00.
- Totals: qty 7, revenue 90.00.
- All tie at 30.00, so sort by name in code point order: `K` (U+004B) <
  `関東` (U+95A2 U+6771) < `関西` (U+95A2 U+897F).

## csv-04 / csv-05

- csv-04: header has no `unit_price` → missing_column ["unit_price"].
- csv-05: record 2 quantity `abc` → invalid_value row 2, column quantity.

## csv-06-independent-normal

| record | region | qty | price | revenue |
|---|---|---|---|---|
| 1 | South | 1 | 250.00 | 250.00 |
| 2 | South | 2 | 80.00 | 160.00 |
| 3 | North | 1 | 250.00 | 250.00 |
| 4 | North | 3 | 19.99 | 59.97 |
| 5 | East | 5 | 19.99 | 99.95 |
| 6 | South | 1 | 19.99 | 19.99 |
| 7 | East | 1 | 80.00 | 80.00 |

- South: qty 1 + 2 + 1 = 4. revenue 250.00 + 160.00 + 19.99 = 429.99
- North: qty 1 + 3 = 4. revenue 250.00 + 59.97 = 309.97
- East: qty 5 + 1 = 6. revenue 99.95 + 80.00 = 179.95
- Total qty 14. Total revenue 429.99 + 309.97 = 739.96; + 179.95 = 919.91

## csv-07 / csv-08

- csv-07: `-2` is not digits only → invalid_value row 1, quantity.
- csv-08: record 1 is valid; record 2 price `1.505` has three decimals → invalid_value row 2, unit_price.
