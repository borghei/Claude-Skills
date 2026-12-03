---
name: revenue-operations
description: >
  Checks a sales pipeline export, forecast-vs-actual history and SaaS financials
  against coverage, aging, concentration, MAPE/bias and GTM-efficiency rules, and
  returns findings with the number to change. Use when reviewing pipeline health
  before a forecast call, measuring forecast accuracy, or auditing Magic Number,
  LTV:CAC, CAC payback, burn multiple, Rule of 40 and NDR for a board or QBR.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: business-growth
  domain: revenue-ops
  updated: 2026-03-31
  tags: [revops, pipeline, forecast, gtm-efficiency, saas-metrics]
---
# Revenue Operations

Pipeline analysis, forecast accuracy tracking, and GTM efficiency measurement for SaaS revenue teams.

## Table of Contents

- [Quick Start](#quick-start)
- [Tools Overview](#tools-overview)
  - [Pipeline Analyzer](#1-pipeline-analyzer)
  - [Forecast Accuracy Tracker](#2-forecast-accuracy-tracker)
  - [GTM Efficiency Calculator](#3-gtm-efficiency-calculator)
- [Revenue Operations Workflows](#revenue-operations-workflows)
  - [Weekly Pipeline Review](#weekly-pipeline-review)
  - [Forecast Accuracy Review](#forecast-accuracy-review)
  - [GTM Efficiency Audit](#gtm-efficiency-audit)
  - [Quarterly Business Review](#quarterly-business-review)
- [Reference Documentation](#reference-documentation)
- [Templates](#templates)

---

## Clarify First

Before running the analysis, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Which analysis:** pipeline health, forecast accuracy, or GTM efficiency (selects the script and its input schema).
- **Quota / target:** the number pipeline coverage and Magic Number are measured against.
- **Data export readiness:** deals with stage/value/age/close-date, or forecast-vs-actual periods (the tools consume specific JSON; forecast trend needs 4+ periods).
- **Company stage + sales motion:** seed vs growth, PLG vs enterprise (benchmarks vary widely by stage and motion).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

Run from this skill's folder. Each tool reads your JSON export (positional path or `--input`).

```bash
python3 scripts/pipeline_analyzer.py assets/sample_pipeline_data.json
python3 scripts/forecast_accuracy_tracker.py assets/sample_forecast_data.json
python3 scripts/gtm_efficiency_calculator.py assets/sample_gtm_data.json --format json
```

Real output of `python3 scripts/pipeline_analyzer.py assets/flawed_pipeline_data.json` (excerpt):

```text
Pipeline read: 17 of 17 deals (15 open, 2 won, 0 lost)
Coverage: $1.75M open / $900.0K quota = 1.95x (target 3x (internal heuristic))
Stage reach (snapshot proxy, not cohort conversion): Discovery->Qualification 12/17; Qualification->Proposal 9/12; Proposal->Negotiation 5/9; Negotiation->Closed Won 2/5

Findings
1. [high] coverage: open pipeline $1.75M vs quota $900.0K = 1.95x
   Rule: 3x open pipeline / quota (internal heuristic; the right ratio is 1 / win rate)
   Fix: Add $945.0K of qualified open pipeline to reach 3x, about 8 deals at your current average open-deal size; or re-base the quota if it is stale.
2. [high] concentration: Horizon Telecom (D014): $900.0K = 51.3% of open pipeline
   Rule: >40% high, >25% medium (internal heuristic)
   Fix: Build pipeline so no single deal exceeds 25%: need $1.84M more open pipeline excluding Horizon Telecom, and give this deal an exec sponsor and a mutual close plan.
3. [medium] aging: Vertex Solutions (D011) in Proposal: 95 days old, $110.0K
...

FIX 7 issues
```

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: no findings. Yellow GTM metrics appear under "Watch" and do not fail. |
| 1 | Findings: each quotes your value, the rule and threshold, and a concrete fix |
| 2 | Unusable input: missing file, invalid JSON, wrong shape, no usable rows (one `BLOCKED:` line, no traceback) |

All three accept `--format text|json` (`--json` is a legacy alias). Anything the input cannot support
(no cycle length, no lost deals, zero denominators, fewer than 4 periods for a trend) is listed under
"Not assessed" / "Not computed" and is never scored as 0 or filled with a default. All thresholds are
internal rules of thumb and are labelled as such; the three samples in `assets/` are
`sample_*` (exit 0), `flawed_*` (exit 1) and `malformed_*` (exit 2).

---

## Tools Overview

### 1. Pipeline Analyzer

Analyzes sales pipeline health including coverage ratios, stage conversion rates, deal velocity, aging risks, and concentration risks.

**Input:** JSON file with deals, quota, and stage configuration
**Output:** Coverage ratios, conversion rates, velocity metrics, aging flags, risk assessment

**Usage:**

```bash
# Text report (human-readable)
python3 scripts/pipeline_analyzer.py --input pipeline.json --format text

# JSON output (for dashboards/integrations)
python3 scripts/pipeline_analyzer.py --input pipeline.json --format json
```

**Key Metrics Calculated:**
- **Pipeline Coverage Ratio** -- Total pipeline value / quota target (3x threshold, internal heuristic)
- **Stage Conversion Rates** -- Stage-to-stage progression rates
- **Sales Velocity** -- (Open deals x Avg Won Deal Size x Win Rate) / Avg Cycle; only when `lost_stages` and closed deals are present
- **Deal Aging** -- Flags open deals older than 2x `average_cycle_days` (derived from won deals only if omitted)
- **Concentration Risk** -- Warns when >40% of pipeline is in a single deal
- **Quarter Coverage** -- Per-quarter coverage when `quarterly_quota` is given; past-due close dates when `as_of` (or `--as-of`) is given

**Input Schema:**

```json
{
  "quota": 500000,
  "stages": ["Discovery", "Qualification", "Proposal", "Negotiation", "Closed Won"],
  "average_cycle_days": 45,
  "as_of": "2025-02-01",
  "lost_stages": ["Closed Lost"],
  "deals": [
    {
      "id": "D001",
      "name": "Acme Corp",
      "stage": "Proposal",
      "value": 85000,
      "age_days": 32,
      "close_date": "2025-03-15",
      "owner": "rep_1"
    }
  ]
}
```

### 2. Forecast Accuracy Tracker

Tracks forecast accuracy over time using MAPE, detects systematic bias, analyzes trends, and provides category-level breakdowns.

**Input:** JSON file with forecast periods and optional category breakdowns
**Output:** MAPE score, bias analysis, trends, category breakdown, accuracy rating

**Usage:**

```bash
# Track forecast accuracy
python3 scripts/forecast_accuracy_tracker.py forecast_data.json --format text

# JSON output for trend analysis
python3 scripts/forecast_accuracy_tracker.py forecast_data.json --format json
```

**Key Metrics Calculated:**
- **MAPE** -- Mean Absolute Percentage Error: mean(|actual - forecast| / |actual|) x 100
- **Forecast Bias** -- Over-forecasting (positive) vs under-forecasting (negative) tendency
- **Period Trends** -- Improving, stable, or declining accuracy over time
- **Category Breakdown** -- Accuracy by rep, product, segment, or any custom dimension

**Accuracy thresholds (internal heuristics, not published benchmarks; findings fire above 15% MAPE, 10% net bias, 25% on one rep/segment):**
| Rating | MAPE Range | Interpretation |
|--------|-----------|----------------|
| Excellent | <10% | Highly predictable, data-driven process |
| Good | 10-15% | Reliable forecasting with minor variance |
| Fair | 15-25% | Needs process improvement |
| Poor | >25% | Significant forecasting methodology gaps |

**Input Schema:**

```json
{
  "forecast_periods": [
    {"period": "2025-Q1", "forecast": 480000, "actual": 520000},
    {"period": "2025-Q2", "forecast": 550000, "actual": 510000}
  ],
  "category_breakdowns": {
    "by_rep": [
      {"category": "Rep A", "forecast": 200000, "actual": 210000},
      {"category": "Rep B", "forecast": 280000, "actual": 310000}
    ]
  }
}
```

### 3. GTM Efficiency Calculator

Calculates core SaaS GTM efficiency metrics with industry benchmarking, ratings, and improvement recommendations.

**Input:** JSON file with revenue, cost, and customer metrics
**Output:** Magic Number, LTV:CAC, CAC Payback, Burn Multiple, Rule of 40, NDR with Green/Yellow/Red against rule-of-thumb thresholds (no percentile claims). Only Red is a finding. Missing fields are derived where possible (net new ARR from current - prior ARR) and reported as derived.

**Usage:**

```bash
# Calculate all GTM efficiency metrics
python3 scripts/gtm_efficiency_calculator.py gtm_data.json --format text

# JSON output for dashboards
python3 scripts/gtm_efficiency_calculator.py gtm_data.json --format json
```

**Key Metrics Calculated:**

| Metric | Formula | Target |
|--------|---------|--------|
| Magic Number | Net New ARR / Prior Period S&M Spend | >0.75 |
| LTV:CAC | (ARPA x Gross Margin / Churn Rate) / CAC | >3:1 |
| CAC Payback | CAC / (ARPA x Gross Margin) months | <18 months |
| Burn Multiple | Net Burn / Net New ARR | <2x |
| Rule of 40 | Revenue Growth % + FCF Margin % | >40% |
| Net Dollar Retention | (Begin ARR + Expansion - Contraction - Churn) / Begin ARR | >110% |

**Input Schema:**

```json
{
  "revenue": {
    "current_arr": 5000000,
    "prior_arr": 3800000,
    "net_new_arr": 1200000,
    "arpa_monthly": 2500,
    "revenue_growth_pct": 31.6
  },
  "costs": {
    "sales_marketing_spend": 1800000,
    "cac": 18000,
    "gross_margin_pct": 78,
    "total_operating_expense": 6500000,
    "net_burn": 1500000,
    "fcf_margin_pct": 8.4
  },
  "customers": {
    "beginning_arr": 3800000,
    "expansion_arr": 600000,
    "contraction_arr": 100000,
    "churned_arr": 300000,
    "annual_churn_rate_pct": 8
  }
}
```

---

## Revenue Operations Workflows

### Weekly Pipeline Review

Use this workflow for your weekly pipeline inspection cadence.

1. **Generate pipeline report:**
   ```bash
   python3 scripts/pipeline_analyzer.py --input current_pipeline.json --format text
   ```

2. **Review key indicators:**
   - Pipeline coverage ratio (is it above 3x quota?)
   - Deals aging beyond threshold (which deals need intervention?)
   - Concentration risk (are we over-reliant on a few large deals?)
   - Stage distribution (is there a healthy funnel shape?)

3. **Document using template:** Use `assets/pipeline_review_template.md`

4. **Action items:** Address aging deals, redistribute pipeline concentration, fill coverage gaps

### Forecast Accuracy Review

Use monthly or quarterly to evaluate and improve forecasting discipline.

1. **Generate accuracy report:**
   ```bash
   python3 scripts/forecast_accuracy_tracker.py forecast_history.json --format text
   ```

2. **Analyze patterns:**
   - Is MAPE trending down (improving)?
   - Which reps or segments have the highest error rates?
   - Is there systematic over- or under-forecasting?

3. **Document using template:** Use `assets/forecast_report_template.md`

4. **Improvement actions:** Coach high-bias reps, adjust methodology, improve data hygiene

### GTM Efficiency Audit

Use quarterly or during board prep to evaluate go-to-market efficiency.

1. **Calculate efficiency metrics:**
   ```bash
   python3 scripts/gtm_efficiency_calculator.py quarterly_data.json --format text
   ```

2. **Benchmark against targets:**
   - Magic Number signals GTM spend efficiency
   - LTV:CAC validates unit economics
   - CAC Payback shows capital efficiency
   - Rule of 40 balances growth and profitability

3. **Document using template:** Use `assets/gtm_dashboard_template.md`

4. **Strategic decisions:** Adjust spend allocation, optimize channels, improve retention

### Quarterly Business Review

Combine all three tools for a comprehensive QBR analysis.

1. Run pipeline analyzer for forward-looking coverage
2. Run forecast tracker for backward-looking accuracy
3. Run GTM calculator for efficiency benchmarks
4. Cross-reference pipeline health with forecast accuracy
5. Align GTM efficiency metrics with growth targets

---

## Reference Documentation

| Reference | Description |
|-----------|-------------|
| [RevOps Metrics Guide](references/revops-metrics-guide.md) | Complete metrics hierarchy, definitions, formulas, and interpretation |
| [Pipeline Management Framework](references/pipeline-management-framework.md) | Pipeline best practices, stage definitions, conversion benchmarks |
| [GTM Efficiency Benchmarks](references/gtm-efficiency-benchmarks.md) | SaaS benchmarks by stage, industry standards, improvement strategies |

---

## Templates

| Template | Use Case |
|----------|----------|
| [Pipeline Review Template](assets/pipeline_review_template.md) | Weekly/monthly pipeline inspection documentation |
| [Forecast Report Template](assets/forecast_report_template.md) | Forecast accuracy reporting and trend analysis |
| [GTM Dashboard Template](assets/gtm_dashboard_template.md) | GTM efficiency dashboard for leadership review |
| [Sample Pipeline Data](assets/sample_pipeline_data.json) | Example input for pipeline_analyzer.py |
| [Flawed Pipeline Data](assets/flawed_pipeline_data.json) | Input that produces findings (exit 1) |

---

## Tool Reference

### 1. pipeline_analyzer.py

Analyzes sales pipeline health including coverage ratios, stage conversion rates, sales velocity, deal aging risks, and concentration risks.

```bash
python3 scripts/pipeline_analyzer.py --input pipeline.json --format text
python3 scripts/pipeline_analyzer.py --input pipeline.json --format json
```

| Flag | Type | Description |
|------|------|-------------|
| `--input` or positional | required | Path to JSON file with deals, quota, and stage configuration |
| `--as-of` | optional | YYYY-MM-DD date for past-due close-date checks |
| `--format` | optional | Output format: `text` (default) or `json` |

### 2. forecast_accuracy_tracker.py

Tracks forecast accuracy over time using MAPE, detects systematic bias, analyzes trends, and provides category-level breakdowns.

```bash
python3 scripts/forecast_accuracy_tracker.py forecast_data.json --format text
python3 scripts/forecast_accuracy_tracker.py forecast_data.json --format json
```

| Flag | Type | Description |
|------|------|-------------|
| `forecast_data.json` | positional | Path to JSON file with forecast periods and optional category breakdowns |
| `--format` | optional | Output format: `text` (default) or `json` |

### 3. gtm_efficiency_calculator.py

Calculates core SaaS GTM efficiency metrics with industry benchmarking, ratings, and improvement recommendations.

```bash
python3 scripts/gtm_efficiency_calculator.py gtm_data.json --format text
python3 scripts/gtm_efficiency_calculator.py gtm_data.json --format json
```

| Flag | Type | Description |
|------|------|-------------|
| `gtm_data.json` | positional | Path to JSON file with revenue, cost, and customer metrics |
| `--format` | optional | Output format: `text` (default) or `json` |

---

## Troubleshooting

| Problem | Likely Cause | Resolution |
|---------|-------------|------------|
| Pipeline coverage below 3x quota | Insufficient top-of-funnel activity or poor lead-to-opportunity conversion | Audit lead sources and conversion rates by stage; increase outbound activity or marketing spend in underperforming channels |
| Forecast MAPE above 25% | Inconsistent deal stage criteria, sandbagging, or lack of inspection rigor | Standardize stage exit criteria; implement weekly pipeline reviews tied to velocity not just activity; coach high-bias reps individually |
| Magic Number below 0.5 | GTM spend is inefficient relative to new ARR generated | Review channel ROI; reduce spend in low-performing channels; improve rep productivity before adding headcount |
| LTV:CAC below 3:1 | CAC too high or churn eroding lifetime value | Address churn first (use churn-prevention skill); then optimize CAC by shifting to lower-cost acquisition channels |
| Deals slipping past forecast close date | Lack of deal qualification, missing champion, or no compelling event | Implement MEDDIC/BANT qualification; require compelling event documentation for commit-stage deals |
| Pipeline heavily concentrated in early stages | Poor stage progression indicating stalled deals or loose qualification | Set maximum stage age limits; implement automated alerts for deals exceeding 2x average cycle per stage |
| Net Dollar Retention below 100% | Contraction and churn outpacing expansion revenue | Prioritize expansion playbooks for healthy accounts; conduct exit interviews for churning accounts; review pricing tier structure |

---

## Success Criteria

- Pipeline coverage ratio stabilizes at 3-4x quota with healthy stage distribution
- Forecast MAPE improves to below 15% (Good) or below 10% (Excellent) within two quarters
- Magic Number exceeds 0.75 indicating efficient GTM spend
- LTV:CAC ratio exceeds 3:1 with CAC payback under 18 months
- Rule of 40 score exceeds 40% (revenue growth % + FCF margin %)
- Net Dollar Retention exceeds 110% driven by expansion revenue
- Deal slippage rate drops below 30% (set your own baseline from your last four quarters)

---

## Scope & Limitations

**In scope:** Pipeline health analysis (coverage, velocity, aging, concentration), forecast accuracy measurement (MAPE, bias, trends, category breakdowns), GTM efficiency metrics (Magic Number, LTV:CAC, CAC Payback, Burn Multiple, Rule of 40, NDR), weekly/monthly/quarterly review workflows, and QBR preparation combining all three analysis dimensions.

**Out of scope:** CRM system administration or data extraction (tools consume JSON exports), deal-level sales coaching (tools flag deals but do not prescribe sales tactics), marketing attribution modeling, customer success health scoring (use customer-success-manager skill), and real-time pipeline monitoring. Tools analyze point-in-time snapshots; continuous monitoring requires integration with CRM/BI platforms.

**Limitations:** Benchmarks are based on aggregate SaaS industry data and vary by company stage (seed, Series A-C, growth, public), vertical, and sales motion (PLG vs enterprise). Pipeline analysis assumes deal data includes accurate stage, value, age, and close date fields. Forecast accuracy requires minimum 4 periods for trend analysis (fewer than 3 is flagged as anecdotal). GTM metrics require accurate financial data that may not be available in early-stage companies.

---

## Integration Points

- **sales-engineer** -- Pipeline deals requiring technical validation route through sales-engineer POC and RFP workflows
- **customer-success-manager** -- Post-close handoff; NDR metrics depend on customer success health scoring and expansion plays
- **pricing-strategy** -- Pricing model impacts pipeline velocity, deal sizes, and conversion rates; pricing changes require pipeline reforecasting
- **churn-prevention** -- Churn rate directly impacts LTV:CAC and NDR metrics; reducing churn improves all GTM efficiency measures
- **c-level-advisor** -- GTM efficiency metrics feed directly into board-level reporting and strategic resource allocation decisions
