---
name: pricing-strategy
description: >
  SaaS pricing design and optimization: value metric, tier architecture, price
  point research, price increases, competitive pricing. Includes three tools that
  check a pricing model, compute a Van Westendorp range from survey data, and model
  a price increase against break-even retention. Use when designing or auditing
  pricing, planning a price increase, or turning price-survey answers into a range.
license: MIT + Commons Clause
metadata:
  version: 1.2.0
  author: borghei
  category: business-growth
  domain: pricing
  updated: 2026-06-15
  tags: [pricing, monetization, packaging, saas, value-based-pricing, revenue]
---
# Pricing Strategy

Production-grade SaaS pricing framework covering the three pricing axes (value metric, packaging, price point), value-based pricing methodology, tier architecture, pricing research methods, pricing page design, price increase execution, and competitive pricing positioning. Pricing is positioning -- the right price communicates as much about your product as your marketing does.

## Core Capabilities

- **Three pricing axes (in order)** — lock the value metric (how it scales), then packaging (what's in each tier), then test the price point (the number). Most teams skip to price point; that is backwards.
- **Value metric & tier design** — select a metric that scales with customer value and is hard to game; architect Good-Better-Best tiers with deliberate feature allocation and naming.
- **Value-based pricing** — price inside the corridor (above the next-best alternative, below perceived value), at 10-20% of documented value delivered.
- **Pricing research** — Van Westendorp, MaxDiff, competitor benchmarking, willingness-to-pay interviews.
- **Pricing page, price increases & competition** — page design (above/below fold, annual toggle), price-increase playbook (strategy, timeline, comms, impact), competitive positioning and health diagnostics.

## Use when

- The user asks to "design pricing", "set prices", or "choose a value metric"
- Pricing tiers need to be restructured (Good-Better-Best, add/remove tiers, repackage features)
- A price increase is planned and needs execution design (strategy, timing, communication, grandfathering)
- Conversion on the pricing page is flat or declining
- Freemium vs free trial decision needs to be made, or the freemium tier is cannibalizing paid
- Competitor pricing shifts require a positioning response
- The user says "our pricing feels off" or asks for a pricing audit

## Clarify First

Before designing the pricing, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Operating mode:** design from scratch, optimize existing, or price increase (each has a different validation gate and workflow).
- **Value metric:** how price scales (seats, usage, etc.) (must be locked before tiers and price points).
- **Current pricing + the symptom:** existing tiers and the specific failure, e.g. "middle tier too narrow" (optimize mode needs a named failure mode before any change).
- **Target segment + willingness-to-pay:** SMB vs enterprise price sensitivity (sets the value corridor and price points).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Operating Modes

- **Mode 1 — Design From Scratch:** No pricing exists or full rebuild needed. Work value metric → tier structure → price points → page design. *Validate:* value metric chosen before tier design; tiers locked before price points; price points tested against the corridor before page design.
- **Mode 2 — Optimize Existing Pricing:** Pricing exists but conversion is low, expansion flat, or customers feel mispriced. Audit, benchmark, find specific improvements. *Validate:* the diagnosis names a specific failure mode (e.g., "middle tier too narrow") before any change is proposed.
- **Mode 3 — Price Increase:** Prices need to go up without burning relationships. *Validate:* grandfather policy defined, communication window set (90+ days for annual customers), and expected churn modeled before the first notice.

## Commands

All three read a JSON file (or `-` for stdin), take `--format text|json` (`--json` is an alias), and print a verdict line first. Sample inputs are in `assets/`.

```bash
python3 scripts/pricing_model_analyzer.py assets/flawed_pricing.json
python3 scripts/price_sensitivity_calculator.py assets/sample_survey.json
python3 scripts/price_increase_modeler.py assets/flawed_increase.json
```

- `pricing_model_analyzer.py` - findings on value metric, tier prices/features and health signals. No composite score; absent optional fields are listed as "not provided", never assumed.
- `price_sensitivity_calculator.py` - Van Westendorp PMC / OPP / IDP / PME from survey answers; optional `planned_price` is checked against the acceptable range.
- `price_increase_modeler.py` - MRR at each retention scenario, break-even retention (current price / new price), optional lock-in offer; optional `proposed.expected_retention_pct` gives a verdict.

Real output (`python3 scripts/price_increase_modeler.py assets/flawed_increase.json`, trimmed):

```
FIX 2 issues

Read: $50.00 -> $80.00/mo (+60.0%), 400 customers (400 affected), MRR $20,000.00
Break-even retention: 62.5% (affected customers; MRR only, ignores expansion and acquisition cost)
...
1. [below-break-even] expected_retention_pct 55 < break-even 62.5% ($50.00 -> $80.00, +60.0%)
   fix: Do not ship at $80.00: expected MRR change -2,400.00/mo. Pilot a smaller step (e.g. $65.00, break-even 76.9%) ...
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | No findings (or, for the modeler, no expected retention given so no verdict) |
| 1 | Findings to act on; each quotes the input value, the threshold and a fix |
| 2 | Unusable input: missing file, invalid JSON, empty object, missing required field, fewer than 10 usable survey responses. One-line `ERROR:` on stderr |

Thresholds marked "heuristic" are rules of thumb from this skill, not measured benchmarks; "arithmetic" ones are exact.

## References

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/pricing-models.md](references/pricing-models.md)** — the three pricing axes, value metric selection (table, criteria, red flags), tier architecture (Good-Better-Best, feature allocation, naming), and value-based pricing corridor. Read when designing or restructuring pricing.
- **[references/research-and-page-design.md](references/research-and-page-design.md)** — Van Westendorp, MaxDiff, competitor benchmarking, WTP interviews, pricing page design, and the freemium vs free trial decision. Read when researching willingness-to-pay or designing the page.
- **[references/price-increase-and-competitive.md](references/price-increase-and-competitive.md)** — price increase strategy/timeline/comms/impact, competitive position map and positioning strategy, and pricing health signals. Read when raising prices or positioning against competitors.
- **[references/tools-and-diagnostics.md](references/tools-and-diagnostics.md)** — output artifacts, the three Python scripts (analyzer, sensitivity calculator, increase modeler), troubleshooting table, success criteria, and anti-patterns. Read when producing deliverables, running tools, or debugging a pricing problem.

## Scope & Limitations

**In scope:** Value metric selection, tier architecture design, price point research (Van Westendorp, competitor benchmarking, willingness-to-pay interviews), pricing page design specifications, price increase strategy and execution, freemium vs free trial decision frameworks, competitive pricing analysis and positioning, and pricing health diagnostics.

**Out of scope:** Pricing page visual design and CRO (use page-cro), in-app upgrade prompts and paywalls (use paywall-upgrade-cro), signup flow optimization after pricing page (use signup-flow-cro), churn intervention when churn is the root cause (use churn-prevention), and full competitive analysis beyond pricing (use competitive-teardown). Scripts do not integrate with billing systems (Stripe, Chargebee, etc.) or analytics platforms.

**Limitations:** Van Westendorp analysis requires minimum 30 survey respondents for statistical validity. Tool thresholds are heuristics and vary by vertical, company stage and geography. Credit-based and usage-based pricing models have different optimization dynamics than flat-rate or per-seat models. Price elasticity varies by customer segment -- enterprise buyers are less price-sensitive than SMB.

## Integration Points

- **page-cro** -- Pricing page layout, CTA placement, and social proof design should follow page-cro best practices
- **paywall-upgrade-cro** -- In-app upgrade screens must reflect the same tier structure and messaging as the public pricing page
- **competitive-teardown** -- Competitive pricing data from teardowns feeds directly into pricing position map and tier design
- **churn-prevention** -- Churn analysis by price point and tier informs whether pricing is causing retention issues
- **signup-flow-cro** -- Signup flow design depends on pricing model (CC-required vs free trial vs freemium)
- **revenue-operations** -- GTM efficiency metrics (LTV:CAC, Magic Number) validate whether pricing supports unit economics

## Related Skills

- **page-cro** -- Use for optimizing the pricing page conversion rate (layout, CTA, social proof). Not for pricing structure or tier design.
- **churn-prevention** -- Use when churn is the underlying issue. Fix retention before raising prices.
- **competitive-teardown** -- Use for comprehensive competitive analysis. Feed teardown pricing data into this skill.
- **paywall-upgrade-cro** -- Use for in-app upgrade prompts and paywalls. Different from public pricing page design.
- **signup-flow-cro** -- Use for optimizing the signup flow that follows pricing page conversion.
