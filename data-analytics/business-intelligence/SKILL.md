---
name: business-intelligence
description: >
  Score KPIs against targets, validate metric definitions, lay out dashboards and
  review a finished dashboard spec for overload, chart misuse and conflicting
  definitions. Use when designing, reviewing or automating BI dashboards and KPIs.
license: MIT + Commons Clause
metadata:
  version: 1.1.0
  author: borghei
  category: data-analytics
  domain: business-intelligence
  updated: 2026-03-31
  tags: [bi, dashboards, visualization, reporting, insights]
---
# Business Intelligence

The agent operates as a senior BI specialist, designing dashboards, defining KPI frameworks, automating reporting pipelines, and translating data into executive-ready narratives.

## When to Use

Designing a dashboard, defining or validating KPIs, scoring actuals against targets, reviewing an existing dashboard before launch, or automating reports. Not for warehouse or ETL work.

## Clarify First

Before designing the dashboard, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Audience:** executive, operational, or self-service (sets the layout, altitude, and metric count per page).
- **Key questions + refresh cadence:** what decisions the dashboard drives and how fresh the data must be (scopes the metrics and the live-vs-extract choice).
- **KPI definitions:** formula, data source, owner, and RAG thresholds per metric (these are the exact fields the KPI template and `metric_validator.py` require).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflow

1. **Clarify the reporting need** -- Identify the audience (executive, operational, self-service), the key questions the dashboard must answer, and the refresh cadence. Validate that required data sources exist and are accessible.
2. **Define KPIs and metrics** -- For each metric, specify the formula, data source, granularity, owner, and RAG thresholds using the KPI definition template below.
3. **Design the dashboard layout** -- Apply the visual hierarchy (most important metric top-left, summary-to-detail flow top-to-bottom). Select chart types using the chart selection matrix. Limit to 5-8 visualizations per page.
4. **Build the semantic layer** -- Define metric calculations, hierarchies, and row-level security in the BI tool's semantic model so consumers get consistent numbers.
5. **Automate reporting** -- Configure scheduled delivery (PDF/email, Slack alerts) and threshold-based alerts with the patterns below.
6. **Validate and iterate** -- Confirm KPI values match source-of-truth queries. Check dashboard load time (<5 s target). Gather stakeholder feedback and refine.

## KPI Definition Template

```yaml
# Copy and fill for each metric
kpi:
  name: "Monthly Recurring Revenue"
  owner: "Finance"
  purpose: "Track subscription revenue health"
  formula: "SUM(subscription_amount) WHERE status = 'active'"
  data_source: "billing.subscriptions"
  granularity: "monthly"
  target: 1200000
  warning_pct: 0.9             # YELLOW below 90% of target (fraction, not absolute)
  critical_pct: 0.8            # RED below 80% of target
  aggregation: "sum"           # sum | mean | count | min | max ...; drives kpi_tracker.py
  column: "subscription_amount"
  higher_is_better: true       # boolean
  dimensions: ["region", "plan_tier", "cohort_month"]
  caveats:
    - "Excludes one-time setup fees"
    - "Currency normalized to USD at month-end rate"
```

## Dashboard Design Principles

**Visual hierarchy:**
1. Most important metrics at top-left
2. Summary cards flow into trend charts flow into detail tables (top to bottom)
3. Related metrics grouped; white space separates logical sections
4. RAG status colors: Green `#28A745` | Yellow `#FFC107` | Red `#DC3545` | Gray `#6C757D`

**Chart selection matrix:**

| Data question | Chart type | Alternative |
|---------------|-----------|-------------|
| Trend over time | Line | Area |
| Part of whole | Donut / Treemap | Stacked bar |
| Comparison across categories | Bar / Column | Bullet |
| Distribution | Histogram | Box plot |
| Relationship | Scatter | Bubble |
| Geographic | Choropleth | Filled map |

## Executive Dashboard Example

Illustrative layout only; all figures below are made-up placeholders.

```
+------------------------------------------------------------+
|                   EXECUTIVE SUMMARY                         |
| Revenue: $12.4M (+15% YoY)   Pipeline: $45.2M (+22% QoQ)  |
| Customers: 2,847 (+340 MTD)  NPS: 72 (+5 pts)              |
+------------------------------------------------------------+
| REVENUE TREND (12-mo line)    | REVENUE BY SEGMENT (donut)  |
+-------------------------------+-----------------------------+
| TOP 10 ACCOUNTS (table)       | KPI STATUS (RAG cards)      |
+-------------------------------+-----------------------------+
```

## Report Automation Patterns

**Scheduled report (cron-style):**
```yaml
report:
  name: Weekly Sales Report
  schedule: "0 8 * * MON"
  recipients: [sales-team@company.com, leadership@company.com]
  format: PDF
  pages: [Executive Summary, Pipeline Analysis, Rep Performance]
```

**Threshold alert:**
```yaml
alert:
  name: Revenue Below Target
  metric: daily_revenue
  condition: "actual < target * 0.9"
  channels:
    email: finance@company.com
    slack: "#revenue-alerts"
  message: "Daily revenue ${actual} is ${pct_diff}% below target. Top factors: ${top_factors}"
```

**Automated generation workflow (Python):**
```python
def generate_report(config: dict) -> str:
    """Generate and distribute a scheduled report."""
    # 1. Refresh data sources
    refresh_data_sources(config["sources"])
    # 2. Calculate metrics
    metrics = calculate_metrics(config["metrics"])
    # 3. Create visualizations
    charts = create_visualizations(metrics, config["charts"])
    # 4. Compile into report
    report = compile_report(metrics=metrics, charts=charts, template=config["template"])
    # 5. Distribute
    distribute_report(report, recipients=config["recipients"], fmt=config["format"])
    return report.path
```

## Self-Service BI Maturity Model

| Level | Capability | Users can... |
|-------|-----------|-------------|
| 1 - Consumers | View & filter | Open dashboards, apply filters, export data |
| 2 - Explorers | Ad-hoc queries | Write simple queries, create basic charts, share findings |
| 3 - Builders | Design dashboards | Combine data sources, create calculated fields, publish reports |
| 4 - Modelers | Define data models | Create semantic models, define metrics, optimize performance |

## Performance Optimization Checklist

- [ ] Limit visualizations per page (5-8 max)
- [ ] Use data extracts or materialized views instead of live connections for heavy dashboards
- [ ] Minimize calculated fields in the visualization layer; push logic to the semantic layer or warehouse
- [ ] Apply context filters to reduce query scope
- [ ] Aggregate at source when granularity allows
- [ ] Schedule data refreshes during off-peak hours
- [ ] Monitor and log query execution times; target < 5 s per dashboard load

**Query optimization example:**
```sql
-- Before: full table scan
SELECT * FROM large_table WHERE date >= '2024-01-01';

-- After: partitioned, filtered, and column-pruned
SELECT order_id, customer_id, amount
FROM large_table
WHERE partition_date >= '2024-01-01'
  AND status = 'active'
LIMIT 10000;
```

## Data Storytelling Structure

The agent frames every insight using Situation-Complication-Resolution:

1. **Situation** -- "Last quarter we targeted 10% retention improvement."
2. **Complication** -- "Enterprise churn rose 5%, driven by 30-day onboarding delays."
3. **Resolution** -- "Reducing onboarding to 14 days correlates with 40% lower churn and could save $2M annually."

## Governance

```yaml
security_model:
  row_level_security:
    - rule: region_access
      filter: "region = user.region"
  object_permissions:
    - role: viewer
      permissions: [view, export]
    - role: editor
      permissions: [view, export, edit]
    - role: admin
      permissions: [view, export, edit, delete, publish]
```

## Scripts

All four read your files, use only the standard library, support `--format text|json` (`--json` still works) and `--input` as an alias of `--definitions`.

```bash
python3 scripts/kpi_tracker.py --definitions assets/flawed_kpis.json --data assets/sales.csv
python3 scripts/metric_validator.py --definitions assets/flawed_metrics.json --strict
python3 scripts/dashboard_spec_generator.py --definitions assets/sample_dashboard_kpis.json --title "Sales Dashboard" --layout 3-column --format json
```

Real output of the first command (excerpt):

```
Read 8 data rows, 4 KPI definitions.
GREEN 0  YELLOW 0  RED 3  ERROR 1  NO_TARGET 0

[RED] Monthly Revenue: sum(revenue) = 102,000.00  target 900,000.00 (-88.7%)  [8/8 rows used]
        fix: Monthly Revenue: 102,000.00 is below the 90% line (810,000.00); raise it by 798,000.00 to hit target 900,000.00
[ERROR] Refund Rate: column 'refund_rate' not in data
        fix: use one of the data columns: order_id, region, response_hours, revenue

FIX 4 KPI(s)
```

| Tool | Purpose | Key flags |
|------|---------|-----------|
| `kpi_tracker.py` | Aggregate a column per KPI (sum, mean, count, count_distinct, min, max, median), compare to target, report rows used/skipped | `--definitions`, `--data` (.csv/.json) |
| `metric_validator.py` | Check required fields, names, aggregation, threshold order/range, formula vs aggregation, duplicates | `--definitions`, `--strict` |
| `dashboard_spec_generator.py` | Rule-based chart type, grid position and filters per KPI (chart_hint overrides) | `--definitions`, `--title`, `--layout 2-column/3-column` |
| `dashboard_reviewer.py` | Review an existing dashboard spec (tiles, definitions, charts) | positional spec JSON, `--max-tiles` |

### RAG rule (kpi_tracker)

`warning_pct` (default 0.9) and `critical_pct` (default 0.8) are tolerance heuristics, set per KPI. Higher is better: GREEN at or above `target x warning_pct`, YELLOW at or above `target x critical_pct`, else RED. Lower is better: GREEN at or below `target / warning_pct`, YELLOW at or below `target / critical_pct`, else RED. Missing columns and non-numeric cells are reported, never scored as zero.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: all KPIs GREEN / no validation issues / spec generated |
| 1 | Findings: any KPI YELLOW, RED or ERROR; any validator error or warning |
| 2 | Unusable input: missing/unreadable file, wrong shape, empty array (one-line message on stderr) |

Sample inputs live in `assets/` (`sample_*` exit 0, `flawed_*` exit 1, `malformed_*` exit 2); `assets/contract.json` lists the runs.

## Review an Existing Dashboard

`dashboard_spec_generator.py` designs a new dashboard from KPI definitions. `dashboard_reviewer.py` is the other direction: it reads a dashboard that already exists, described as a spec JSON, and flags what will make people ignore or misread it. Different input, different job; use the generator first, the reviewer before launch and at each quarterly review.

Spec fields: `title`, `audience`, `decision`, `refresh`, and `tiles` (each with `metric`, `definition`, `chart_type`, `has_target`, `comparison_period`, `filters`, `refresh`; optional `slices`, `dual_axis`, `three_d`, `axis_starts_at_zero`).

```bash
python3 scripts/dashboard_reviewer.py assets/flawed_dashboard_review.json
```

Real output (excerpt, exit 1):

```
Read dashboard 'Everything Board': 9 tiles from assets/flawed_dashboard_review.json.
  missing: tile 7 'Leads': axis_starts_at_zero not stated for a bar chart, truncation not checked

3. [high] dashboard: KPI_OVERLOAD
   Problem: 9 tiles (limit 8); beyond the limit: Tickets
   Fix:     cut to 8 or move Tickets to a drill-down page

9. [high] tiles 1, 2: DUPLICATE_METRIC_DIFFERENT_DEFINITION
   Problem: 'Revenue' appears 2 times with different definitions: tile 1 says 'SUM(invoice_amount)'; tile 2 says 'SUM(invoice_amount) - SUM(refunds)'
   Fix:     keep one definition of 'Revenue' in the semantic layer and point every tile at it, or rename the variants

FIX 14 issue(s)
```

Checks: no stated audience or decision; more than 8 tiles; tile with no definition, `has_target: false`, or no comparison period; pie or donut over 5 slices; dual-axis; 3D; bar or column axis not starting at zero; same metric name with different definitions; no refresh cadence. Facts the spec does not state (slice count, axis start, target) are listed as missing, never assumed. All limits are internal heuristics; change the tile limit with `--max-tiles`.

## Anti-Patterns: The Most Damaging Mistakes

### Metric Sprawl
**Mistake:** Putting 15 tiles on one page so every stakeholder finds "their" number. Readers stop scanning and the decision the page was for is never made. Cap at 8 and push the rest to drill-downs.

### Two Definitions, One Name
**Mistake:** Showing "Revenue" gross on one tile and net of refunds on another. Two numbers for one name destroys trust faster than any outage. Define each metric once in the semantic layer.

### Numbers Without a Yardstick
**Mistake:** Tiles with no target and no comparison period. A figure alone cannot be good or bad. Add a target and a prior-period comparison to every tile, or mark it context-only.

## Troubleshooting

| Problem | Likely Cause | Resolution |
|---------|-------------|------------|
| Dashboard loads slowly (> 5 s) | Too many visualizations or live-connection queries hitting raw tables | Reduce widgets to 5-8 per page; switch to extracts or materialized views for heavy dashboards |
| KPI values differ between dashboard and source query | Dashboard applies additional filters, currency conversion, or calculated fields not in the semantic layer | Centralize all metric logic in the semantic layer; remove dashboard-level computed fields |
| RAG thresholds trigger false alerts | Warning/critical percentages are miscalibrated for seasonal patterns | Adjust thresholds per season or use rolling baselines; validate with `metric_validator.py --strict` |
| Stakeholders ignore dashboards | Dashboard answers the wrong questions or lacks actionable context | Redesign using the Situation-Complication-Resolution storytelling framework; add annotations and targets |
| Row-level security hides data unexpectedly | Security rules are too broad or user-role mapping is incorrect | Audit RLS rules; test with a sample user from each role; log filtered row counts |
| Scheduled report emails land in spam | Large PDF attachments or sender reputation issues | Reduce attachment size; switch to embedded links; work with IT to whitelist the sender domain |
| `metric_validator.py` reports formula-aggregation mismatch | The `formula` field (e.g., "SUM(...)") does not match the declared `aggregation` | Align the two fields; the aggregation field drives the tool while the formula documents intent |

## Success Criteria

- Dashboard load time is under 5 seconds for 95% of page views.
- KPI definitions pass `metric_validator.py --strict` with zero errors before production deployment.
- Executive dashboards follow the visual hierarchy: summary cards at top-left, trends in the middle, detail tables at the bottom.
- Every KPI has a defined owner, target, and RAG thresholds documented in the definitions file.
- Self-service BI adoption reaches Level 2 (Explorers) for at least 60% of target users within 90 days.
- Scheduled reports are delivered within 15 minutes of the configured schedule window.
- Data storytelling follows the What / So What / Now What structure with quantified impact in every insight.

## Scope & Limitations

**In scope:** Dashboard design and layout, KPI framework definition, report automation patterns, data storytelling, self-service BI enablement, row-level security configuration, and visualization best practices.

**Out of scope:** Data warehouse infrastructure, ETL/ELT pipeline development, raw data ingestion, machine learning model building, and BI tool installation or licensing.

**Limitations:** The Python tools (`kpi_tracker.py`, `dashboard_spec_generator.py`, `metric_validator.py`, `dashboard_reviewer.py`) operate on local JSON and CSV files only -- they do not connect to live databases or BI platforms. All scripts use the Python standard library with no external dependencies. `dashboard_reviewer.py` judges only what the spec states: it cannot see the rendered dashboard, colours or layout. Dashboard specifications are platform-agnostic and require manual translation to specific BI tools (Tableau, Power BI, Looker, etc.).

## Integration Points

- **Analytics Engineer** (`data-analytics/analytics-engineer`): Provides the mart models and semantic-layer metrics that dashboards consume; schema changes require dashboard updates.
- **Data Analyst** (`data-analytics/data-analyst`): Creates ad-hoc analyses that may evolve into repeatable dashboards; shares visualization standards.
- **Product Team** (`product-team/`): Defines product KPIs and user-facing analytics requirements.
- **C-Level Advisor** (`c-level-advisor/`): Executive dashboards translate strategic objectives into measurable KPIs.
- **Finance** (`finance/`): Financial KPIs (MRR, CAC, LTV) require alignment between BI dashboards and finance team definitions.
