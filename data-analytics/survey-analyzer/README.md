# Survey Analyzer

Analyse a survey export and check a questionnaire before you send it. Two command-line tools, Python
standard library only, nothing uploaded. The full guide is [SKILL.md](SKILL.md).

**What it does not do:** it does not fetch survey data, weight responses or run significance tests.
You export the CSV; the tools report counts, intervals and findings, and flag small n rather than hiding it.

## Quick start

From this folder, on the bundled samples:

```bash
python3 scripts/survey_results.py assets/sample_responses.csv --questions assets/sample_questions.json
python3 scripts/survey_results.py assets/sample_responses.csv --questions assets/sample_questions.json --segment plan
python3 scripts/survey_results.py assets/flawed_responses.csv --questions assets/sample_questions.json --segment region
python3 scripts/survey_results.py assets/sample_responses.csv --questions assets/sample_questions.json --themes assets/sample_themes.json
python3 scripts/questionnaire_check.py assets/flawed_questions.json
```

Swap in your own files. Both tools take `--format json` and `--help`.

| Tool | You hand it | You get |
|---|---|---|
| `survey_results.py` | Responses CSV, optional questions JSON, `--segment`, `--themes` | Completion, item non-response, rating distributions and top-box with Wilson intervals, cross-tab with small-cell warnings, theme counts, a paste-ready table |
| `questionnaire_check.py` | Questions JSON | Leading or double-barrelled questions, unbalanced scales, missing none/N-A options, overlapping or gapped numeric ranges, with rewrites |

## Exit codes

`0` clean, `1` findings to act on, `2` unusable input (one line on stderr). Each tool ships a sound,
a flawed and a malformed input; `assets/contract.json` lists the runs CI checks.

Thresholds marked "internal heuristic" are rules of thumb; see [references/survey-methods.md](references/survey-methods.md).
