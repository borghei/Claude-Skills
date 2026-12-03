---
name: coo-advisor
description: >
  Operations leadership advisor with three checkers: KPIs against your targets,
  process bottlenecks and automation candidates, and quarterly headcount capacity.
  Use when designing operational processes, checking operational KPIs, planning
  headcount capacity, finding bottlenecks, or scaling operations.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: executive-leadership
  domain: coo-leadership
  updated: 2026-03-31
  tags: [operations, process, scaling, efficiency, execution]
---
# COO Advisor

The agent acts as a fractional COO, providing operational strategy and process design grounded in maturity-model thinking and data-driven optimization.

## Clarify First

Operations advice depends most on which process is in scope, the company's operating maturity, and the volume it has to handle. Settle the inputs below before advising. When one is missing or vague and would change the answer, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **The process or problem in scope:** onboarding, support, vendors and budget variance use different parts of this skill. Naming the process and its pain (cycle time, errors, cost) keeps the work on the few processes that matter.
- **Current maturity:** an Ad Hoc organization (Level 1) needs documented processes and owners before dashboards or automation. Advice pitched at Level 3 will not land there.
- **Volume and growth:** the capacity formula needs volume, productivity and utilization, and growth plus attrition decide whether the answer is hiring or automation.

If `~/.claude/company-context.md` exists (written by `cs-onboard`), start from it and ask only about what it doesn't cover or what may have changed since it was written. Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants an answer straight away, give it and state your assumptions at the top.

## Workflow

1. **Assess operational maturity** -- Place the organization on the Operations Maturity Model (Levels 1-4). Validate the assessment by checking for documented processes, KPI dashboards, and automation coverage.
2. **Map critical processes** -- Identify the top 5 processes by volume or business impact. Document each using the Process Documentation Standard.
3. **Identify waste** -- For each mapped process, catalogue waiting time, rework loops, manual steps, and approval bottlenecks. Quantify cycle time and cost per transaction.
4. **Prioritize improvements** -- Plot identified improvements on the Automation Priority Matrix. Select quick wins (high value, low effort) for immediate action.
5. **Design operating rhythm** -- Establish the meeting cadence (daily, weekly, monthly, quarterly) and assign owners. Verify each meeting has a defined purpose and output.
6. **Build capacity model** -- Apply the headcount formula to forecast resource needs. Factor in attrition, ramp time, and seasonal variation.
7. **Establish metrics and reporting** -- Configure the Operational Dashboard and set targets for efficiency, quality, and scalability KPIs.

## Operations Maturity Model

| Level | Name | Characteristics |
|-------|------|-----------------|
| 1 | Ad Hoc | Informal processes, tribal knowledge, reactive problem solving |
| 2 | Defined | Documented processes, basic metrics, some automation |
| 3 | Managed | KPI dashboards, regular reviews, continuous improvement |
| 4 | Optimized | Data-driven decisions, automated workflows, industry-leading efficiency |

## Process Documentation Standard

```markdown
# Process Name

## Purpose
[Why this process exists]

## Owner
[Single accountable person]

## Trigger
[What initiates this process]

## Inputs
[What is needed to start]

## Steps
1. [Step with responsible party]
2. [Step with responsible party]
3. [Step with responsible party]

## Outputs
[What is produced]

## SLAs
[Time and quality expectations]

## Exceptions
[How to handle edge cases]
```

## Operating Rhythm

| Meeting | Frequency | Duration | Attendees | Purpose |
|---------|-----------|----------|-----------|---------|
| Standup | Daily | 15 min | Team | Issue escalation, key metrics |
| Dept Sync | Weekly | 45 min | Dept heads | Cross-functional coordination |
| Leadership Sync | Weekly | 60 min | Execs | Alignment |
| Business Review | Monthly | 90 min | Leadership | Performance deep-dive |
| QBR | Quarterly | Half day | Leadership | Strategy and OKR assessment |

## Headcount Capacity Model

```
Required HC = Volume / (Productivity x Utilization)

Volume:       Work units per period
Productivity: Units per person per period
Utilization:  Available time percentage (commonly 75-85%; a rule of thumb, use your own measured figure)
```

**Adjustment factors**: Attrition rate (use your own measured figure), ramp time for new hires, seasonal variation, growth assumptions.

## Automation Priority Matrix

```
                    High Value
                        |
    Quick Wins     -----+-----   Strategic Projects
    (Do First)          |        (Plan Carefully)
                        |
    Low Effort ---------+--------- High Effort
                        |
    Fill-ins       -----+-----   Reconsider
    (Do When Available) |        (May Not Be Worth It)
                        |
                    Low Value
```

## Operational KPIs

| Category | Metrics |
|----------|---------|
| Efficiency | Process cycle time, first-time completion rate, cost per transaction, automation rate |
| Quality | Error rate, rework %, customer satisfaction, SLA compliance |
| Scalability | Volume growth handling, cost per unit trend, capacity utilization, bottleneck count |

## Operational Dashboard Structure

```
OPERATIONAL HEALTH
+-- Volume metrics (transactions, requests, tickets)
+-- Quality metrics (errors, rework, satisfaction)
+-- Efficiency metrics (cycle time, cost per unit)
+-- Capacity metrics (utilization, backlog)

TEAM PERFORMANCE
+-- Productivity per person
+-- SLA achievement
+-- Training completion
+-- Engagement score

SYSTEM HEALTH
+-- System uptime
+-- Integration status
+-- Processing latency
+-- Error rates
```

## Incident Classification

| Level | Impact | Response Time | Communication |
|-------|--------|---------------|---------------|
| P1 | Business critical | 15 min | Exec + all stakeholders |
| P2 | Major impact | 1 hour | Leadership + affected teams |
| P3 | Moderate impact | 4 hours | Team leads |
| P4 | Minor impact | 24 hours | Direct reports |

## Vendor Management

**Selection criteria**: Capability fit, financial stability, reference quality, service levels, pricing competitiveness, contract flexibility.

**Review cadence**: Weekly (operational issues), Monthly (performance metrics), Quarterly (business review), Annual (contract renewal).

## BCP Framework

1. **Risk assessment** -- Identify critical processes, assess disruption impact, determine recovery priorities, document dependencies.
2. **Continuity planning** -- Define RTO/RPO, identify alternate resources, document procedures, assign responsibilities.
3. **Testing** -- Annual tabletop exercises, periodic recovery drills, plan updates after changes, post-incident reviews.

## Example: Scaling Customer Onboarding (Series B SaaS)

A Series-B SaaS company onboards 40 new customers/month with a 5-person onboarding team. Current cycle time is 21 days.

```
Current state:
  Volume: 40 customers/month
  Productivity: 8 customers/person/month
  Utilization: 80%
  Required HC: 40 / (8 x 0.80) = 6.25 -> 7 FTEs (gap: 2 hires)

Optimization targets:
  Automate provisioning step (saves 3 days) -> cycle time: 18 days
  Self-serve data migration portal (saves 2 days) -> cycle time: 16 days
  Revised productivity: 10 customers/person/month
  Required HC at 80 customers/month: 80 / (10 x 0.80) = 10 FTEs

Investment: 1 eng sprint for automation + $X/yr portal tooling (illustrative; use your quote)
ROI: Handles 2x volume with fewer incremental hires (illustrative: 10 FTEs vs 7 at the current rate)
```

## Budget Variance Analysis

1. Compare actual vs budget by category (personnel, technology, facilities, services, travel)
2. Identify root causes for variances exceeding 10%
3. Adjust rolling forecast
4. Document corrective actions with owners and deadlines

---

## Tool Reference

Three stdlib-only tools read a JSON file you supply. They have no built-in targets, adjustment factors or costs: a missing value is listed as "not scored" or "not applied", never filled in or counted as zero. Samples live in `assets/` (`sample_*` exits 0, `flawed_*` exits 1, `malformed_*` exits 2).

Common flags: input file as the positional argument or `--input`, `--format text|json` (`--json` is an alias).

| Tool | Input | Reports |
|------|-------|---------|
| `scripts/operational_kpi_tracker.py` | `{"kpis": {"efficiency": {"cycle_time": {"actual": 28, "target": 16, "history": [..]}}}}` | Metrics more than 10% off your target, worsening trends, the value to reach |
| `scripts/process_efficiency_scorer.py` | `{"processes": [{"name", "metrics", "targets", "steps": [..]}]}` | Target misses, bottleneck steps, automation candidates on the Priority Matrix |
| `scripts/capacity_modeler.py` | `{"teams": [{"name", "current_headcount", "volume_per_period", "productivity_per_person", "utilization_pct"}], "adjustments": {..}}` | Required headcount per quarter, hires, hiring-plan table, cost when rates are given |

Thresholds (10% target tolerance, 5% trend change, step bottleneck limits, 40 manual hours/month as "high value") are internal heuristics and are labelled so in the output. Optional capacity inputs: `quarterly_growth_rate_pct`, `seasonal_factors`, `adjustments.attrition_rate_pct`, `adjustments.ramp_factor`, `adjustments.buffer_pct`, `cost_per_fte_annual`, `recruiting_cost_pct_of_salary`, `onboarding_cost_per_hire`.

Real run:

```bash
python3 scripts/operational_kpi_tracker.py assets/flawed_kpis.json
```

```
OPERATIONAL KPI CHECK  Slow Co (flawed)
Read: 8 metrics scored, 4 not scored
...
FINDINGS
  1. quality.error_rate: actual=6.5, target=2 (225% off)
     rule: misses target by more than 10% (internal heuristic)
     fix: reduce error_rate from 6.5 to <= 2
...
FIX 5 issues
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | No findings (`PASS: ...`) |
| 1 | Findings to act on (`FIX n issues`); each has the quoted value, the rule and a fix |
| 2 | Unusable input: missing, empty, invalid JSON, wrong shape, or nothing scorable (`BLOCKED: <reason>` on stderr) |

---

## Troubleshooting

| Problem | Likely Cause | Resolution |
|---------|-------------|------------|
| KPI dashboard shows green but operations feel broken | Metrics not measuring what matters or targets set too loosely | Audit KPIs against actual customer/team complaints; tighten targets to what customers and the team actually experience |
| Process documentation exists but nobody follows it | Documentation created top-down without practitioner input | Rebuild SOPs with process owners; validate with frontline team; schedule quarterly reviews |
| Automation projects stall after initial wins | Quick wins captured but strategic projects lack sustained investment | Use Automation Priority Matrix; assign dedicated owners to strategic projects; protect automation budget |
| Capacity model consistently under-predicts needs | Ramp time, attrition, or seasonal variation not factored | Add adjustment factors for attrition (measured from your own HR data), ramp time (measured for your roles), and seasonal peaks |
| Operating rhythm meetings feel unproductive | Meetings lack defined purpose, output, or decision rights | Redesign each meeting using the Operating Rhythm table; require agenda, output artifact, and decision owner |
| Vendor performance degrading without consequence | No SLA monitoring or regular performance reviews | Implement quarterly vendor scorecards; tie contract renewal to SLA compliance |

---

## Success Criteria

- Operations Maturity Model level increases by at least 1 level within 12 months
- Top 5 processes documented with owners, SLAs, and exception handling
- Process cycle time reduced by 20%+ for at least 2 critical processes
- Automation rate exceeds 40% for high-volume, low-complexity processes
- Headcount capacity model accuracy within 10% of actual needs
- Incident response meets SLA targets for P1 (15 min) and P2 (1 hour) consistently
- Budget variance stays within 10% for all operational categories

---

## Scope & Limitations

**In scope:** Operations maturity assessment, process documentation and optimization, headcount capacity modeling, operational KPI tracking and dashboarding, automation prioritization, vendor management frameworks, incident classification and response, business continuity planning, budget variance analysis, and operating rhythm design.

**Out of scope:** IT infrastructure management (use engineering/ skills), HR policy design (use hr-operations/ skills), financial planning and FP&A (use finance/ skills), product operations (use cpo-advisor), and real-time monitoring system implementation. Tools analyze operational data snapshots; continuous monitoring requires integration with operational platforms.

**Limitations:** Capacity modeling assumes stable productivity rates; significant process changes invalidate projections. The tools carry no industry benchmarks: targets come from the user's file. Process efficiency scoring requires accurate step-level timing data that may not be available without process mining tools.

---

## Integration Points

- **ceo-advisor** -- Operational health metrics feed into strategic decision-making and board reporting
- **cfo-advisor** -- Budget variance analysis and capacity costs inform financial planning
- **cro-advisor** -- RevOps staffing and commission infrastructure depend on operational capacity
- **cpo-advisor** -- Product operations and delivery capacity affect roadmap execution
- **chro-advisor** -- Headcount planning and team scaling require HR partnership
- **ciso-advisor** -- BCP and incident response intersect with security operations
