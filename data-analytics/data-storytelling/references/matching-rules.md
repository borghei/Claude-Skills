# How `number_checker.py` matches figures

These are the tool's own rules, not a published standard. Change the tolerance with `--tolerance`.

## What a draft figure can match

For every figure in the draft the tool builds the values it could legitimately quote from the file:

- each cell, and for rate columns (name contains rate, share, pct, conversion and so on) the same value as a percent
- total, mean, median, min, max and non-missing count of each numeric column
- each row's share of its column total
- the change between every pair of rows (earlier to later), as a difference, a percent change, a multiple and, for rate columns, a difference in percentage points (up to 40 rows; consecutive and first-to-last beyond that)
- ratios between pairs of columns, per row and in total (revenue per order)
- group totals, means and shares for each category column with 2 to 20 values

A figure with `%` matches percent-type values; `pp`, `points` or `percentage points` match point differences only; `2x` matches multiples; an amount (`$1.2M`, `44k`) matches amounts, with the suffix scaled.

## Match, tolerance and rounding

1. A figure matches exactly when the data value rounds to it at the precision the draft shows (HALF_UP). `12.4%` matches 12.43 and 12.36.
2. Otherwise it matches within tolerance when it is within `--tolerance` percent of the value (default 1.0). This is reported as `rounding-differs`: the draft's rounding is not the data's.
3. Otherwise it is `unmatched`, with the nearest value if one is within 25%.

## What is skipped

Bare integers 0 to 10 with no unit, four-digit years, dates, quarter labels (Q3), versions, p-values and confidence levels, link targets, code spans and list numbers.

## Claims the tool checks beyond single figures

- Direction: "rose"/"fell" near a change that goes the other way, and "fell from A to B" with B above A.
- Bounds: "over X" or "under X" when a data value for a column named in the sentence sits within 10% of X on the wrong side.
- Multiples: "doubled", "tripled", "halved" against the ratios between rows of the column named in the sentence (accepts within 5%).

Each of these is an internal heuristic. A column is "named in the sentence" when every word of its name (underscores split, plural dropped) appears in that sentence.
