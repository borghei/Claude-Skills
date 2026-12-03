# Analyse Your Data with Claude: Data Analytics Skills

Give Claude a CSV, a SQL query or an A/B test export and get a verdict, the exact rows and values
at fault, and a fix for each. Eight skills, 35 offline Python tools, two agents; nothing is uploaded.

**Three fast wins from the repo root, on the bundled flawed samples:**

```bash
# 1. Profile a CSV: types, quality problems, a fix per column
python3 data-analytics/data-analyst/scripts/data_profiler.py data-analytics/data-analyst/assets/flawed_orders.csv

# 2. Check an A/B test: sample ratio, duplicate users, significance, effect size
python3 data-analytics/data-scientist/scripts/hypothesis_tester.py abtest --file data-analytics/data-scientist/assets/flawed_ab_test.csv --group-col variant --metric-col converted --unit-col user_id

# 3. Review a SQL query: wrong-result traps first, slow patterns second, rewritten SQL last
python3 data-analytics/data-analyst/scripts/query_optimizer.py data-analytics/data-analyst/assets/flawed_query.sql
```

Swap in your own file. All three exit `1` here because the samples are flawed on purpose.

## Real output

Verbatim from the commands above (trimmed to the verdict line and the first findings).

**1. Profile a CSV** (`data_profiler.py`, built on the shared `profile_core.py` library, exit 1):

```
FIX 10 issue(s) (4 high, 6 medium) + 2 note(s)
Read 122 rows x 11 columns from data-analytics/data-analyst/assets/flawed_orders.csv (CSV, delimiter ','). Rows are cited by file line (header = line 1).

1. [high] order_id: DUPLICATE_KEY
   Problem:  4 key value(s) appear more than once, e.g. 'ORD-1011' at line 12, line 52
   Rule:     a key must be unique
   Fix:      Deduplicate on 'order_id' before counting (keep the latest version of each row, e.g. ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY <updated_at> DESC) = 1). 4 extra row(s) inflate every count and sum.

9. [medium] customer_age: SENTINEL_VALUE
   Problem:  999 appears 3 times and sits far outside the other values (Q1 31.5, Q3 58): it looks like a missing-value code
   Fix:      Replace 999 with NULL in 'customer_age', then recompute; left in, it moves the mean from the true value (current mean 67.91).
```

**2. Check an A/B test** (`hypothesis_tester.py abtest`, exit 1). The variant looks like a win, and the
tool refuses to let you read it:

```
FIX 3 issue(s) before using this result
Read: rows=3795, groups={'control': 2000, 'treatment': 1795}, control=control, outcome=binary (0/1), comparisons=1, alpha=0.05, adjusted_alpha=0.05
Sample ratio check: observed {'control': 2000, 'treatment': 1795}, expected [1897.5, 1897.5], chi-square 11.074, p=0.0009

1. [high] CROSS_ARM_UNITS
   Problem:  35 user_id(s) appear in more than one arm, e.g. 'u11468' in control (line 54), treatment (line 2290)
   Fix:      Assignment leaked. Drop these 35 units from every arm (or keep only their first exposure) and find the bucketing bug before trusting any result.
...
3. [high] SAMPLE_RATIO_MISMATCH
   Fix:      Do not read the result. Find where units are lost or duplicated (redirects, bot filtering, late assignment, logging per arm) and re-run on a clean window.
```

**3. Review a SQL query** (`query_optimizer.py`, exit 1):

```
FIX 10 issue(s) (4 high, 6 medium) + 1 note(s)
Read 3 statement(s) (SELECT, SELECT, DELETE) over 15 line(s) from data-analytics/data-analyst/assets/flawed_query.sql.

1. [high] EQUALS_NULL (line 8)
   Quote:   AND c.cancelled_at = NULL
   Problem: 'c.cancelled_at = NULL' is never true: comparing with NULL yields unknown, so the filter drops every row
   Fix:     Write c.cancelled_at IS NULL.

2. [high] NOT_IN_SUBQUERY (line 9)
   Quote:   AND c.customer_id NOT IN (SELECT customer_id FROM refunds WHERE amount > 0);
   Fix:     Rewrite as NOT EXISTS (SELECT 1 FROM refunds x WHERE x.customer_id = c.customer_id AND amount > 0).
```

A `high` finding means the numbers are wrong, not just slow. Every tool ends with at most three ranked
next actions, and the SQL tool prints a mechanically rewritten query to review.

## Which skill do I need?

| My job | Skill | One command (from the repo root) |
|---|---|---|
| My CSV is messy, can I trust it | `data-analyst` | `python3 data-analytics/data-analyst/scripts/data_profiler.py <file.csv>` |
| Summarise this export for a report | `data-analyst` | `python3 data-analytics/data-analyst/scripts/report_generator.py <file.csv> --group-by <col> --metric <col>` |
| Is my SQL right and fast | `data-analyst` | `python3 data-analytics/data-analyst/scripts/query_optimizer.py <query.sql>` |
| Which statistical test fits my question | `statistical-analyst` | `python3 data-analytics/statistical-analyst/scripts/test_selector.py --input <question.json>` |
| Is this result significant | `statistical-analyst` | `python3 data-analytics/statistical-analyst/scripts/run_test.py --input <test.json>` |
| Do the numbers in my write-up match the results file | `data-storytelling` | `python3 data-analytics/data-storytelling/scripts/number_checker.py <results.csv> <draft.md>` |
| Which chart fits each question my data can answer | `data-storytelling` | `python3 data-analytics/data-storytelling/scripts/chart_recommender.py <results.csv>` |
| What do my survey responses say | `survey-analyzer` | `python3 data-analytics/survey-analyzer/scripts/survey_results.py <responses.csv> --questions <questions.json>` |
| Are my survey questions leading or double-barrelled | `survey-analyzer` | `python3 data-analytics/survey-analyzer/scripts/questionnaire_check.py <questions.json>` |
| Did the A/B test variant win | `data-scientist` | `python3 data-analytics/data-scientist/scripts/hypothesis_tester.py abtest --file <ab.csv> --group-col <c> --metric-col <c> --unit-col <c>` |
| How big a sample do I need | `data-scientist` | `python3 data-analytics/data-scientist/scripts/hypothesis_tester.py sample-size --baseline 0.08 --mde 0.10 --daily-traffic 4000` |
| Which features leak the target | `data-scientist` | `python3 data-analytics/data-scientist/scripts/feature_selector.py <train.csv> --target <col>` |
| Is my model better than a baseline | `data-scientist` | `python3 data-analytics/data-scientist/scripts/model_evaluator.py <predictions.csv>` |
| Which of my training runs is best | `data-scientist` | `python3 data-analytics/data-scientist/scripts/experiment_tracker.py compare --log-file <runs.json>` |
| Build or review a dbt model | `analytics-engineer` | `python3 data-analytics/analytics-engineer/scripts/quality_scorer.py --model <name> --manifest <manifest.json>` |
| What breaks if I change this model | `analytics-engineer` | `python3 data-analytics/analytics-engineer/scripts/impact_analyzer.py --model <name> --manifest <manifest.json>` |
| Did my schema change break consumers | `analytics-engineer` | `python3 data-analytics/analytics-engineer/scripts/schema_diff.py --source <prod.json> --target <dev.json>` |
| Metric layer and KPI definitions | `business-intelligence` | `python3 data-analytics/business-intelligence/scripts/metric_validator.py --definitions <metrics.json>` |
| Dashboard design | `business-intelligence` | `python3 data-analytics/business-intelligence/scripts/dashboard_spec_generator.py --definitions <kpis.json>` |
| Will people ignore or misread my dashboard | `business-intelligence` | `python3 data-analytics/business-intelligence/scripts/dashboard_reviewer.py <dashboard_spec.json>` |
| Is my KPI on target | `business-intelligence` | `python3 data-analytics/business-intelligence/scripts/kpi_tracker.py --definitions <kpis.json> --data <data.csv>` |
| Has production data drifted | `ml-ops-engineer` | `python3 data-analytics/ml-ops-engineer/scripts/drift_detector.py --reference <train.csv> --current <live.csv>` |
| Is my training pipeline safe to deploy | `ml-ops-engineer` | `python3 data-analytics/ml-ops-engineer/scripts/pipeline_validator.py <pipeline.json>` |
| Which model version to promote | `ml-ops-engineer` | `python3 data-analytics/ml-ops-engineer/scripts/model_registry.py --registry <registry.json> compare --name <model> --versions v1 v2` |

Run any tool with `--help` for every option. Overlaps: `data-analyst` explores once, `business-intelligence`
builds the repeatable dashboard; `data-scientist` builds and judges the model, `ml-ops-engineer` ships
and watches it; `analytics-engineer` builds the trusted tables both of the others read.
`profile_core.py` and `stats_core.py` are shared libraries, not commands.

## Agents: hand over the whole job

The skills are tools you run. The agents run them in order, read the output and answer in one verdict.

| Agent | Hand it | It does |
|---|---|---|
| `cs-data-analyst` | A CSV/JSON export, a SQL file, a survey export or a report draft, "what does this say / can I trust it / do these groups differ" | Profile gate, then SQL check, summary report, a significance test for every claimed difference, a number and finding check of a write-up (`data-storytelling`), survey results (`survey-analyzer`), a dashboard spec review, and a paste-ready table. Says "provisional" until the data is fixed. |
| `cs-data-scientist` | "How long must this test run", an experiment export, a training table, a predictions file or a runs log | Sizes the experiment, reads out the A/B test, screens features for leakage, judges the model against baseline. Never says "significant" or "winner" without a test run. |

Both stop and list what is missing instead of inventing input, and never substitute the sample files
for your data. Install:

```bash
# Claude Code plugin: all eight skills plus both agents
/plugin marketplace add borghei/Claude-Skills
/plugin install data-analytics-skills@claude-code-skills

# or one agent with its skills, via the CLI
npx @borghei/claude-skills add-agent cs-data-analyst
npx @borghei/claude-skills add-agent cs-data-scientist
```

Then ask in plain words: "Use cs-data-analyst on `orders.csv`: did the pro plan convert better than free?"

## Workflows

**A. Messy export to tested claim (profile, fix, report, test).**

```bash
A=data-analytics/data-analyst; S=data-analytics/statistical-analyst; W=$(mktemp -d)
# 1. Profile first. Exit 1 lists each problem with line numbers and a fix.
python3 $A/scripts/data_profiler.py $A/assets/flawed_orders.csv
# 2. Fix the file at the source (the "Fix:" lines give pandas/SQL), then re-profile until exit 0.
python3 $A/scripts/data_profiler.py $A/assets/sound_orders.csv
# 3. Summary report with a breakdown, and a test input comparing two groups
python3 $A/scripts/report_generator.py $A/assets/sound_orders.csv --group-by plan --metric amount \
  --test-json $W/test.json --test-on is_paid --test-groups free,pro
# 4. Test the difference you are about to claim
python3 $S/scripts/run_test.py --input $W/test.json --comparisons 1
```

Step 4 on the sound sample ends with `PASS: two-proportion z ran with no assumption warning` and
`Verdict: Significant with a large effect. Act on it.` Count every pair you compare in `--comparisons`;
the alpha is adjusted for it.

**B. Plan, read out and sanity-check an experiment.**

```bash
D=data-analytics/data-scientist
# 1. How many users per arm, and how many days at your traffic
python3 $D/scripts/hypothesis_tester.py sample-size --baseline 0.08 --mde 0.10 --daily-traffic 4000
# 2. After the run: SRM, repeated and cross-arm users, then the test (exit 1 means do not read the winner)
python3 $D/scripts/hypothesis_tester.py abtest --file $D/assets/sound_ab_test.csv --group-col variant --metric-col converted --unit-col user_id
# 3. Counts only, no unit-level file
python3 $D/scripts/hypothesis_tester.py proportion --successes-a 412 --trials-a 5000 --successes-b 471 --trials-b 5000
```

**C. From features to a shipped model (screen, evaluate, watch).**

```bash
D=data-analytics/data-scientist; M=data-analytics/ml-ops-engineer
# 1. Leakage and dead features before training (flawed sample flags MISSINGNESS_LEAK and LEAKAGE)
python3 $D/scripts/feature_selector.py $D/assets/flawed_churn.csv --target churned
# 2. Beat the baseline? (flawed sample: BELOW_BASELINE, accuracy 0.3387 vs 0.8888 for always guessing the majority)
python3 $D/scripts/model_evaluator.py $D/assets/flawed_predictions.csv
# 3. Pipeline gates, then drift once live
python3 $M/scripts/pipeline_validator.py $M/assets/flawed_pipeline.json
python3 $M/scripts/drift_detector.py --reference $M/assets/reference.csv --current $M/assets/current_drifted.csv
```

## Exit codes, formats, privacy

| Exit | Meaning | Output starts with |
|---|---|---|
| `0` | Clean or done | `PASS` |
| `1` | Findings you must act on | `FIX n issue(s)` |
| `2` | Unusable input: missing, empty, wrong shape | `BLOCKED: <reason>` (dbt and BI tools: `error: <reason>`) |

A missing file prints one line, such as `BLOCKED: file not found: nope.csv`, and exits `2`; no tool prints a traceback.
Check `$?` in scripts and CI: `1` is not a crash, it is the tool doing its job.

- **Input:** CSV, TSV, JSON and JSONL exports (header row, one record per row; the delimiter is
  detected) for the data tools. Definitions, manifests, registries and test inputs are JSON. SQL is a
  `.sql` file or `--sql "<query>"`. Rows in findings are cited by file line, header = line 1.
- **Output:** text by default, `--format json` for machines. Missing values are reported as missing,
  never scored as zero.
- **Samples:** every skill ships `assets/` with a sound file (exit 0), a flawed one (exit 1) and a
  malformed one (exit 2), plus `assets/contract.json` listing the runs CI replays.
- **Privacy:** every tool reads local files, uses only the Python standard library (no pandas, numpy
  or network calls) and writes nothing outside the current directory except to a path you pass. Your
  data never leaves your machine through these tools. When Claude itself reads a file you point it at,
  that is a normal Claude Code session, so keep regulated data out of it as you would anywhere else.

## Working in this directory

**Tool rules (all scripts in `data-analytics/*/scripts/`):**
- Standard library only; no LLM or API calls.
- Positional input or `--input`/`--file`; `--format text|json`; `--help` exits 0.
- Exit codes 0/1/2 as above, and a fix for every finding. Thresholds that are rules of thumb say
  "heuristic"; external benchmarks carry a source and year.
- Different input must give different output: no canned data except behind `--demo`.
- Add or change a tool: update the skill's `assets/contract.json`, keep a sound, flawed and malformed
  sample, and run `python3 scripts/skill_contract_check.py` (see `../standards/output-standard.md`).

**Skill docs:** SKILL.md shows one real command with an excerpt of its real output. Define KPIs
precisely, cite methodology (Kimball, dbt best practices) and cover data governance and privacy.

**Agents:** `agents/cs-data-analyst.md` and `agents/cs-data-scientist.md` follow the template in
`../agents/CLAUDE.md`: a verdict, grounded findings, a fix each, at most three next actions.

## Related domains

- **Engineering:** data and ML engineering, ingestion and infrastructure: `../engineering/`
- **Product Team:** user analytics, metrics-driven decisions: `../product-team/`
- **Finance:** financial analysis, forecasting: `../finance/`
- **Business & Growth:** revenue analytics, customer health: `../business-growth/`
- **Standards:** `../standards/output-standard.md`; **main guide:** `../CLAUDE.md`

---

**Last Updated:** December 2026
**Skills:** 8 (data-analyst, data-scientist, statistical-analyst, analytics-engineer, business-intelligence, ml-ops-engineer, data-storytelling, survey-analyzer), 2 agents
