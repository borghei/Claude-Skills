---
name: product-strategist
description: >
  Audits and cascades company OKRs from a JSON file (flags activity-style or
  unmeasurable key results, orphaned KRs and idle teams, then computes product
  and team targets), plus PESTEL and TAM-SAM-SOM templates. Use when planning a
  quarter's OKRs, checking whether key results are measurable and owned, or
  running a market or macro-environment analysis.
license: MIT + Commons Clause
metadata:
  version: 1.1.0
  author: borghei
  category: product
  domain: product-strategy
  updated: 2026-12-03
  tags: [product-strategy, okr, market-analysis, positioning]
---
# Product Strategist

Strategic toolkit for a Head of Product: an OKR auditor and cascader, and templates for PESTEL and market sizing.

## Clarify First

The tool needs your numbers; it never supplies any. Ask for what is missing:

- **Company objectives and key results** with a baseline (`current`), a `target` and a `unit` for each.
- **Teams** that receive the cascade, with keywords that appear in their KR titles or the KR ids they own.
- **Product contribution:** the fraction of each company delta product owns (default 0.3, a planning assumption, not a benchmark).

## Quick Start

```bash
python3 scripts/okr_cascade_generator.py assets/sample_okrs.json
python3 scripts/okr_cascade_generator.py assets/flawed_okrs.json --format json
cat okrs.json | python3 scripts/okr_cascade_generator.py -
```

Real output (`assets/flawed_okrs.json`, excerpt):

```
Read: 2 objectives, 3 key results, 2 teams. Product contribution: 150% of each company delta.
...
1. [CO-1-KR1] "Launch the new onboarding flow": KR is an activity, not an outcome. Fix: restate as the metric it should move: '<metric> from <current> to <target>'
2. [CO-1-KR2] "current = target = 12": target equals baseline: nothing to achieve. Fix: set a target different from the baseline
...
FIX 9 issues
```

The sound sample prints the product and per-team target tables and ends `PASS: every KR is measurable and owned`.

### Input

```json
{"quarter": "Q1 2027", "product_contribution": 0.3,
 "teams": [{"name": "Growth", "keywords": ["signup"], "owns": ["CO-1-KR2"]}],
 "company": {"objectives": [{"id": "CO-1", "title": "Grow the active user base",
   "key_results": [{"id": "CO-1-KR1", "title": "Weekly active users", "current": 100000, "target": 150000, "unit": "users"}]}]}}
```

### What it checks

| Rule | Basis |
|------|-------|
| KR has numeric `current`, `target`, a unit, and target differs from current | measurability, `references/okr_framework.md` |
| KR title does not start with an activity verb (launch, ship, build ...) | outcome over output, `references/okr_framework.md` |
| 2-5 KRs per objective, at most 5 objectives | heuristic |
| Unique ids; contribution in (0, 1] | structural |
| Every KR is owned by at least one team; every team owns at least one KR | cascade completeness |

Cascade math: product target = `current + (target - current) * contribution`. A team's target is the product delta split evenly among the teams that own the KR. Works for KRs that decrease (latency, churn).

### Flags

| Flag | Description |
|------|-------------|
| `input` | OKR JSON file, or `-` for stdin |
| `--format text\|json` | output format (`--json` is an alias) |
| `--contribution`, `-c` | override `product_contribution` |

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | every KR measurable and owned |
| 1 | findings (each quotes the input and gives a fix) |
| 2 | unusable input: missing file, empty, invalid JSON, no `company.objectives` |

---

## PESTEL Analysis Framework

Evaluate macro-environment forces that impact product strategy. PESTEL is a decision lens, not a checklist -- use it to inform roadmap decisions, identify threats before they materialize, and spot opportunities competitors miss.

### When to Use

- Annual/quarterly strategic planning sessions.
- Entering a new market or geography.
- Evaluating regulatory or economic changes that affect your product.
- Pre-investment analysis for new product lines.

### PESTEL Template

```markdown
## PESTEL Analysis

**Product/Company:** [Name]
**Analysis Purpose:** [Decision this analysis informs]
**Time Horizon:** [e.g., 12 months, 3 years]
**Geography/Scope:** [e.g., US, EU, Global]

### 1. Political Factors
| Factor | Impact | Opp/Threat | Product Implication |
|---|---|---|---|
| Government policies | | | |
| Political stability | | | |
| Trade regulations | | | |
| Taxation policy | | | |

### 2. Economic Factors
| Factor | Impact | Opp/Threat | Product Implication |
|---|---|---|---|
| Economic growth | | | |
| Inflation rate | | | |
| Exchange rates | | | |
| Consumer spending | | | |

### 3. Social Factors
| Factor | Impact | Opp/Threat | Product Implication |
|---|---|---|---|
| Demographics | | | |
| Cultural trends | | | |
| Lifestyle changes | | | |
| Consumer attitudes | | | |

### 4. Technological Factors
| Factor | Impact | Opp/Threat | Product Implication |
|---|---|---|---|
| Tech advancements | | | |
| R&D activity | | | |
| Automation | | | |
| Digital transformation | | | |

### 5. Environmental Factors
| Factor | Impact | Opp/Threat | Product Implication |
|---|---|---|---|
| Climate change | | | |
| Sustainability | | | |
| Resource scarcity | | | |
| Environmental regs | | | |

### 6. Legal Factors
| Factor | Impact | Opp/Threat | Product Implication |
|---|---|---|---|
| Compliance requirements | | | |
| IP rights | | | |
| Employment laws | | | |
| Health & safety regs | | | |

### Strategic Synthesis
- **Top 3 Opportunities:** [List]
- **Top 3 Threats:** [List]
- **Strategic Implications for Product:** [List]

### Assumptions to Validate
- [Assumption 1]
- [Assumption 2]
```

### Next Steps After PESTEL

1. Generate a mitigation and monitoring plan (Recommended)
2. Convert into a one-page executive risk brief
3. Generate scenario planning for best/base/worst case
4. Map top threats into roadmap guardrails

---

## TAM-SAM-SOM Market Sizing

Estimate market size for product opportunities using Total Addressable Market, Serviceable Available Market, and Serviceable Obtainable Market analysis.

### When to Use

- Evaluating new product or feature investment.
- Preparing investor or board presentations.
- Comparing market opportunities across product lines.
- Go-to-market planning and resource allocation.

### Market Sizing Framework

#### Step 1: Define the Problem Space

Describe the problem your product solves. Be specific about the job-to-be-done, not the product category.

#### Step 2: Define Geographic Scope

Specify the geographic region (e.g., US, Europe, Global) and relevant data sources:

| Region | Primary Data Sources |
|---|---|
| US | Census Bureau, BLS, industry trade orgs |
| Europe | Eurostat, local statistical agencies |
| Global | World Bank, IMF, global industry reports |

#### Step 3: Identify Industry Segments

What specific industry or market segments does this problem relate to?

#### Step 4: Define Customer Profile

Who are the potential customers? Define by problem characteristics, not demographics.

### TAM-SAM-SOM Template

```markdown
## Market Sizing Analysis

**Problem Space:** [Description]
**Geographic Region:** [Scope]
**Industry Segments:** [Relevant segments]
**Customer Profile:** [Who is affected]

### Total Addressable Market (TAM)
- **Description:** The total market demand for the problem space
- **Population Estimate:** [Number of potential users/organizations]
- **Market Size Estimate:** $[Annual revenue opportunity]
- **Methodology:** [Top-down from industry reports / Bottom-up from customer count]
- **Data Sources:** [List sources]

### Serviceable Available Market (SAM)
- **Segment of TAM:** [The portion you can realistically serve]
- **Filters Applied:** [Geography, segment, capability constraints]
- **Population Estimate:** [Number]
- **Market Size Estimate:** $[Amount]
- **SAM as % of TAM:** [Percentage]

### Serviceable Obtainable Market (SOM)
- **Realistically Capturable:** [What you can win in 1-3 years]
- **Competitive Position:** [Your share vs. alternatives]
- **Population Estimate:** [Number]
- **Market Size Estimate:** $[Amount]
- **SOM as % of SAM:** [Percentage]

### Assumptions & Risks
- [Key assumption about market size]
- [Key assumption about capture rate]
- [Risk that could shrink the market]
```

### Market Sizing Tips

- **Top-down:** Start from industry reports, narrow by filters. Good for ballpark estimates.
- **Bottom-up:** Count potential customers, multiply by expected revenue per customer. More credible for investors.
- **Triangulate:** Use both methods and reconcile. Significant gaps indicate wrong assumptions.
- SOM is typically 1-5% of SAM for startups, 10-20% for established companies in year 1.

---

---

## Reference Documents

| Document | Description |
|----------|-------------|
| `references/okr_framework.md` | OKR methodology and writing guidelines |
| `references/strategy_types.md` | Growth, retention, revenue, innovation and operational strategies |
| `references/examples/sample_growth_okrs.json` | Example OKR set (illustrative values, not the tool's input format) |

## Troubleshooting

| Problem | Cause | Solution |
|---------|-------|----------|
| "no team owns this KR" | No team keyword appears in the KR or objective title | Add a keyword or list the KR id under the team's `owns` |
| "team owns no key result" | Keywords match nothing | Use words that appear in KR titles |
| "KR is an activity" | Title starts with launch/ship/build | Name the metric the launch should move |
| Exit 2 | Wrong JSON shape | Compare with `assets/sample_okrs.json` |

## Scope & Limitations

- Audits and cascades OKRs you supply; it does not write objectives or choose metrics for you.
- No progress tracking, metric collection or individual-level OKRs.
- Team targets assume an even split among owners; adjust by hand where capacity differs.
