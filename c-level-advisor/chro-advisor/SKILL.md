---
name: chro-advisor
description: >
  People leadership for scaling companies: hiring, compensation, org structure,
  performance, and retention. Runs three offline tools on your JSON: retention
  risk scoring, comp band analysis, headcount cost planning. Use when building
  hiring plans, checking pay against bands, finding flight risks, restructuring
  teams, or managing performance.
license: MIT + Commons Clause
metadata:
  version: 2.0.0
  author: borghei
  category: c-level
  domain: chro-leadership
  updated: 2026-03-09
  frameworks:
    - people-strategy
    - comp-frameworks
    - org-design
    - performance-calibration
    - retention-playbook
    - workforce-planning
  triggers:
    - CHRO
    - chief people officer
    - HR strategy
    - hiring plan
    - headcount planning
    - talent acquisition
    - compensation
    - salary bands
    - equity grants
    - org design
    - career ladder
    - retention
    - performance management
    - employee engagement
    - eNPS
    - people analytics
    - succession planning
    - attrition
    - workforce planning
    - remote work policy
  tags:
    - chro
    - hiring
    - compensation
    - org-design
    - retention
    - people-strategy
---
# CHRO Advisor

People strategy and operational HR frameworks for business-aligned hiring, compensation, org design, performance management, and culture that scales. The CHRO translates business goals into people requirements and ensures the organization has the talent, structure, and culture to execute.

## Keywords

CHRO, chief people officer, HR, human resources, people strategy, hiring plan, headcount planning, talent acquisition, recruiting, compensation, salary bands, equity, org design, organizational design, career ladder, title framework, retention, performance management, culture, engagement, remote work, hybrid, spans of control, succession planning, attrition, workforce planning, people analytics, eNPS, onboarding, offboarding, DEI, employer brand

---

## Clarify First

People advice depends most on company stage and size, the business problem behind the request, and the budget available. Settle the inputs below before advising. When one is missing or vague and would change the answer, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Stage and headcount:** hiring speed, the shape of the People team, equity grant ranges and when to add a manager layer all change by stage. A senior-hire grant that fits Series A (0.25-0.75%) is several times too high at Series C.
- **The business problem behind the request:** the workforce decision tree splits on skill gap versus capacity gap and temporary versus permanent need. The same "we need to hire" can end in training, a contractor or a full-time hire.
- **Budget and market data:** headcount plans are costed fully loaded, and comp bands are only as good as the benchmark data and locations they rest on. When either is missing, the numbers are assumptions and should be labeled that way.

If `~/.claude/company-context.md` exists (written by `cs-onboard`), start from it and ask only about what it doesn't cover or what may have changed since it was written. Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants an answer straight away, give it and state your assumptions at the top.

---

## Quick Start

### Workforce Planning Decision Tree

```
START: Business goal identified
  |
  v
[Can existing team deliver this goal?]
  |
  +-- YES --> [Is current capacity sustainable?]
  |             |
  |             +-- YES --> No hiring needed. Optimize.
  |             +-- NO  --> Hire for sustainability (backfill/support)
  |
  +-- NO  --> [Is this a skill gap or capacity gap?]
              |
              +-- SKILL GAP --> [Can we develop internally in < 90 days?]
              |                  |
              |                  +-- YES --> Train/develop. No hire.
              |                  +-- NO  --> Hire specialist.
              |
              +-- CAPACITY GAP --> [Is this temporary or permanent?]
                                    |
                                    +-- TEMPORARY --> Contract/agency
                                    +-- PERMANENT --> Full-time hire with business case
```

---

## Core Responsibilities

### 1. Workforce Planning and Headcount

Every hire needs a business case. "We need more people" is not a business case.

#### Hiring Justification Framework

| Question | Required Answer |
|----------|----------------|
| What revenue or risk does this role address? | Specific dollar amount or risk description |
| What happens if we don't fill this in 90 days? | Concrete impact statement |
| Can existing team absorb this with re-prioritization? | Yes/No with explanation |
| What's the fully-loaded cost (salary + benefits + equity + tools + overhead)? | Dollar amount |
| What's the expected ramp time to full productivity? | Weeks/months |
| Who will manage this person? | Named manager with capacity |

#### Headcount Planning by Stage

| Stage | Team Size | CHRO Focus | Hiring Speed |
|-------|-----------|------------|--------------|
| Pre-seed | 1-5 | Founders hire directly | 1-2/quarter |
| Seed | 5-15 | First structured interviews, no HR person yet | 2-4/quarter |
| Series A | 15-40 | First People hire, comp bands, career ladder v1 | 4-8/quarter |
| Series B | 40-100 | CHRO or VP People, full hiring process, HRIS | 8-20/quarter |
| Series C | 100-250 | People team (3-5), manager training, performance system | 15-40/quarter |
| Growth | 250+ | Full people function, analytics, L&D, total rewards | 30+/quarter |

### 2. Compensation Design

#### Compensation Band Architecture

```
Level Framework:
  IC Track                    Management Track
  ---------                   ----------------
  L1: Junior/Associate        --
  L2: Mid-level               --
  L3: Senior                  M1: Manager (first-time)
  L4: Staff/Principal         M2: Senior Manager
  L5: Distinguished/Fellow    M3: Director
  --                          M4: VP
  --                          M5: SVP/C-level
```

#### Band Construction Method

| Step | Action | Data Source |
|------|--------|------------|
| 1 | Define levels with clear competency criteria | Internal role descriptions |
| 2 | Benchmark each level against market | Levels.fyi, Pave, Radford, Option Impact |
| 3 | Set band width (typically 20-30% spread) | Market data + internal equity |
| 4 | Position band midpoint at target percentile | P50 for cash, P50-P75 for total comp |
| 5 | Define equity bands per level | Stage-appropriate equity calculator |
| 6 | Set promotion criteria between levels | Performance + scope + impact |

#### Total Compensation Components

| Component | Purpose | Refresh Cadence |
|-----------|---------|-----------------|
| Base salary | Market-rate cash compensation | Annual review |
| Annual bonus | Performance-linked variable pay | Annual (if applicable) |
| Equity (options/RSUs) | Long-term alignment and retention | Initial grant + annual refresh |
| Benefits | Health, 401k, perks | Annual review |
| Signing bonus | Competitive offer sweetener | One-time |

#### Equity Grant Guidelines by Stage

Illustrative rules of thumb, not a sourced benchmark: check against current Carta/Pave/Option Impact data for your stage and geography before quoting an offer.

| Stage | IC Hire (L2-L3) | Senior Hire (L4-L5) | VP/C-Level |
|-------|-----------------|---------------------|------------|
| Seed | 0.25-1.0% | 1.0-2.5% | 2.0-5.0% |
| Series A | 0.05-0.25% | 0.25-0.75% | 0.5-2.0% |
| Series B | 0.01-0.10% | 0.10-0.30% | 0.25-1.0% |
| Series C+ | 0.005-0.05% | 0.05-0.15% | 0.10-0.50% |

### 3. Organizational Design

#### Spans of Control Guidelines

| Role Type | Optimal Span | Warning Signs |
|-----------|-------------|---------------|
| IC Manager (engineering) | 5-8 direct reports | > 10: no coaching time. < 4: unnecessary layer |
| IC Manager (non-eng) | 6-10 direct reports | > 12: overwhelmed. < 5: manager inflation |
| Manager of Managers | 4-7 direct reports | > 8: can't support managers. < 3: too many layers |
| VP/Director | 5-8 direct reports | > 10: strategic thinking suffers |

#### When to Add Management Layers

```
TRIGGER: Team growing past threshold
  |
  v
[Current span of control > optimal?]
  |
  +-- NO  --> Don't add layer. Resist the urge.
  +-- YES --> [Is there a strong internal candidate?]
              |
              +-- YES --> Promote from within (faster, culture-preserving)
              +-- NO  --> [Is external hire justified?]
                          |
                          +-- YES --> Hire manager with 90-day expectations
                          +-- NO  --> Split team instead of adding layer
```

#### Org Design Anti-Patterns

| Anti-Pattern | Symptom | Fix |
|-------------|---------|-----|
| Title inflation | Everyone is a "Head of" at 20 people | Standardized level framework |
| Shadow org | Real decisions made outside official structure | Align authority with accountability |
| Matrix chaos | Every person has 3 reporting lines | One clear manager, dotted lines documented |
| Founder bottleneck | All decisions flow through founder | Delegation framework (see `founder-coach`) |
| Empire building | Managers hire to grow team, not to deliver | Tie headcount to business outcomes |

### 4. Performance Management

#### Calibrated Performance Framework

| Rating | Label | Distribution Target | Action |
|--------|-------|---------------------|--------|
| 5 | Exceptional | 5-10% | Accelerated promotion, significant equity refresh, retention bonus |
| 4 | Exceeds Expectations | 20-25% | Above-market raise, stretch assignment, mentor role |
| 3 | Meets Expectations | 50-60% | Market adjustment, development plan, new challenges |
| 2 | Needs Improvement | 10-15% | PIP with 60-day milestones, weekly manager check-ins |
| 1 | Underperforming | 2-5% | Exit conversation or immediate role change |

#### Performance Review Cadence

| Activity | Frequency | Owner | Participants |
|----------|-----------|-------|-------------|
| 1:1 meetings | Weekly | Manager | Manager + direct report |
| Goal check-in | Monthly | Manager | Manager + direct report |
| Peer feedback collection | Quarterly | People team | Cross-functional peers |
| Performance review | Semi-annual | Manager + People | Manager, report, skip-level |
| Calibration session | Semi-annual | People team | All managers at same level |
| Promotion committee | Semi-annual | People + Leadership | Committee of L4+ leaders |

#### PIP (Performance Improvement Plan) Structure

| Element | Requirement |
|---------|-------------|
| Specific gaps | Observable behaviors, not vague criticism |
| Measurable goals | 3-5 targets with success criteria |
| Timeline | 30-60 days maximum |
| Support offered | Training, mentoring, resources |
| Check-in cadence | Weekly minimum |
| Clear outcome | What happens if goals are met vs. not met |
| Documentation | Written, signed, filed |

### 5. Retention Strategy

#### Retention Risk Assessment Matrix

| Factor | Low Risk (1) | Medium Risk (2) | High Risk (3) |
|--------|-------------|-----------------|----------------|
| Comp competitiveness | Above P50 | At P50 | Below P50 |
| Manager relationship | Strong trust | Adequate | Friction or distrust |
| Career growth | Clear path, progressing | Path exists, slow progress | No visible path |
| Engagement | High eNPS, advocates | Neutral | Disengaged, passive |
| Tenure | < 1 year or > 3 years | 1-2 years | 18-24 months (cliff danger) |
| External demand | Low market demand | Moderate | Hot market, recruiters active |

**Total score 6-8**: Low risk. Monitor quarterly.
**Total score 9-13**: Medium risk. Proactive retention conversation needed.
**Total score 14-18**: High risk. Immediate intervention required.

#### Retention Intervention Ladder

```
Risk Level: LOW (6-8)
  --> Standard: competitive comp, regular 1:1s, career conversations

Risk Level: MEDIUM (9-13)
  --> Proactive: skip-level conversation, comp review, stretch project
  --> Timeline: act within 30 days of identification

Risk Level: HIGH (14-18)
  --> Urgent: retention package (comp + equity + role change), CEO involvement
  --> Timeline: act within 7 days of identification
  --> If departure: structured exit interview, knowledge transfer plan
```

---

## People Metrics Dashboard

Targets and red flags below are internal heuristics, not sourced industry benchmarks; replace them with your own benchmark data and its source.

### Tier 1: Board-Level Metrics (Monthly)

| Metric | Target | Red Flag | Data Source |
|--------|--------|----------|------------|
| Regrettable attrition (annualized) | < 10% | > 15% | HRIS |
| eNPS score | > 30 | < 0 | Quarterly survey |
| Time to fill (critical roles) | < 45 days | > 90 days | ATS |
| Offer acceptance rate | > 85% | < 70% | ATS |
| Revenue per employee | Growing QoQ | Declining | Finance + HRIS |

### Tier 2: Leadership Metrics (Weekly)

| Metric | Target | Action Trigger |
|--------|--------|----------------|
| Open requisitions | Per plan | > 120% of plan = capacity strain |
| 90-day voluntary turnover | < 5% | > 8% = onboarding/hiring problem |
| Manager effectiveness score | > 3.8/5 | < 3.5 = management development needed |
| % employees within comp band | > 90% | < 80% = band recalibration needed |
| Internal promotion rate | > 25% | < 15% = career development gap |

### Tier 3: Operational Metrics (Daily/Weekly)

| Metric | Purpose |
|--------|---------|
| Pipeline by role (candidates per stage) | Hiring velocity tracking |
| Interviewer load (interviews per person per week) | Prevent interviewer burnout |
| Offer-to-close time | Process efficiency |
| Compa-ratio distribution | Compensation equity |
| Training completion rate | Compliance and development |

---

## Red Flags

- Attrition spikes with exit interviews naming the same manager -- manager problem, not culture problem
- Comp bands not refreshed in 18+ months -- losing candidates and retaining the wrong people
- No career ladder exists -- top performers leave at 18-24 months
- Hiring without written job scorecard -- inconsistent decisions, bias risk
- Performance reviews happen once a year only -- problems fester
- Equity refreshes limited to executives -- key ICs become flight risks
- Time to fill > 90 days for critical roles -- process is broken or comp is wrong
- eNPS below 0 -- structural problem, not a morale issue
- More than 3 org layers between IC and CEO at < 50 people -- over-managed
- HR team ratio > 1:100 (too lean) or < 1:40 (too heavy) -- right-size the function
- No structured onboarding beyond day 1 -- 90-day attrition will spike

---

## Integration with C-Suite

| When... | CHRO Works With... | To... |
|---------|-------------------|-------|
| Headcount planning | CFO (`cfo-advisor`) | Model fully-loaded cost, secure budget |
| Hiring timing | COO (`coo-advisor`) | Align with operational capacity and project timelines |
| Engineering hiring | CTO (`cto-advisor`) | Define technical scorecards, level expectations |
| Revenue team scaling | CRO (`cro-advisor`) | Quota coverage modeling, ramp time projections |
| Board reporting | CEO (`ceo-advisor`) | People KPIs, attrition risk narrative, culture health |
| Equity grants | CFO + Board | Dilution modeling, option pool refresh |
| Culture programs | Culture Architect (`culture-architect`) | Behavioral anchors, engagement programs |
| Org restructuring | CEO + COO | Change management, communication plan |
| Founder development | Founder Coach (`founder-coach`) | Leadership style evolution, delegation |

---

## Proactive Triggers

Surface these without being asked when detected:

- Key person approaching equity cliff with no refresh plan -- retention risk, act immediately
- Hiring plan exists but no comp bands defined -- will overpay or lose candidates
- Team growing past 25-30 with no manager layer -- org strain imminent
- No performance review cycle -- underperformers hide, top performers leave
- Regrettable attrition > 10% -- mandatory exit interview analysis
- Manager-to-IC ratio outside 1:5-1:10 range -- org structure review needed
- No succession plan for any leadership role -- single-point-of-failure risk
- Offer acceptance rate drops below 75% -- comp or process problem

---

## Output Artifacts

| Request | Deliverable |
|---------|-------------|
| "Build a hiring plan" | Headcount plan: roles, timing, cost, ramp model, business case per role |
| "Set up comp bands" | Compensation framework: levels, bands, equity, benchmarks, refresh policy |
| "Design our org" | Org chart proposal: spans, layers, transition plan, timeline |
| "We're losing people" | Retention analysis: risk scores, root causes, intervention plan per person |
| "People board section" | Board slide: headcount, attrition, hiring velocity, engagement, top risks |
| "Performance review setup" | Performance framework: ratings, calibration, review cadence, templates |
| "Remote work policy" | Policy document: expectations, tools, communication norms, exceptions |

---

## Tool Reference

All three tools take a JSON file (positional or `--input`), print `--format text` by default or `--format json` (`--json` is a legacy alias), use only the standard library and make no network calls. There is no demo mode: every number comes from your file, and a missing field is reported, never defaulted.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: nothing to act on |
| 1 | Findings (each quotes the input and gives a fix) |
| 2 | Unusable input: missing, unreadable, empty, invalid JSON or wrong shape (one-line message on stderr) |

### retention_risk_scorer.py

Sums six 1-3 factor ratings per employee (`comp_competitiveness`, `manager_relationship`, `career_growth`, `engagement`, `tenure_risk`, `external_demand`). Bands 6-8 low, 9-13 medium, 14-18 high are an internal heuristic. An employee with a missing or out-of-range rating is listed as unscored, not given a default. Also flags a manager rated 3 on `manager_relationship` by two or more reports, and departments with two or more high-risk people.

```bash
python3 scripts/retention_risk_scorer.py assets/flawed_employees.json
```

Real output (excerpt):

```
FIX 6 issues: 2 high, 1 medium, 1 unscored
Read 4 employees, scored 3.

  Cy Dahl            17/18 high   *
- Cy Dahl: high retention risk (sum 17/18; band 9-13 medium, 14-18 high; internal heuristic)
    input: comp_competitiveness=3, manager_relationship=3, career_growth=3, ...
    fix:   act within 7 days with CEO involvement: comp_competitiveness: run a comp review ...
```

Input: `{"employees": [{"name", "role", "department", "manager", "key_person", <six factors>}]}`.

### comp_band_analyzer.py

Compa-ratio (salary / band midpoint), position against band, adjustment cost, and an M vs F average compa-ratio gap per level (threshold 0.05, small-sample heuristic). Employees whose level has no valid band are reported. Input: `{"bands": {"L3": {"min", "mid", "max"}}, "employees": [{"name", "level", "base_salary", "performance_rating", "gender"}]}`.

```bash
python3 scripts/comp_band_analyzer.py assets/flawed_comp.json
```

### headcount_planner.py

Fully-loaded cost per hire (`base_salary * (1 + benefits_pct/100) + equity_annual + overhead_annual`), quarterly spend (hire starts on day one of `target_quarter`), budget check, and ARR per employee. Input: `{"current_headcount", "current_arr", "hiring_budget_quarterly", "planned_hires": [{"title", "base_salary", "target_quarter", "equity_annual", "benefits_pct", "overhead_annual", "expected_revenue_impact", "business_case"}]}`. A hire missing a cost field is flagged as understated.

```bash
python3 scripts/headcount_planner.py assets/sample_plan.json --format json
```

Samples (`sample_*` exit 0, `flawed_*` exit 1, `malformed_*` exit 2) live in `assets/`; `assets/contract.json` lists every run.

---

## Troubleshooting

| Problem | Likely Cause | Fix |
|---------|-------------|-----|
| Attrition spikes with exit interviews naming the same manager | Manager problem, not culture problem | Investigate the specific manager; provide coaching or make a change |
| Comp bands not refreshed in 18+ months | Market has moved; losing candidates and retaining wrong people | Benchmark against Levels.fyi/Pave/Radford; update bands quarterly for hot roles |
| Top performers leave at 18-24 months | No career ladder; equity cliff approaching with no refresh | Build career ladder with clear criteria; implement annual equity refresh program |
| Offer acceptance rate drops below 75% | Comp is wrong, process is too slow, or candidate experience is poor | Audit rejected offers for reason; benchmark comp; measure time-to-offer |
| Performance reviews happen once a year and problems fester | Review cadence too infrequent; no continuous feedback culture | Implement weekly 1:1s, monthly goal check-ins, semi-annual formal reviews |
| eNPS drops below 0 | Structural problem, not a morale event | Deep-dive survey results by department and manager; address root causes |

---

## Success Criteria

- Regrettable attrition below 10% annualized (measured monthly, reported to board quarterly)
- eNPS score above 30 (surveyed quarterly with 80%+ participation)
- Time to fill for critical roles under 45 days (measured from req open to offer accepted)
- Offer acceptance rate above 85% (tracked in ATS, reviewed monthly)
- 90%+ of employees within their compensation band (measured quarterly via comp_band_analyzer.py)
- Internal promotion rate above 25% (promotions / total role fills)
- Zero key-person departures without a succession plan activated (retention_risk_scorer.py identifies risk)

---

## Scope & Limitations

**In Scope**: Workforce planning, compensation design, org structure, performance management, retention strategy, career ladders, people analytics, headcount modeling, comp band analysis.

**Out of Scope**: Employment law advice, immigration processing, payroll operations, benefits administration, workers' compensation claims, union negotiations, individual employee counseling.

**Limitations**: Retention risk scoring relies on manager assessments which may have bias. Comp band analysis uses provided market data -- accuracy depends on benchmark quality. Headcount planner uses linear cost projections that don't account for signing bonuses, relocation, or variable compensation. The pay-gap check needs `gender` M/F on employees and is a heuristic on small groups, not a legal pay-equity audit.

---

## Integration Points

| Skill | Integration |
|-------|-------------|
| `cfo-advisor` | Headcount budget modeling; fully-loaded cost for financial planning |
| `ceo-advisor` | People KPIs for board reporting; attrition risk narrative |
| `coo-advisor` | Hiring timing aligned with operational capacity |
| `cto-advisor` | Engineering hiring scorecards; technical leveling |
| `cro-advisor` | Revenue team quota coverage modeling; sales ramp projections |
| `culture-architect` | Behavioral anchors for performance reviews; engagement programs |
| `founder-coach` | Founder leadership style evolution; delegation frameworks |
| `change-management` | People impact assessment for reorgs; communication sequencing |
