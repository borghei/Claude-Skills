---
name: business-investment-advisor
description: >
  Screens and ranks investment opportunities, analyzes portfolio concentration and liquidity, and
  generates or scores due diligence checklists. Use when the user wants to screen investments,
  analyze a portfolio, run due diligence, assess investment risk or check diversification, and can
  supply opportunity or holdings data as JSON.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: finance
  domain: investment
  updated: 2026-04-02
  tags: [investment, portfolio, due-diligence, roi, risk-analysis, diversification]
---
# Business Investment Advisor Skill

## Overview

Production-ready investment analysis toolkit for screening opportunities, analyzing portfolio composition, and generating due diligence checklists. Designed for business owners, angel investors, and corporate development teams evaluating investments from $50K to $50M.

## Clarify First

Before the analysis, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Which task:** screen opportunities, analyze a portfolio, or generate a DD checklist (selects the script and the required input JSON).
- **Screening thresholds:** minimum ROI, maximum payback, and acceptable risk level (drives which opportunities pass and how they rank). The tool applies a 36-month payback and 12-month runway warning as internal heuristics when you give none.
- **Target profile for DD:** investment type, stage, and check size (drives which items and weights the due-diligence checklist generates).
- **Risk tolerance / concentration limits:** max exposure per holding or sector (drives portfolio rebalancing recommendations).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

```bash
# Screen opportunities against your criteria
python3 scripts/investment_screener.py assets/flawed_opportunities.json --min-roi 15 --max-payback 36

# Concentration, liquidity and performance of a portfolio
python3 scripts/portfolio_analyzer.py assets/sample_portfolio.json --profile moderate

# Due diligence checklist (type, stage and amount are required); add --score-file to score it
python3 scripts/due_diligence_checklist.py --type saas --stage series-a --amount 500000 --score-file assets/flawed_scores.json
```

Real output (screener, excerpt):

```
Read 3 opportunities: 2 scored, 1 unscorable.

| Rank | Name | Score | ROI | Risk | Payback | Amount | Tier |
| 1 | Ledgerline SaaS | 81.9 | 28% | Medium | 24mo | $250K | Advance to due diligence |
| 2 | VoltCell Hardware | 32.3 | 12% | Very High | 54mo | $900K | Decline unless the inputs change |

VoltCell Hardware:
  - runway < 12 months (internal heuristic): runway_months=6
    fix: Make funding conditional on a raise or cost plan that extends runway by 6+ months.
  ...
FIX 6 issues
```

All tools take `--format text|json` (`--json` is an alias). Nothing is defaulted: missing required
fields are reported, and optional metrics that are absent are left out of the score and listed.

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | No findings (the checklist generator exits 0 when it generates) |
| 1 | Findings: failed criteria, warnings, unscorable entries, unscored high-priority DD items, or a DD score file covering under 60% of items (`BLOCKED`) |
| 2 | Unusable input: missing or invalid JSON, wrong shape, non-numeric or out-of-range values, missing required arguments |

Samples for every tool are in `assets/` (`sample_*` exit 0, `flawed_*` exit 1, `malformed_*` exit 2);
`assets/contract.json` lists the runs.

## Tools Overview

| Tool | Purpose | Input | Output |
|------|---------|-------|--------|
| `investment_screener.py` | Rank opportunities, flag those failing your criteria | JSON opportunities | Ranked table, findings with fixes |
| `portfolio_analyzer.py` | Concentration, sector, liquidity, performance | JSON holdings | Allocation table, findings with sized fixes |
| `due_diligence_checklist.py` | Checklist by type/stage/amount; scoring | CLI args, optional score JSON | Checklist, scored findings |

## Workflows

### Workflow 1: Opportunity Evaluation Pipeline

1. Compile investment opportunities into JSON format (see Common Patterns)
2. Run `investment_screener.py` with your criteria filters
3. Review ranked results focusing on composite score (an internal heuristic, not a benchmark)
4. For top candidates, run `due_diligence_checklist.py` to generate investigation plan
5. After DD completion, update portfolio model and run `portfolio_analyzer.py`

### Workflow 2: Portfolio Health Check

1. Export current holdings to JSON format
2. Run `portfolio_analyzer.py` to assess diversification
3. Review concentration risk, sector exposure, and liquidity analysis
4. Use recommendations to identify rebalancing opportunities
5. Screen new opportunities with `investment_screener.py` to fill gaps

### Workflow 3: Due Diligence Sprint

1. Run `due_diligence_checklist.py` with target parameters
2. Assign checklist items to team members with deadlines
3. Score each item as investigation progresses (0-10)
4. Re-run with `--score-file scores.json` (`{"fin_01": 8, ...}`) to get the weighted DD score
5. Use composite score to support go/no-go decision

## Reference Documentation

See `references/investment-frameworks.md` for detailed frameworks including:
- Investment scoring methodology
- Risk assessment matrix
- Portfolio diversification guidelines
- Due diligence phase frameworks
- Industry-specific evaluation criteria

## Common Patterns

### Pattern: Investment Opportunities JSON
```json
{
  "opportunities": [
    {
      "name": "TechCo SaaS",
      "type": "equity",
      "sector": "technology",
      "stage": "series-a",
      "amount": 250000,
      "expected_roi_pct": 25.0,
      "risk_level": "high",
      "payback_months": 36,
      "revenue": 1200000,
      "revenue_growth_pct": 85.0,
      "gross_margin_pct": 78.0,
      "burn_rate_monthly": 80000,
      "runway_months": 18
    }
  ]
}
```

### Pattern: Portfolio Holdings JSON
```json
{
  "portfolio": {
    "holdings": [
      {
        "name": "Investment A",
        "type": "equity",
        "sector": "technology",
        "invested": 250000,
        "current_value": 375000,
        "date_invested": "2024-06-15",
        "stage": "series-a",
        "liquidity": "illiquid",
        "status": "active"
      }
    ]
  }
}
```

### Risk Level Definitions

Illustrative heuristics only, not a published standard or a rule the tools enforce.

| Level | Expected Return | Loss Probability | Typical Payback |
|-------|----------------|-----------------|-----------------|
| Low | 5-10% | < 10% | < 24 months |
| Medium | 10-20% | 10-30% | 24-48 months |
| High | 20-40% | 30-50% | 36-60 months |
| Very High | 40%+ | > 50% | 48+ months |

## Scope & Limitations

**In Scope:**
- Screening and ranking investment opportunities with `investment_screener.py` on a weighted composite score (return, risk, growth, efficiency, payback), with filters for minimum ROI, maximum payback, risk level, sector and amount
- Portfolio diversification and concentration analysis with `portfolio_analyzer.py` against a conservative, moderate or aggressive risk profile
- Due diligence checklists from `due_diligence_checklist.py` by company type (SaaS, e-commerce, marketplace, hardware, general), stage and check size, plus a weighted DD score from a score file
- Frameworks in `references/investment-frameworks.md`: scoring method, risk assessment matrix, diversification guidelines and DD phases

**Out of Scope:**
- DCF valuation, ratio analysis and financial statement modelling (see `finance/financial-analyst/`)
- SaaS metric calculation such as MRR, churn, LTV and CAC (see `finance/saas-metrics-coach/`)
- M&A deal process and integration planning (see `c-level-advisor/ma-playbook/`)
- Legal review of term sheets and investment documents (see `c-level-advisor/general-counsel-advisor/`)
- Pricing of public securities, trade execution and tax treatment

**Important Caveats:**
- The tools score only what is entered in the JSON. Expected ROI, risk level, payback and current holding values are manual inputs, and the tools fetch no market or company data.
- Composite weights, profile limits, warning thresholds and score bands are internal heuristics, not published benchmarks, and the risk level table above is illustrative.
- They rank options consistently but do not estimate the real probability of loss.
- The output is decision support, not investment, legal or tax advice. A generated DD checklist does not show that diligence was done.
