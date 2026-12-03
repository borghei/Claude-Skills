# Survey Methods Behind the Tools

What the numbers in `survey_results.py` and the rules in `questionnaire_check.py` mean, where each
threshold comes from, and which ones you can change. Everything labelled "internal heuristic" is a
rule of thumb chosen for this skill, not a published standard. Check the current guidance of your
survey platform and your own methodology before treating any threshold as a rule.

## Intervals: Wilson score

Every share is shown with a 95% Wilson score interval (Wilson, 1927, "Probable inference, the law of
succession, and statistical inference", Journal of the American Statistical Association). Unlike the
textbook normal interval, it stays inside 0 to 100% and behaves at small n and at shares near 0 or 1.
The interval assumes respondents are a simple random sample of the group you care about. A survey
that only reached people who answered an email has a response bias the interval cannot see; the
interval measures sampling noise, not who chose to reply.

Reading two intervals: when the interval for group A does not overlap the interval for group B, the
gap is large enough to report. When they overlap, the data does not support calling it a difference,
although a formal test might still find one (overlapping intervals are the conservative reading).
The cross-tab prints this comparison only for the highest and lowest group.

## Top-box

Top-2-box is the share of valid answers on the top two points of the scale (4-5 on a 5-point scale,
6-7 on a 7-point scale). `--top-n` changes the width. It is a reporting convention, not a standard:
state which scale and which points you used. "N/A" and "not applicable" answers and blanks are not in
the denominator; they are counted and shown beside n.

## Small n, `--min-n` (default 30)

Internal heuristic. Below 30 answers a 95% interval around a 50% share is wider than plus or minus
18 points, so item rankings and group comparisons are mostly noise. The tool does not hide small
groups: it prints the interval, marks the line `[SMALL n=...]`, and raises a finding. Change the
limit with `--min-n` if your decision tolerates wider intervals.

## Small cells (cross-tab single-choice questions)

Internal heuristic: a segment-by-option cell with fewer than 5 respondents is flagged. A common rule
of thumb in contingency-table analysis, often attributed to Cochran (1954), asks for expected cell
counts of at least 5 before trusting a chi-square test. This tool has no test; it applies a simplified
version to observed counts to warn that a percentage rests on a handful of people.

## Completion and item non-response

- Completed = answered every required question (a question is required unless the questions file
  says `"required": false`). Blank means empty, `null`, `nan` or `#N/A`; `N/A` and `not applicable`
  are answers, not blanks.
- `--completion` (default 0.70) and `--item-nonresponse` (default 0.20) are internal heuristics.
- Rows with no answer to any question are excluded and reported; they are page views, not responses.
- Straightlining: 4 or more rating items, more than 10% of respondents giving one identical value
  to every item they answered. Internal heuristic; it can be genuine on a satisfied panel.

## Open-text themes

Each theme is a list of keywords; a keyword matches the start of a word, case-insensitive ("price"
finds "prices"; "confus" finds "confusing"). A response counts under every theme it matches. The
tool lists the most frequent words in unmatched answers so you can extend the list. It is counting
keywords, not reading meaning: negation ("not expensive") and sarcasm count as a match. Read the
quoted examples before reporting a theme percentage. Edit `references/themes.json` or pass your own
file with `--themes`.

## Questionnaire rules

All rules are internal heuristics driven by `references/question-rules.json` (editable, and passed
with `--rules`):

| Finding | What it looks for | Typical false alarm |
|---|---|---|
| leading-question | phrases such as "don't you agree" or loaded adjectives such as "amazing" in the question text | A loaded word inside a quotation you are asking about |
| double-barrelled | "and", "or", "and/or", "&" or "/" in a likert, single or numeric question | "How often do you use email or chat?" can be one concept |
| unbalanced-scale | count of positive and negative labels (word lists) differs | Labels in another language, or words missing from the lists |
| scale-unlabelled / scale-labels-mismatch / scale-length | points without labels, label count differs from points, fewer than 3 or more than 11 points | A deliberate 2-point agree/disagree |
| missing-escape | single or multi question whose options have none, n/a, don't know, prefer not, other | A question every respondent can answer from the list |
| overlapping-ranges / range-gap | options that parse as numeric bands share a value, skip an integer, or stop below an open top band | Decimal bands (gap check applies to whole numbers only) |

The checker flags a question as "possible", quotes it, and proposes wording. You decide.

## Platform exports

Typeform, Google Forms and most survey tools export one row per response and one column per question.
Multi-select answers arrive either as one cell, separated by commas or semicolons (the tool detects
`;` first, then `,`; set `"separator"` on the question to override), or as one column per option
(not supported; combine them or analyse each as a single-choice 0/1 column). Column headers vary by
platform and version, so the questions file maps ids to the headers in your export. Check your
platform's current export format.
