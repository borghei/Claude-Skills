# Input formats

Read this before preparing the files for `case_study_scaffold.py` and `proof_checker.py`. Samples that
run: `assets/sample_notes.md`, `assets/sample_metrics.json`, `assets/sample_draft.md`.

## Interview notes (markdown)

```markdown
# Customer interview: Alderbrook Supply Co.

Company: Alderbrook Supply Co.
Industry: wholesale distribution
Size: 240 employees
Contact: Marta Lindqvist, Director of Operations
Product: RouteLedger freight invoice audit

## Challenge
- What was happening before, in their words.

## Approach
- What they tried, why they chose you, how the rollout went.

## Results
- Qualitative outcomes. Numbers belong in the metrics file.

## Quotes
> "Exact words." - Name, Role, Company (approved 2026-10-02)
```

- `Company:` and `Contact: Name, Role` are the two fields the scaffold requires. `Industry:`, `Size:`,
  `Product:` are shown when present.
- Headings are matched by meaning: Challenge / Problem / Situation; Approach / Solution / Rollout;
  Results / Outcome / Impact; Quotes. Other headings are ignored.
- A quote is any blockquote (`>`), anywhere, or any line under a Quotes heading. Attribution follows a
  dash: `Name, Role, Company` or `Name, Role at Company`.
- Approval status goes in parentheses or after the attribution: `approved`, `pending` (also awaiting,
  requested, draft) or `not approved` (also declined, rejected). No status means "not recorded", which the
  tools report as missing, never as approved.
- A number written in the notes is a recollection until it appears in the metrics file.

## Metrics (JSON)

```json
{
  "metrics": [
    {"metric": "Invoice dispute resolution time", "before": 18, "after": 6, "unit": "days",
     "period": "first 90 days after go-live", "source": "RouteLedger dispute log, exported 2026-09-30"}
  ],
  "facts": [{"label": "employees", "value": 240, "source": "customer interview"}]
}
```

A bare JSON list of metric objects also works. Fields:

| Field | Meaning | If missing |
|---|---|---|
| `metric` | What was measured | the entry cannot be used; an entry list with no names is unusable input |
| `before` | The baseline value | reported as missing; the result is not stated as a change |
| `after` | The value now | reported as missing |
| `unit` | days, %, USD ... | reported as missing |
| `period` | The window the result covers | reported as missing; a draft result then has no timeframe to cite |
| `source` | Where the number comes from (export, report, ledger) | reported as missing |

`before` and `after` may be numbers or strings such as `"$4,200"` or `"18 days"`. A value that is
present but not a number (`"n/a"`) is reported as unreadable, never read as zero.

`facts` hold numbers that are not results (head count, depots, contract length) so the checker can trace
them. Every number in a draft must match a before, after, change, percentage change, ratio, a fact, or a
number in a `period`.

## Draft (markdown)

Any markdown case study of at least 20 words. A front-matter block is ignored. Quotes are blockquotes
with a dash attribution; an approval line goes directly under the quote:

```markdown
> "Exact words."
>
> — Name, Role, Company
<!-- approval: approved (2026-10-02) -->
```

Strip the `<!-- approval -->` comments before publishing.
