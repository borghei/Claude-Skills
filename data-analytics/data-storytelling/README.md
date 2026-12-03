# Data Storytelling

Check that an analysis write-up says what the data says. Three command-line tools, Python standard
library only. The full guide is [SKILL.md](SKILL.md).

**What it does not do:** it does not run statistical tests, draw charts or fetch data. You supply the
results (CSV or JSON) and the draft (markdown); missing cells are reported as missing, never as zero.

## Quick start

From this folder, on the bundled samples:

```bash
python3 scripts/number_checker.py assets/sample_results.csv assets/flawed_numbers_draft.md
python3 scripts/finding_checker.py assets/flawed_story_draft.md --data assets/flawed_survey.csv
python3 scripts/chart_recommender.py assets/sample_regions.csv --spec assets/flawed_chart_spec.json
```

Swap in your own files. Every tool takes `--format json` and `--help`.

| Tool | Checks |
|---|---|
| `number_checker.py` | every figure in the draft against the data: unmatched, percent vs points, direction, rounding, "over 50%" and "doubled" claims |
| `finding_checker.py` | title states a finding, small-n caveat, causal wording, "significant" without a test |
| `chart_recommender.py` | a chart per data shape; pie with many slices, dual axis, truncated bar axis in a spec |

## Exit codes

`0` clean, `1` findings, `2` unusable input (one `BLOCKED:` line on stderr, never a traceback).
`assets/contract.json` lists the sound, flawed and malformed run of each tool.

Thresholds are internal heuristics and labelled so in the output; chart limits live in
`references/chart-rules.json`. Check them against your own style guide.
