---
name: sales-engineer
description: >
  Scores RFP/RFI requirement coverage with a bid/no-bid call, builds a competitive
  feature matrix with battlecard, and plans proof-of-concept engagements from a JSON brief.
  Use when a pre-sales engineer must answer an RFP, prepare for a competitive deal,
  or scope a POC with measurable success criteria.
license: MIT + Commons Clause
metadata:
  version: 1.1.0
  author: borghei
  category: business-growth
  domain: sales-engineering
  updated: 2026-12-03
  tags: [sales-engineering, demos, poc, technical-sales, solutions]
---
# Sales Engineer Skill

Pre-sales engineering support: three stdlib-only tools that judge your own input (a JSON file you write) and say what to fix, plus templates and references for demos and proposals. No network, no CRM integration.

## Clarify First

Ask only what changes the result: which deliverable (RFP coverage, competitive matrix, POC plan); the requirement list with priorities; the competitors in the deal; the POC scope and measurable success criteria. If the user wants a result straight away, run the tool and state your assumptions.

## Commands

All three read a JSON file (positional or `--input`), accept `--format text|json` (`--json` is an alias) and print a verdict line first: `PASS`, `FIX n issue(s)`, or (on stderr) `BLOCKED: reason`.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: nothing the user must act on |
| 1 | Findings: each quotes the input, names the rule and gives a fix |
| 2 | Unusable input: missing, empty, invalid JSON, wrong shape (one `BLOCKED:` line, no traceback) |

### 1. `rfp_response_analyzer.py`: coverage and bid/no-bid

```bash
python3 scripts/rfp_response_analyzer.py assets/sample_rfp_data.json
python3 scripts/rfp_response_analyzer.py assets/flawed_rfp_data.json --format json
```

Each requirement needs `priority` (must-have / should-have / nice-to-have) and `coverage_status` (full / partial / planned / gap). Credit: 100% / 50% / 25% / 0%; weight 3x / 2x / 1x. A requirement with an unreadable status or priority is reported and excluded, never scored as zero. Missing `effort_hours` is reported, not counted as 0h.

Bid logic (internal heuristic thresholds, adjust to your bid policy): more than 3 must-have gaps is NO-BID; coverage of 70% or more is BID; 50-70% is CONDITIONAL BID (NO-BID when `strategic_value` is low); below 50% is NO-BID. Exit 0 only for a BID with no findings.

Real output (`assets/sample_rfp_data.json`, exit 0):

```
PASS: BID at 84.5% coverage, 0 must-have gap(s)

# RFP response analysis
- Rfp Name: Enterprise Data Analytics Platform RFP
- Read: 21 of 21 requirements scored, 0 unreadable
...
## Bid recommendation: BID
- coverage 84.5% meets the 70% threshold
- Basis: internal heuristic thresholds, not an external benchmark
```

On `assets/flawed_rfp_data.json` it exits 1 with `FIX 8 issue(s): NO-BID at 50.0% coverage, 5 must-have gap(s)`, one finding per gap with a fix, and a paste-ready compliance matrix (also under `compliance_matrix_markdown` in JSON).

### 2. `competitive_matrix_builder.py`: matrix, differentiators, battlecard

```bash
python3 scripts/competitive_matrix_builder.py assets/sample_competitive_data.json
python3 scripts/competitive_matrix_builder.py assets/flawed_competitive_data.json --format json
```

Input: `our_product`, `competitors`, and `categories` (each with `name`, `weight`, `features`; each feature has `scores` per product as full / partial / limited / none or 3 / 2 / 1 / 0). Missing or invalid cells are listed as unscored and excluded from the maths, never counted as "none". A vulnerability (a competitor outscores us) is a finding when the gap is 2 levels or more (internal heuristic). Scores are your own assessment; the tool does not verify them. Output includes win themes and a battlecard (`battlecard_markdown` in JSON).

### 3. `poc_planner.py`: POC plan

```bash
python3 scripts/poc_planner.py assets/sample_poc_brief.json
python3 scripts/poc_planner.py assets/flawed_poc_brief.json --format json
```

The brief needs `poc_name` and at least one of `scope_items` / `success_criteria`; the tool exits 2 without them instead of inventing criteria. Optional: `complexity` (low/medium/high), `num_integrations`, `phases`, `stakeholders`, `champion`, `decision_maker`, `start_date`, `data_ready`, `competitors`. Findings: criteria without a metric and target, no champion / decision maker / stakeholders / start date. Resource hours and the scorecard weights are planning heuristics, labelled as such in the output. Output ends with a success-criteria table to paste into the POC agreement.

## 5-Phase Workflow

1. **Discovery:** map requirements, architecture, constraints; run `rfp_response_analyzer.py` on the requirement list.
2. **Solution design:** map capabilities to requirements; run `competitive_matrix_builder.py` for differentiators and exposed features.
3. **Demo:** build a script per stakeholder from `assets/demo_script_template.md`; rehearse failure paths.
4. **POC:** agree measurable criteria first, then run `poc_planner.py`; track results in `assets/poc_scorecard_template.md`.
5. **Proposal:** compile results into `assets/technical_proposal_template.md`; do a win/loss review after the decision.

## Reference Knowledge Bases

| Reference | Description |
|-----------|-------------|
| `references/rfp-response-guide.md` | RFP/RFI response best practices, compliance matrix, bid/no-bid framework |
| `references/competitive-positioning-framework.md` | Competitive analysis methodology, battlecard creation, objection handling |
| `references/poc-best-practices.md` | POC planning methodology, success criteria, evaluation frameworks |

## Asset Templates

| Template | Purpose |
|----------|---------|
| `assets/technical_proposal_template.md` | Technical proposal with executive summary, solution architecture, implementation plan |
| `assets/demo_script_template.md` | Demo script with agenda, talking points, objection handling |
| `assets/poc_scorecard_template.md` | POC evaluation scorecard with weighted scoring |
| `assets/sample_*.json`, `flawed_*.json`, `malformed_*.json` | Sound (exit 0), flawed (exit 1) and malformed (exit 2) inputs for each tool |
| `assets/expected_output.json` | Real `--format json` output of the RFP analyzer on `sample_rfp_data.json` |

## Communication Style

- **Technical yet accessible** - Translate complex concepts for business stakeholders
- **Confident and consultative** - Position as trusted advisor, not vendor
- **Evidence-based** - Back every claim with data, demos, or case studies
- **Stakeholder-aware** - Tailor depth and focus to audience (CTO vs. end user vs. procurement)

## Reference targets (heuristics, not benchmarks)

Win rate, sales-cycle length and POC conversion targets differ by company and segment; set your own from your CRM history. The thresholds the tools use (70% / 50% coverage, 2-level gap, 3.5/5 pass score, 80h / 200h effort, 6-week timeline) are internal heuristics and say so in their output.

## Troubleshooting

| Problem | Likely Cause | Resolution |
|---------|-------------|------------|
| RFP coverage score below 50% triggering No-Bid | Product gaps in must-have requirements or incorrect coverage assessment | Review gap items -- distinguish true gaps from items addressable via configuration, integration, or roadmap commitment; reassess before declining |
| Competitive matrix shows vulnerabilities in 3+ categories | Product gaps relative to a specific competitor, or scoring does not reflect actual competitive dynamics | Validate scoring with field SEs who have competed against this vendor; focus battlecard on differentiators where you lead, not where you trail |
| POC-to-close conversion below your target | POC scope too broad, success criteria not aligned with buyer priorities, or wrong stakeholders involved | Narrow POC to 3-5 use cases tied to buyer's stated pain; get written agreement on success criteria before starting; ensure executive sponsor participates in evaluation |
| Win rate below your target | Technical win but commercial loss, late involvement in deal, or poor discovery leading to misaligned demos | Engage earlier in sales cycle; improve discovery quality using MEDDIC framework; align demo storyline to buyer's language not product features |
| Demo-to-POC conversion below your target | Demo did not address buyer's specific use case or was too generic | Customize every demo to buyer's stated requirements; use their data or industry-specific scenarios; include Q&A and next-step proposal at end |
| RFP response time exceeds 2 weeks | Manual response process without templates or pre-built content library | Build a response library indexed by requirement category; use rfp_response_analyzer.py to prioritize effort on must-have items |
| Low stakeholder engagement | Key decision-makers not involved in technical evaluation | Map stakeholder roles early; ensure executive briefing alongside technical deep-dives; send personalized follow-up to each stakeholder |

---

## Scope & Limitations

**In scope:** RFP/RFI coverage scoring, competitive feature matrices, POC planning, demo and proposal templates. **Out of scope:** pricing and negotiation (use pricing-strategy), post-sale implementation (customer-success-manager), CRM or RFP-platform integrations. Results are only as good as the statuses and scores you enter. POC hour estimates assume the default 5-week shape; regulated industries often need longer.

## Integration Points

- **revenue-operations:** deals needing technical validation; win/loss data feeds pipeline analysis
- **customer-success-manager:** POC results and criteria hand off for adoption tracking
- **product-team:** RFP gaps marked planned or gap feed roadmap prioritisation
- **marketing:** competitive intelligence feeds battlecards
