---
name: ceo-advisor
description: >
  Executive leadership guidance for strategic decisions, org development, and
  stakeholder management. Use when planning strategy, preparing board
  presentations, managing investors, or making executive decisions.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: c-level
  domain: ceo-leadership
  updated: 2026-12-03
  python-tools: strategy_analyzer.py, financial_scenario_analyzer.py
  frameworks: executive-decision-framework, board-governance, investor-relations
  tags:
    - ceo
    - strategy
    - leadership
    - board
    - stakeholder-management
---
# CEO Advisor

Strategic frameworks and tools for chief executive leadership, organizational transformation, and stakeholder management.

## Keywords
CEO, chief executive officer, executive leadership, strategic planning, board governance, investor relations, board meetings, board presentations, financial modeling, strategic decisions, organizational culture, company culture, leadership development, stakeholder management, executive strategy, crisis management, organizational transformation, investor updates, strategic initiatives, company vision

## Clarify First

CEO advice turns most on the decision in front of you, the company's stage, and the runway behind it. Settle the inputs below before advising. When one is missing or vague and would change the answer, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **The decision and how reversible it is:** M&A, a pivot, a restructuring or a leadership change goes through the Go/No-Go framework and usually the board; a routine call does not. Reversibility sets how much evidence and consultation the answer needs.
- **Company stage:** fundraising strategy, board dynamics and what a healthy scorecard looks like differ between seed, Series B and late stage. Advice pitched at the wrong stage is the easiest way for this skill to mislead.
- **Cash, burn and runway:** the financial scenario analyzer starts from cash, burn rate and revenue. Without them, NPV and break-even month are guesses, and a growth bet that suits 30 months of runway can be reckless at 9.
- **Who the output is for:** the board, investors, the leadership team and all employees need different framing, detail and timing, even for the same decision.

If `~/.claude/company-context.md` exists (written by `cs-onboard`), start from it and ask only about what it doesn't cover or what may have changed since it was written. Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants an answer straight away, give it and state your assumptions at the top.

## Quick Start

### For Strategic Planning
```bash
python3 scripts/strategy_analyzer.py assets/sample_company.json
```
Scores your leadership team's 0-100 factor ratings, flags weak factors and strong competitive forces, and ranks initiatives. Copy `assets/sample_company.json` and replace the values with your own.

### For Financial Scenarios
```bash
python3 scripts/financial_scenario_analyzer.py assets/sample_scenarios.json
```
Projects your base case under weighted scenarios and flags cash-outs, short runway and negative NPV. Copy `assets/sample_scenarios.json` and replace the values with your own. Input schemas and exit codes are under [Tool Reference](#tool-reference).

### For Decision Making
Review `references/executive_decision_framework.md` for structured decision processes.

### For Board Management
Use templates in `references/board_governance_investor_relations.md` for board packages.

### For Culture Building
Implement frameworks from `references/leadership_organizational_culture.md` for transformation.

## Core CEO Responsibilities

### 1. Vision & Strategy

#### Setting Direction
- **Vision Development**: Define 10-year aspirational future
- **Mission Articulation**: Clear purpose and why we exist
- **Strategy Formulation**: 3-5 year competitive positioning
- **Value Definition**: Core beliefs and principles

#### Strategic Planning Cycle
```
Q1: Environmental Scan
- Market analysis
- Competitive intelligence
- Technology trends
- Regulatory landscape

Q2: Strategy Development
- Strategic options generation
- Scenario planning
- Resource allocation
- Risk assessment

Q3: Planning & Budgeting
- Annual operating plan
- Budget allocation
- OKR setting
- Initiative prioritization

Q4: Communication & Launch
- Board approval
- Investor communication
- Employee cascade
- Partner alignment
```

### 2. Capital & Resource Management

#### Capital Allocation Framework
```bash
# Run financial scenario analysis on your own base case and scenarios
python3 scripts/financial_scenario_analyzer.py assets/sample_scenarios.json
```

```text
Allocation priorities:
1. Core Operations (40-50%)
2. Growth Investments (25-35%)
3. Innovation/R&D (10-15%)
4. Strategic Reserve (10-15%)
5. Shareholder Returns (varies)
```

#### Fundraising Strategy
- **Seed/Series A**: Product-market fit focus
- **Series B/C**: Growth acceleration
- **Late Stage**: Market expansion
- **IPO**: Public market access
- **Debt**: Non-dilutive growth

### 3. Stakeholder Leadership

#### Stakeholder Priority Matrix
```
         Influence →
         Low        High
    High ┌─────────┬─────────┐
Interest │ Keep    │ Manage  │
    ↑    │Informed │ Closely │
         ├─────────┼─────────┤
    Low  │Monitor  │  Keep   │
         │         │Satisfied│
         └─────────┴─────────┘

Primary Stakeholders:
- Board of Directors
- Investors
- Employees
- Customers

Secondary Stakeholders:
- Partners
- Community
- Media
- Regulators
```

### 4. Organizational Leadership

#### Culture Development
From `references/leadership_organizational_culture.md`:

**Culture Transformation Timeline**:
- Months 1-2: Assessment
- Months 2-3: Design
- Months 4-12: Implementation
- Months 12+: Embedding

**Key Levers**:
- Leadership modeling
- Communication
- Systems alignment
- Recognition
- Accountability

### 5. External Representation

#### CEO Communication Calendar

**Daily**:
- Customer touchpoint
- Team check-in
- Metric review

**Weekly**:
- Executive team meeting
- Board member update
- Key customer/partner call
- Media opportunity

**Monthly**:
- All-hands meeting
- Board report
- Investor update
- Industry engagement

**Quarterly**:
- Board meeting
- Earnings call
- Strategy review
- Town hall

## Executive Routines

### Daily CEO Schedule Template

```
6:00 AM - Personal development (reading, exercise)
7:00 AM - Day planning & priority review
8:00 AM - Metric dashboard review
8:30 AM - Customer/market intelligence
9:00 AM - Strategic work block
10:30 AM - Meetings block
12:00 PM - Lunch (networking/thinking)
1:00 PM - External meetings
3:00 PM - Internal meetings
4:30 PM - Email/communication
5:30 PM - Team walk-around
6:00 PM - Transition/reflection
```

### Weekly Leadership Rhythm

**Monday**: Strategy & Planning
- Executive team meeting
- Metrics review
- Week planning

**Tuesday**: External Focus
- Customer meetings
- Partner discussions
- Investor relations

**Wednesday**: Operations
- Deep dives
- Problem solving
- Process review

**Thursday**: People & Culture
- 1-on-1s
- Talent reviews
- Culture initiatives

**Friday**: Innovation & Future
- Strategic projects
- Learning time
- Planning ahead

## Critical CEO Decisions

### Go/No-Go Decision Framework

Use framework from `references/executive_decision_framework.md`:

**Major Decisions Requiring Framework**:
- M&A opportunities
- Market expansion
- Major pivots
- Large investments
- Restructuring
- Leadership changes

**Decision Checklist**:
- [ ] Problem clearly defined
- [ ] Data/evidence gathered
- [ ] Options evaluated
- [ ] Stakeholders consulted
- [ ] Risks assessed
- [ ] Implementation planned
- [ ] Success metrics defined
- [ ] Communication prepared

### Crisis Management

#### Crisis Leadership Playbook

**Level 1 Crisis** (Department)
- Monitor situation
- Support as needed
- Review afterwards

**Level 2 Crisis** (Company)
- Activate crisis team
- Lead response
- Communicate frequently

**Level 3 Crisis** (Existential)
- Take direct control
- Board engagement
- All-hands focus
- External communication

## Board Management

### Board Meeting Success

From `references/board_governance_investor_relations.md`:

**Preparation Timeline**:
- T-4 weeks: Agenda development
- T-2 weeks: Material preparation
- T-1 week: Package distribution
- T-0: Meeting execution

**Board Package Components**:
1. CEO Letter (1-2 pages)
2. Dashboard (1 page)
3. Financial review (5 pages)
4. Strategic updates (10 pages)
5. Risk register (2 pages)
6. Appendices

### Managing Board Dynamics

**Building Trust**:
- Regular communication
- No surprises
- Transparency
- Follow-through
- Respect expertise

**Difficult Conversations**:
- Prepare thoroughly
- Lead with facts
- Own responsibility
- Present solutions
- Seek alignment

## Investor Relations

### Investor Communication

**Earnings Cycle**:
1. Pre-announcement quiet period
2. Earnings release
3. Conference call
4. Follow-up meetings
5. Conference participation

**Key Messages**:
- Growth trajectory
- Competitive position
- Financial performance
- Strategic progress
- Future outlook

### Fundraising Excellence

**Pitch Deck Structure**:
1. Problem (1 slide)
2. Solution (1-2 slides)
3. Market (1-2 slides)
4. Product (2-3 slides)
5. Business Model (1 slide)
6. Go-to-Market (1-2 slides)
7. Competition (1 slide)
8. Team (1 slide)
9. Financials (2 slides)
10. Ask (1 slide)

## Performance Management

### Company Scorecard

**Financial Metrics**:
- Revenue growth
- Gross margin
- EBITDA
- Cash flow
- Runway

**Customer Metrics**:
- Acquisition
- Retention
- NPS
- LTV/CAC

**Operational Metrics**:
- Productivity
- Quality
- Efficiency
- Innovation

**People Metrics**:
- Engagement
- Retention
- Diversity
- Development

### CEO Self-Assessment

**Quarterly Reflection**:
- What went well?
- What could improve?
- Key learnings?
- Priority adjustments?

**Annual 360 Review**:
- Board feedback
- Executive team input
- Skip-level insights
- Self-evaluation
- Development plan

## Succession Planning

### CEO Succession Timeline

**Ongoing**:
- Identify internal candidates
- Develop high potentials
- External benchmarking

**T-3 Years**:
- Formal succession planning
- Candidate assessment
- Development acceleration

**T-1 Year**:
- Final selection
- Transition planning
- Communication strategy

**Transition**:
- Knowledge transfer
- Stakeholder handoff
- Gradual transition

## Personal Development

### CEO Learning Agenda

**Core Competencies**:
- Strategic thinking
- Financial acumen
- Leadership presence
- Communication
- Decision making

**Development Activities**:
- Executive coaching
- Peer networking (YPO/EO)
- Board service
- Industry involvement
- Continuous education

### Work-Life Integration

**Sustainability Practices**:
- Protected family time
- Exercise routine
- Mental health support
- Vacation planning
- Delegation discipline

**Energy Management**:
- Know peak hours
- Block deep work time
- Batch similar tasks
- Take breaks
- Reflect daily

## Tools & Resources

### Essential CEO Tools

**Strategy & Planning**:
- Strategy frameworks (Porter, BCG, McKinsey)
- Scenario planning tools
- OKR management systems

**Financial Management**:
- Financial modeling
- Cap table management
- Investor CRM

**Communication**:
- Board portal
- Investor relations platform
- Employee communication tools

**Personal Productivity**:
- Calendar management
- Task management
- Note-taking system

### Key Resources

**Books**:
- "Good to Great" - Jim Collins
- "The Hard Thing About Hard Things" - Ben Horowitz
- "High Output Management" - Andy Grove
- "The Lean Startup" - Eric Ries

**Frameworks**:
- Jobs-to-be-Done
- Blue Ocean Strategy
- Balanced Scorecard
- OKRs

**Networks**:
- YPO (Young Presidents' Organization)
- EO (Entrepreneurs' Organization)
- Industry associations
- CEO peer groups

## Success Metrics

### CEO Effectiveness Indicators

✅ **Strategic Success**
- Vision clarity and buy-in
- Strategy execution on track
- Market position improving
- Innovation pipeline strong

✅ **Financial Success**
- Revenue growth targets met
- Profitability improving
- Cash position strong
- Valuation increasing

✅ **Organizational Success**
- Culture thriving
- Talent retained
- Engagement high
- Succession ready

✅ **Stakeholder Success**
- Board confidence high
- Investor satisfaction
- Customer NPS strong
- Employee approval rating

## Red Flags

⚠️ Missing targets consistently  
⚠️ High executive turnover  
⚠️ Board relationship strained  
⚠️ Culture deteriorating  
⚠️ Market share declining  
⚠️ Cash burn increasing  
⚠️ Innovation stalling  
⚠️ Personal burnout signs

---

## Tool Reference

Both tools read a JSON file (positional path, `--input FILE`, or `-` for stdin), print text by default or JSON with `--format json` (`--json` is a legacy alias), and run on built-in example data only with `--demo`, which is labelled `DEMO DATA`. Neither tool fills a missing value with a default: what was read and what was missing are listed at the top of every report. Standard library only, no network.

| Exit code | Meaning |
|---|---|
| `0` | `PASS`: no findings |
| `1` | `FIX n issues`: findings to act on, each with the input value, the rule, and a fix |
| `2` | `BLOCKED: <reason>`: missing, empty, non-JSON or wrong-shape input (one line, no traceback) |

All thresholds are internal heuristics, not external benchmarks, and are labelled that way in the output.

### strategy_analyzer.py

Scores the leadership team's self-assessed factors (0-100, higher = stronger) across five weighted pillars, reads competitive-force ratings and a product portfolio, and ranks initiatives for the weakest pillars.

```bash
python3 scripts/strategy_analyzer.py assets/sample_company.json            # exit 0
python3 scripts/strategy_analyzer.py assets/flawed_company.json            # exit 1
python3 scripts/strategy_analyzer.py assets/flawed_company.json --format json
python3 scripts/strategy_analyzer.py assets/malformed_company.json         # exit 2
```

**Input schema** (full version in `--help`):

| Key | Type | Notes |
|---|---|---|
| `company` | text | optional |
| `market_position` | object | `market_share`, `brand_strength`, `competitive_advantage`, `customer_loyalty` (0-100) |
| `financial_health` | object | `revenue_growth`, `profitability`, `cash_flow`, `unit_economics` |
| `operational_excellence` | object | `efficiency`, `quality`, `scalability`, `innovation` |
| `organizational_capability` | object | `talent`, `culture`, `leadership`, `agility` |
| `growth_potential` | object | `market_size`, `expansion_opportunities`, `product_pipeline`, `partnerships` |
| `competitive_forces` | object, optional | `rivalry`, `suppliers`, `buyers`, `substitutes`, `new_entrants` (0-100, higher = stronger force) |
| `products` | list, optional | `{name, market_growth_pct, relative_market_share}`; relative share = yours / largest competitor's |
| `swot` | object, optional | four lists of text, echoed into the report |

**Findings** (heuristics): a factor below 40; a pillar below 50 with no factor already flagged; fewer than 15 of 20 factors scored (below 10, no overall score is shown); a competitive force at 70 or more; a product with market growth under 10% and relative share under 1.0 (the conventional growth-share matrix cut-offs). Pillar weights: market 25%, financial 25%, operations 20%, organization 20%, growth 10%. Missing factors are left out of every average, never counted as zero.

Excerpt from `assets/flawed_company.json`:

```text
FIX 8 issues: Brightline Robotics strategic position
Read: 12 of 20 factors; 4 of 5 competitive forces; 2 product(s) classified
Strategic health score: 43.3/100 (Weak), from self-assessed factors, 60% coverage
| market_position | 25% | 35.0 | Weak | 3/4 |
| operational_excellence | 20% | n/a | not scored | 0/4 |
...
3. [weak-factor] financial_health.profitability = 25
   Rule: factor below 40 (heuristic)
   Fix: Rank products and segments by contribution margin and reprice or stop the bottom one this quarter.
```

### financial_scenario_analyzer.py

Projects three years of revenue, EBITDA, free cash flow and cash balance per scenario, finds the month cash runs out, and computes NPV (plus IRR when `initial_investment` and `exit_revenue_multiple` are given), a probability-weighted NPV and a sensitivity table. Each year is computed from the base year, so growth is never compounded twice.

```bash
python3 scripts/financial_scenario_analyzer.py assets/sample_scenarios.json      # exit 0
python3 scripts/financial_scenario_analyzer.py assets/flawed_scenarios.json      # exit 1
python3 scripts/financial_scenario_analyzer.py assets/flawed_scenarios.json --format json
python3 scripts/financial_scenario_analyzer.py assets/malformed_scenarios.json   # exit 2
```

**Input schema** (full version in `--help`):

| Key | Type | Notes |
|---|---|---|
| `discount_rate` | number | required unless every scenario sets its own (`0.12` = 12%) |
| `exit_revenue_multiple` | number, optional | terminal value = year-3 revenue x multiple; without it NPV covers 3 years only and is not judged |
| `initial_investment` | number, optional | t0 outflow; needed for IRR |
| `policy.min_runway_months` | number, optional | runway floor, default 12 |
| `base_case` | object | `revenue` (> 0), `cogs`, `operating_expenses`, `cash`; optional `monthly_burn` (else derived from base EBITDA) |
| `scenarios[]` | list | `name`, `probability` (0-1), `growth_rate`, `opex_growth`; optional `growth_model` (`compound`/`linear`), `cogs_ratio` (else base ratio), `opex_multiplier`, `capex_ratio`, `working_capital_pct` (else excluded), `discount_rate`, `assumptions` |

**Findings** (heuristics): cash balance below zero within 36 months (fix: the amount to raise, when to start, given a ~6-month raise, or the opex cut that avoids it); runway under 12 months at current burn (fix: the burn or raise that gives 18 months); probability-weighted NPV below zero when an exit multiple is given (fix: the opex-growth cut that breaks even); probabilities not summing to 1 (fix: normalised values).

Excerpt from `assets/flawed_scenarios.json`:

```text
FIX 3 issues: Brightline Robotics financial scenarios
| Plan | 0.40 | 8,232,000 USD | -86.1% | -16,362,660 USD | 6 | 2,262,937 USD | n/a |
...
1. [cash-out] 'Plan' (p=0.40) runs out in month 6, lowest balance -16,362,660 USD; ...
   Rule: cash balance below 0 within 36 months (heuristic)
   Fix: Raise at least 16,362,660 USD to fund 'Plan', the most likely scenario that runs out, and start now (a round takes about 6 months, heuristic), or cut base opex by 3,154,552 USD a year (62%). ...
2. [runway] cash 2,400,000 USD / monthly burn 300,000 USD (input) = 8.0 months
```

`assets/contract.json` declares every sample run and its expected exit code; check it with `python3 scripts/skill_contract_check.py --skill c-level-advisor/ceo-advisor` from the repository root.

---

## Troubleshooting

| Problem | Likely Cause | Fix |
|---------|-------------|-----|
| Strategy analysis shows "not scored" or a coverage finding | Fewer than half (or three quarters) of the 20 factors were rated | Rate the factors listed under "Missing"; the tool never fills gaps with a default |
| A tool prints `BLOCKED:` and exits 2 | Input is missing, not JSON, or a field has the wrong type or range | Fix the field named in the message; compare with the matching `assets/sample_*.json` |
| Board loses confidence in CEO updates | Updates are vague or miss key metrics | Use the 3-sentence executive summary format; lead with numbers, not narratives |
| Strategic plan exists but execution stalls | No OKR cascade or accountability mechanism | Tie strategy to quarterly rocks; review weekly in L10 meetings |
| Investor updates generate more questions than answers | Missing key metrics or unclear narrative | Follow Monthly Metrics Package template; include variance explanations for every miss |
| Crisis response is reactive and chaotic | No pre-defined severity levels or response playbook | Implement 3-level crisis framework; run tabletop exercises quarterly |
| Culture initiatives don't stick | No reinforcement mechanism; treated as one-time event | Embed culture metrics in performance reviews; CEO models behaviors visibly |
| Board meeting prep is always last-minute | No structured T-minus timeline | Implement the T-14 to T-0 preparation workflow; assign Chief of Staff as owner |

---

## Success Criteria

- Strategic health score improves quarter-over-quarter (tracked via strategy_analyzer.py)
- Board confidence rating maintained at 8+/10 (informal quarterly feedback)
- Investor update sent within 24 hours of month-end close with zero data discrepancies
- Crisis response time: Level 1 within 24 hours, Level 2 within 4 hours, Level 3 immediate
- Executive team alignment: 90%+ of leadership can articulate top 3 company priorities identically
- Succession plan exists for CEO and all direct reports, reviewed annually
- CEO time allocation: 40%+ on strategic work, less than 25% on operational firefighting

---

## Scope & Limitations

**In Scope**: Strategic planning frameworks, financial scenario modeling, board governance, investor relations, crisis management, culture development, CEO routines and decision frameworks.

**Out of Scope**: Legal advice, regulatory filings, actual fundraising execution, personal coaching beyond frameworks, industry-specific competitive intelligence, board member recruiting.

**Limitations**: Strategy analyzer scores self-assessed ratings, so it is only as honest as the team that rates; its thresholds are heuristics. Financial scenario models use yearly compound or linear growth with no seasonality, debt or tax -- they are directional, not precise forecasts. Crisis playbooks provide structure but cannot predict specific crisis scenarios.

---

## Integration Points

| Skill | Integration |
|-------|-------------|
| `cfo-advisor` | Financial scenarios, fundraising strategy, board financial sections |
| `board-deck-builder` | Executive summary and strategic outlook sections of board decks |
| `board-meeting` | CEO leads Phase 1 context and Phase 5 synthesis review |
| `chief-of-staff` | Routes strategic questions; synthesizes multi-advisor outputs |
| `company-os` | CEO sets vision that feeds 1-year plan and quarterly rocks |
| `culture-architect` | Culture transformation frameworks; values-to-behaviors translation |
| `founder-coach` | CEO personal development and leadership evolution |
| `strategic-alignment` | Validates goal cascade from vision to team-level OKRs |
