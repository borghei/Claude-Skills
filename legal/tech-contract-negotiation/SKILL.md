---
name: tech-contract-negotiation
description: >
  Classifies a technology contract draft clause by clause as provider-favorable, balanced or
  client-favorable (quoting each term with an opening ask) and scores deal complexity into a tier.
  Use when you receive a vendor or client draft for a SaaS, services or B2B technology deal and
  need to know what to push back on, or when sizing the effort and approvals for a deal.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: The Glass Room
  category: legal
  domain: contract-negotiation
  updated: 2026-04-10
  tags: [contract-negotiation, technology-agreements, b2b, sla, indemnification]
---
> **⚠️ EXPERIMENTAL** — This skill is provided for educational and informational purposes only. It does NOT constitute legal advice. All responsibility for usage rests with the user. Consult qualified legal professionals before acting on any output.

# Tech Contract Negotiation Skill

## Overview

Production-ready negotiation toolkit for technology services agreements, professional services contracts, and B2B transactions. Provides a Three-Position Framework (provider-favorable, balanced, client-favorable) for every major provision, Deal-Size Tactics across 5 tiers, Five-Tier Objection Handling, regulatory leverage arguments, and concession roadmaps. Designed for legal counsel, procurement leads, and sales/deal desk teams negotiating technology contracts from $100K to $10M+.

## Table of Contents

- [Tools](#tools)
- [Reference Guides](#reference-guides)
- [Workflows](#workflows)
- [Troubleshooting](#troubleshooting)
- [Success Criteria](#success-criteria)
- [Scope & Limitations](#scope--limitations)
- [Anti-Patterns](#anti-patterns)
- [Tool Reference](#tool-reference)

## Clarify First

Before the analysis, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Which side you are on:** provider vs client — the `--perspective` input that flips position classification and your target positions.
- **Deal value + complexity parameters:** drive the deal tier (1-5), expected timeline, and number of rounds.
- **Your bright lines / non-negotiables:** define what cannot be conceded vs what can be traded in the concession roadmap.
- **Applicable regulations:** GDPR, DORA, NIS2, SOX — determine which regulatory-leverage arguments are genuine vs would destroy credibility.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Tools

Both tools read your file, exit `0` / `1` / `2` (see Exit codes), and take `--format text|json` (`--json` is an alias).

### 1. Negotiation Position Analyzer (`scripts/negotiation_position_analyzer.py`)

Reads contract text, finds terms in five provisions (liability, IP, payment, SLA, warranties) and flags every term that works against your side. Each finding quotes the sentence, names the rule, and gives an opening ask. Weights are an internal heuristic.

```bash
python3 scripts/negotiation_position_analyzer.py assets/flawed_vendor_contract.txt
python3 scripts/negotiation_position_analyzer.py contract.txt --perspective provider
python3 scripts/negotiation_position_analyzer.py contract.txt --format json
```

Real output (excerpt, `assets/flawed_vendor_contract.txt`):

```
NEGOTIATION POSITION ANALYSIS (perspective: client)
Read: 23 sentences, 17 recognised terms.
  1. [HIGH] ip_ownership: Provider retains all IP favors provider
     Quote: "Provider shall retain all intellectual property in the services and any work product."
     Fix: Ask that the client owns deliverables created for it (assignment on payment), ...
FIX 14 issues
```

### 2. Deal Complexity Scorer (`scripts/deal_complexity_scorer.py`)

Scores 7 dimensions from a JSON file and reports tier, timeline, rounds and focus areas (planning heuristics, not market benchmarks). All eight required fields must be present; nothing is defaulted. Findings are dimensions scoring 4+ and contradictory inputs, each with a fix.

```bash
python3 scripts/deal_complexity_scorer.py assets/sample_deal.json
python3 scripts/deal_complexity_scorer.py assets/flawed_deal.json --format json
python3 scripts/deal_complexity_scorer.py deal_params.json --deal-value 5000000
```

Required fields: `deal_value`, `duration_months`, `parties`, `regulatory_requirements` (list), `multi_jurisdictional`, `technical_complexity` (low|moderate|high|very_high), `strategic_importance` (low|moderate|high|strategic), `ip_sensitivity` (low|moderate|high|critical). Optional booleans: `custom_development`, `data_processing`, `system_integration`.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Analyzer: no term works against your side. Scorer: no dimension at 4+ and no contradictions. |
| 1 | Findings to act on (verdict line `FIX n issues`). |
| 2 | Unusable input: missing or unreadable file, text under 50 characters, no contract terms found, invalid or incomplete JSON. One-line message on stderr. |

Samples in `assets/` cover each outcome; `assets/contract.json` lists the runs the contract checker executes.

## Reference Guides

| Reference | Purpose |
|-----------|---------|
| `references/three_position_framework.md` | Provider/balanced/client positions for 5 major provisions with deal-size tactics |
| `references/objection_handling.md` | Five-tier objection methodology, prediction matrix, communication templates |
| `references/regulatory_leverage.md` | GDPR, DORA, NIS2, SOX leverage arguments, concession roadmap, industry considerations |

## Workflows

### Workflow 1: Pre-Negotiation Assessment

1. **Classify the deal** -- Run `deal_complexity_scorer.py` with deal parameters to determine tier, timeline, and focus areas
2. **Analyze the draft** -- Run `negotiation_position_analyzer.py` on the initial contract to map current positions
3. **Identify gaps** -- Compare position map against your target positions from `three_position_framework.md`
4. **Prepare objection responses** -- Review `objection_handling.md` for predicted objections based on client type
5. **Map regulatory leverage** -- Identify applicable frameworks from `regulatory_leverage.md`

### Workflow 2: Active Negotiation

1. **Open with position** -- Use the Opening Position Statement template from `objection_handling.md`
2. **Handle pushback** -- Apply Five-Tier Objection Handling: Acknowledge, Market Context, Business Rationale, Alternatives, Bright Lines
3. **Track concessions** -- Follow the 4-tier concession roadmap (Easy Gives through Bright Lines)
4. **Re-analyze after redlines** -- Run `negotiation_position_analyzer.py` on each revised draft
5. **Close** -- Use Closing the Deal template; verify no Bright Lines were crossed

### Workflow 3: Deal Review and Approval

1. **Final position analysis** -- Run analyzer on execution-ready draft
2. **Complexity validation** -- Confirm final terms match expected deal tier parameters
3. **Regulatory check** -- Verify all mandatory regulatory provisions are present
4. **Document concessions** -- Record what was traded and why for future negotiations
5. **Approval package** -- Combine position map, complexity score, and concession log

## Troubleshooting

| Problem | Cause | Solution |
|---------|-------|----------|
| Analyzer flags everything as provider-favorable | Input is a vendor's first draft (expected) | That is the point: work the findings by severity. Use `--perspective provider` if you are the vendor |
| Complexity scorer returns Tier 5 for a small deal | High regulatory or multi-jurisdictional flags triggered | Review the regulatory and jurisdiction inputs; lower if overestimated |
| Position map shows no IP provisions detected | Contract uses non-standard terminology for IP clauses | Check for terms like "work product," "deliverables ownership," or "background IP" manually |
| Deal timeline estimate seems too short | Scorer does not account for internal approval delays | Add internal review buffer (typically 1-2 weeks per approval level) to the estimated timeline |
| Objection framework doesn't cover a specific pushback | Counterparty raised an atypical demand | Start with Acknowledge tier; frame using closest Market Context example; escalate to Bright Lines if needed |
| Regulatory leverage arguments rejected as irrelevant | Framework doesn't apply to counterparty's jurisdiction | Verify which regulations actually bind each party; remove inapplicable leverage points |

## Success Criteria

Targets below are internal goals, not measured results.

- **Position Accuracy**: Analyzer classifications agree with expert review (target; not yet measured)
- **Deal Tier Alignment**: Complexity scorer tier matches actual negotiation effort within one tier for 90% of deals
- **Negotiation Efficiency**: Average number of negotiation rounds reduced by 30% compared to ad-hoc approach
- **Concession Tracking**: 100% of material concessions documented with rationale and trade-off analysis
- **Bright Line Protection**: Zero instances of crossing defined Bright Lines without executive escalation and approval
- **Regulatory Coverage**: All applicable regulatory provisions identified and addressed in 95%+ of contracts
- **Time-to-Signature**: Deals close within estimated timeline +/- 20% for 80% of negotiations

## Scope & Limitations

**This skill covers:**
- Technology services agreements, SaaS subscriptions, professional services contracts, and B2B licensing deals
- Negotiation position analysis for liability, IP, payment, SLA, and warranty provisions
- Deal complexity scoring with tier-based recommendations for timeline, rounds, and focus areas
- Regulatory leverage for GDPR, DORA, NIS2, and SOX in technology contract contexts
- Objection handling frameworks and communication templates for common negotiation scenarios

**This skill does NOT cover:**
- Employment agreements, M&A transactions, real estate contracts, or consumer-facing terms of service
- Jurisdiction-specific legal advice or attorney-client privileged analysis (this is a framework, not legal counsel)
- Contract drafting from scratch (assumes an existing draft to analyze and negotiate)
- Litigation strategy, dispute resolution beyond contract clauses, or enforcement proceedings
- Price negotiation tactics for commodity purchases or non-technology procurement

## Anti-Patterns

| Anti-Pattern | Why It Fails | Better Approach |
|--------------|-------------|-----------------|
| Treating every provision as a Bright Line | Counterparty disengages when everything is non-negotiable | Classify provisions into 4 concession tiers; trade Easy Gives early to build goodwill |
| Skipping deal complexity assessment | Under-preparing for complex deals or over-preparing for simple ones | Always run complexity scorer first to calibrate effort, timeline, and approval requirements |
| Using regulatory leverage when the regulation doesn't apply | Destroys credibility and trust with informed counterparties | Verify applicability before citing any regulation; use the genuine-vs-preference test from the framework |
| Accepting "this is our standard template" at face value | Every template is negotiable; accepting defaults leaves value on the table | Analyze the "standard" template with the position analyzer to identify moveable provisions |
| Negotiating provisions in isolation | Conceding on SLAs without linking to liability caps creates exposure | Use the Three-Position Framework holistically; link related provisions (SLAs to credits to liability) |

## Tool Reference

Run either script with `--help` for the full option list. Options: `--format {text,json}`, `--json` (alias), analyzer `--perspective {provider,client}` (default client), scorer `--deal-value N` (override, must be positive).

**Outputs:** analyzer gives what was read, position per provision, findings (quote, rule, fix), at most three next actions and a verdict. Scorer gives the 7 dimension scores, composite, tier, timeline, rounds, findings (quote, rule, fix), at most three next actions and a verdict.
