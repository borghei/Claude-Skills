---
name: marketplace-advisor
description: >
  Strategic advisory for two-sided marketplace founders on chicken-and-egg, take
  rates, liquidity, and network effects. Use when scoping a marketplace idea or
  scoring health, or mentioning marketplace, take rate, liquidity, or network effects.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: vertical-advisors
  domain: marketplace
  updated: 2026-05-04
  python-tools: marketplace_health_scorer.py
  tech-stack: marketplace, network-effects
  tags:
    - marketplace
    - network-effects
    - take-rate
    - liquidity
    - two-sided
---

# Marketplace Advisor

Strategic frameworks for two-sided and multi-sided marketplace founders, operators, and product leaders. Marketplaces have distinctive economics — most ecommerce / SaaS playbooks don't translate.

---

## Keywords

marketplace, two-sided market, three-sided market, multi-sided market, supply, demand, liquidity, take rate, network effects, chicken and egg, GMV, repeat rate, fill rate, supply density

---

## Clarify First

Before scoring, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Measurement unit:** whole marketplace or one liquid segment (city/category)? Liquidity beats GMV; a blended global number can hide a broken core (sets what the score actually describes).
- **Category + take rate:** benchmarks vary widely (a commodity-matching marketplace and a full-stack ride or delivery service sit far apart; compare within category), so the take-rate-sustainability dimension is meaningless without the category.
- **Supply, demand, and fill rate:** drive the liquidity and balance dimensions, usually the binding constraint.
- **Repeat rate:** drives repeat-strength; a low repeat often signals off-platform leakage rather than a healthy marketplace.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

```bash
python3 scripts/marketplace_health_scorer.py assets/flawed_metrics.json
```

Checks one market unit against heuristic floors for liquidity, supply/demand balance, repeat, supply density and take-rate sustainability. It reports findings with the value quoted and a fix, not a letter grade. Real output (excerpt):

```text
Marketplace health: Tiny city handyman (flawed)
Read 11 of 11 metrics.

1. [high] liquidity: fill_rate_pct=58
   Rule: fill rate below 75% (heuristic floor)
   Fix: Find the unfilled requests in this unit and recruit supply for them; target 75%+ (needs 17.0 more points).
...
FIX 7 issues
```

### Exit codes

- `0` no findings (`PASS`)
- `1` findings to act on (`FIX n issues`)
- `2` unusable input: missing, empty or invalid JSON, not an object, no recognised metrics, non-numeric or out-of-range values (`BLOCKED: <reason>` on stderr)

---

## Core Workflows

### Workflow 1: Marketplace Health Diagnostic
1. Capture key metrics: GMV, take rate, supply, demand, fill rate, repeat rate
2. Run: `python3 scripts/marketplace_health_scorer.py metrics.json`
3. Identify which dimension is the constraint (usually one of: not enough supply, not enough demand, low repeat, weak liquidity, take rate too high or too low)
4. Plan one focused intervention; don't try to fix all five at once

**Time Estimate:** 2-4 weeks per diagnostic.

### Workflow 2: Chicken-and-Egg Strategy
1. Read `references/marketplace_dynamics.md`
2. Identify your "constrained side" (usually supply for new marketplaces)
3. Pick a strategy: subsidize the constrained side, single-player mode, vertical wedge, geographic concentration
4. Measure liquidity in the smallest viable unit (one city, one category, one buyer segment)

**Time Estimate:** 6-12 months for first liquid segment.

### Workflow 3: Take-Rate Decision
1. Read `references/take_rate_design.md`
2. Benchmark category norms against current public filings for comparable companies (figures quoted in `references/take_rate_design.md`; they change, so check the year before relying on them)
3. Decide: high take rate (full-stack with lots of value-add) vs. low take rate (commodity matching)
4. Plan trajectory: most marketplaces *raise* take rate over time as value-adds compound

**Time Estimate:** 4-8 weeks for first take-rate decision.

---

## Tools

### marketplace_health_scorer.py

Reads a JSON object of metrics for one market unit. Missing metrics are listed as not assessed, never scored as zero. Floors are internal heuristics.

```bash
python3 scripts/marketplace_health_scorer.py metrics.json
python3 scripts/marketplace_health_scorer.py metrics.json --format json
python3 scripts/marketplace_health_scorer.py --input metrics.json
```

(`--json` still works as an alias for `--format json`.) Samples: `assets/sound_metrics.json` (exit 0), `assets/flawed_metrics.json` (exit 1), `assets/malformed_metrics.json` (exit 2).

---

## Reference Guides

- **`references/marketplace_dynamics.md`** — Chicken-and-egg, liquidity, network effects, vertical / horizontal trade-offs
- **`references/take_rate_design.md`** — Take rate benchmarks, when to raise / lower, full-stack vs lean

---

## Templates

- **`assets/marketplace_metrics_template.json`** — Input file for the health scorer with example values to replace with yours

---

## Best Practices

- **Liquidity over GMV.** A marketplace with $10M GMV across 1,000 cities is mostly broken; the same GMV in 5 cities can be liquid and growing.
- **Pick a wedge.** New marketplaces almost always start narrow (single city, single category, single segment) and expand.
- **Measure repeat early.** Marketplaces without repeat are often serving as infrastructure for off-platform transactions (a leakage problem to fix or accept).
- **Take rate ratchets up, rarely down.** Start low to attract supply; add value-adds (payments, fulfillment, insurance, financing) that justify higher take rate.
- **Single-side first when possible.** Some categories let you build a tool for one side that becomes a marketplace once liquid (e.g., OpenTable started as restaurant software).
- **Beware of weak network effects.** Many "marketplaces" lack real network effects — supply on one platform doesn't make demand stickier on that platform. Examine carefully.

---

## Scope & Limitations

**In Scope:**
- Marketplace health scoring on liquidity, supply and demand balance, take-rate sustainability, repeat-rate strength and supply density with `marketplace_health_scorer.py`
- Chicken-and-egg strategy: picking the constrained side, subsidies, single-player mode, vertical wedge and geographic concentration
- Take-rate decisions using category benchmarks and full-stack versus lean models
- Network-effect and leakage checks for two-sided and multi-sided marketplaces

**Out of Scope:**
- General pricing design outside the take rate (see `business-growth/pricing-strategy/`)
- Building supply or demand recruitment funnels (see `marketing/landing-page-generator/`)
- Unit economics for a single-seller online store (see `vertical-advisors/ecommerce-advisor/`)
- Payments, trust and safety, or marketplace platform engineering

**Important Caveats:**
- The scorer uses only the metrics you enter for one market unit, such as a city or category. A blended global input can hide a broken segment.
- Thresholds are internal heuristics, and take-rate benchmarks are approximate figures for named companies. Both vary by category and over time.
- A health score shows where the constraint likely sits. It does not forecast GMV or prove that network effects exist.

---

## Integration Points

- Pairs with `business-growth/pricing-strategy` — take rate is essentially marketplace pricing
- Pairs with `c-level-advisor/agents/cs-ceo-advisor.md` (agent) — marketplace investor expectations differ from SaaS
- Pairs with `marketing/landing-page-generator` for supply / demand recruitment funnels
