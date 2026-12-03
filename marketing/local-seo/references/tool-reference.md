# Tool reference

All three commands read your files, print what they read, end with a verdict (`PASS` or
`FIX n issues`), exit `0` clean, `1` findings, `2` unusable input (one `BLOCKED:` line on stderr, no
traceback). `--format json` returns the same report with `verdict`, `input`, `findings`,
`next_actions` and `result`. At most three next actions are listed.

## nap_audit.py

```bash
python3 scripts/nap_audit.py profile.json citations.csv [--format json]
```

**Profile JSON:** `name`, `address` (a string, or `{line1, line2, city, region, postal_code}`),
`phone`, `website`, optional `hours`. **Citations CSV:** a `source` column plus any of `name`,
`address`, `phone`, `website`, `hours`. Header aliases such as `business_name`, `directory`, `url` and
`telephone` are accepted. A blank cell is reported as not compared, never as a mismatch.

What it normalises before comparing: street words (St/Street, Ave/Avenue, N/North), suite markers
(`Suite 200`, `Ste. 200`, `#200`, `Unit 200`), ZIP+4, phone punctuation, country code and extension,
`www.` and scheme on websites, legal suffixes (LLC, Inc) and a leading "The" on names.

Findings: `name-variant`, `name-conflict`, `address-mismatch`, `suite-conflict`, `suite-missing`,
`phone-mismatch`, `website-mismatch`, `hours-conflict`, `duplicate-listing`.

Hours in a CSV cell: `Mon-Fri 9am-5pm; Sat 10-2; Sun closed` or `Monday 08:00-17:00; ...`. Several
ranges in a day are joined with `&`. Text it cannot read is listed under "Missing or unreadable".

## profile_audit.py

```bash
python3 scripts/profile_audit.py profile.json [--rules my_rules.json] [--format json]
```

Fields: `name`, `real_world_name` (optional but sharpens the name check), `address` or `service_area`,
`phone`, `website`, `primary_category`, `categories` (additional), `hours`, `photos` (a count),
`attributes` (a list), `services` (optional list). `photos` or `attributes` left out is reported as
not provided; `0` or `[]` is a finding.

Findings: `keyword-stuffed-name`, `name-too-long`, `primary-category-missing`, `category-duplicate`,
`too-many-categories`, `hours-missing`, `hours-incomplete`, `hours-conflict`, `photos-low`,
`attributes-empty`, `missing-field`. Writes a paste-ready suggested name when the name is flagged.

## review_audit.py

```bash
python3 scripts/review_audit.py reviews.csv [--as-of 2026-12-01] [--rules my_rules.json] [--format json]
```

CSV columns: `date`, `rating` (1-5), `text`, `replied` (yes/no), `reply_date`. Aliases such as `stars`,
`comment`, `response_date` are accepted. A blank `replied` cell is unknown and left out of the rate.
The trend compares the last 90 days with the 90 before, ending on the newest review (or `--as-of`),
and is skipped when either window has fewer than the minimum reviews.

Findings: `reply-rate-low`, `unanswered-negative-review`, `reply-latency-high`, `reply-very-late`,
`rating-decline`, `no-recent-reviews` (only with `--as-of`). Prints a reply queue, worst rating first.

## Library modules (not commands)

`local_cli.py` (loading, findings, report), `local_norm.py` (name, address, phone, website),
`local_hours.py` (hours parsing and comparison).
