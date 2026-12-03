---
name: cmo-advisor
description: >
  Fractional-CMO advisor with three offline tools: per-channel ROI/CAC/MER from
  your channel data, budget reallocation across channels, and brand-health
  checks on survey data. Use when you have channel spend and results to audit,
  need to move budget between channels, want to check brand metrics, or are
  planning positioning, demand-gen campaigns and lead scoring.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: executive-leadership
  domain: cmo-leadership
  updated: 2026-03-31
  tags: [marketing, brand, demand-gen, growth, revenue]
---
# CMO Advisor

The agent acts as a fractional CMO, providing strategic marketing guidance using your own numbers; figures below marked (heuristic) are planning rules of thumb, not measured benchmarks.

## Clarify First

Marketing advice depends most on company stage, the ideal customer, and the goal the budget has to hit. Settle the inputs below before advising. When one is missing or vague and would change the answer, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Stage, ARR and team size:** budget size, org design and CAC targets differ by stage (set a CAC target from your own gross margin and payback goal, not a stage average). Stage and ICP are the minimum the workflow needs to proceed.
- **ICP and main competitors:** positioning, messaging and channel choice all start from who the buyer is and what they would buy instead.
- **The goal and the budget:** the channel mix optimizer allocates differently when optimizing for ROI than for pipeline, and a fixed budget caps the plan. Brand and demand gen pull the same budget in different directions.

If `~/.claude/company-context.md` exists (written by `cs-onboard`), start from it and ask only about what it doesn't cover or what may have changed since it was written. Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants an answer straight away, give it and state your assumptions at the top.

## Workflow

1. **Gather context** -- Identify company stage, ICP, current ARR, and marketing team size. Validate that at least stage and ICP are defined before proceeding.
2. **Audit current performance** -- Collect funnel metrics (visitors, MQLs, SQLs, pipeline, revenue). Flag any stage where conversion is below the benchmarks in the Channel Performance table.
3. **Define positioning** -- Draft a positioning statement using the template below. Confirm differentiation against the top two competitors.
4. **Build channel plan** -- Select channels from the Channel Performance Framework, allocate budget using the B2B SaaS Budget Allocation split, and set per-channel CAC targets.
5. **Design lead scoring** -- Configure the Lead Scoring Model and set the MQL threshold. Validate that the threshold produces a manageable volume for the sales team.
6. **Create campaign plan** -- Fill in the Campaign Planning Template for the first priority campaign. Include success metrics and required assets.
7. **Establish measurement cadence** -- Set daily, weekly, monthly, and quarterly review rhythms using the Reporting Cadence below.

## Positioning Statement Template

```
For [target customer]
Who [statement of need or opportunity]
[Product name] is a [product category]
That [statement of key benefit]
Unlike [primary competitive alternative]
Our product [statement of primary differentiation]
```

## Marketing Budget Allocation (heuristic starting split, not a measured benchmark)

| Function | % of Budget |
|----------|-------------|
| Demand Generation | 35-45% |
| Content & Brand | 15-20% |
| Marketing Ops & Tech | 15-20% |
| Events & Field | 10-15% |
| People & Overhead | 15-20% |

## Channel Performance Framework

| Channel | CAC | Volume | Quality | Scalability |
|---------|-----|--------|---------|-------------|
| Organic Search | $ | High | Medium | Medium |
| Paid Search | $$ | Medium | High | High |
| Social Organic | $ | Medium | Low | Medium |
| Social Paid | $$ | High | Medium | High |
| Content | $ | High | High | Medium |
| Events | $$$ | Low | High | Low |
| Partnerships | $$ | Medium | High | Medium |

## Lead Scoring Model (starting weights, heuristic: recalibrate on closed-won data)

| Action | Points |
|--------|--------|
| Website visit | 1 |
| Content download | 5 |
| Email open | 1 |
| Email click | 3 |
| Webinar registration | 10 |
| Webinar attendance | 15 |
| Demo request | 25 |
| Pricing page visit | 10 |

**MQL Threshold**: start at 50 points (heuristic); calibrate against your own MQL-to-SQL conversion

## Lead Stages

Visitor > Known > Engaged > MQL > SAL > SQL > Opportunity > Customer

## Campaign Planning Template

```
CAMPAIGN: [Name]
OBJECTIVE: [Specific goal]
AUDIENCE: [Target segment]
CHANNELS: [Distribution channels]
TIMELINE: [Start - End dates]
BUDGET: [Total investment]

KEY MESSAGES:
- Primary: [Main message]
- Secondary: [Supporting points]

SUCCESS METRICS:
- Leads: [Target]
- Pipeline: [Target]
- Cost per lead: [Target]

ASSETS REQUIRED:
- [ ] Landing page
- [ ] Email sequence
- [ ] Ad creative
- [ ] Content pieces
```

## Messaging Framework

| Audience | Pain Point | Solution | Proof Point |
|----------|------------|----------|-------------|
| Buyer 1 | [Problem] | [How we help] | [Evidence] |
| Buyer 2 | [Problem] | [How we help] | [Evidence] |
| User 1 | [Problem] | [How we help] | [Evidence] |

## Reporting Cadence

- **Daily**: Campaign performance (spend, clicks, conversions)
- **Weekly**: Pipeline and stage-over-stage conversion
- **Monthly**: Full funnel analysis, MQL-to-SQL conversion, CAC trend
- **Quarterly**: Channel ROI review, budget reallocation decisions

## Multi-Touch Attribution Model

| Touch | Weight |
|-------|--------|
| First Touch | 30% |
| Lead Creation | 20% |
| Opportunity Creation | 30% |
| Closed Won | 20% |

## Content Types by Funnel Stage

| Stage | Formats |
|-------|---------|
| Awareness | Blog posts, social content, podcasts, industry reports |
| Consideration | Ebooks/guides, webinars, case studies, comparison guides |
| Decision | Product demos, ROI calculators, testimonials, implementation guides |

## Example: Series-B SaaS Demand-Gen Plan

A Series-B SaaS company ($8M ARR, 12-person marketing team) targeting mid-market DevOps buyers:

```
Budget: $2.4M annual ($200K/mo)
Allocation:
  Demand Gen (40%):  $960K -- Paid search ($300K), LinkedIn Ads ($250K),
                               Content syndication ($200K), Events ($210K)
  Content & Brand (18%): $432K
  Ops & Tech (17%):      $408K
  People (25%):          $600K

Targets:
  MQLs/month: 400  |  SQL conversion: 25%  |  Pipeline/quarter: $6M
  Blended CAC: $18K  |  CAC Payback: 14 months
```

## Marketing Org by Stage

| Stage | Roles |
|-------|-------|
| Series A (5-10) | Head of Marketing, Content/Brand, Demand Gen, Marketing Ops |
| Series B (10-20) | CMO, Director Brand, Director Demand Gen, Manager Content, Manager Ops, ICs |
| Series C+ (20+) | CMO, VP Brand, VP Demand Gen, VP Revenue Marketing, VP Marketing Ops, Specialized teams |

---

## Tool Reference

All three tools take a JSON file (positional or `--input`, `-` for stdin), support `--format text|json` (`--json` is a legacy alias), use only the standard library and make no network calls. Run them from the skill folder. Sample inputs are in `assets/`.

| Tool | Input | What it flags |
|------|-------|---------------|
| `scripts/marketing_roi_calculator.py` | `channels[]` with `name`, `spend` and optional `leads`, `mqls`, `sqls`, `customers_won`, `pipeline_generated`, `revenue_attributed`; optional `new_arr_period`, `total_marketing_spend`, `total_revenue`, `target_cac` | channels with revenue below spend, spend with zero customers, CAC above target, MER below 1.0x, pipeline coverage below 3x (heuristic), funnel stages that exceed the previous stage |
| `scripts/channel_mix_optimizer.py` | `channels[]` with `name`, `current_spend`, the goal metric (`revenue_attributed`, `pipeline_generated` or `customers_won`), optional `saturation_pct`, `min_spend`, `max_spend`; optional `total_budget`, `target_cac` | moves larger than 10% (heuristic noise floor) toward the modelled optimum; projected CAC above target |
| `scripts/brand_health_tracker.py` | flat metrics (`aided_awareness_pct`, `unaided_awareness_pct`, `consideration_pct`, `nps`, `share_of_voice_pct`, `nrr_pct`, ...), optional `competitors[]` and `historical[]` | recognised-but-not-recalled, awareness not converting, share of voice behind, NRR below 100%, negative NPS, declines between the last two periods |

```bash
python3 scripts/marketing_roi_calculator.py assets/flawed_channels.json
python3 scripts/channel_mix_optimizer.py assets/flawed_mix.json --goal pipeline
python3 scripts/channel_mix_optimizer.py assets/flawed_mix.json --budget 800000 --format json
python3 scripts/brand_health_tracker.py assets/flawed_brand.json
```

Real output (excerpt) of `python3 scripts/marketing_roi_calculator.py assets/flawed_channels.json`:

```
| Channel | Spend | Customers | CAC | Pipeline | Revenue | ROI |
| Events | $100,000 | 3 | $33,333 | $120,000 | $50,000 | -50% |
| Outbound | $90,000 | 0 | n/a | $60,000 | $0 | -100% |

Blended CAC $14,000 | MER 0.42x | Pipeline coverage 2.7x

2. [channel-loses-money] Outbound: spend $90,000, revenue attributed $0 (ROI -100%)
   Rule: revenue_attributed < spend (break-even rule)
   Fix: Cut Outbound from $90,000 to at most $0; redeploy the freed $90,000 toward Referral ...
FIX 6 issue(s)
```

Behaviour you can rely on:
- Missing optional fields are reported as `n/a` and listed under "Read", never scored as zero.
- The mix optimizer models each channel as `value * (spend/current)^(1 - saturation_pct/100)`. A channel without `saturation_pct` is held at its current spend and the report says so. The projection is a model of your inputs, not a forecast. Allocations always sum to the budget.
- The brand tracker gives no composite score, because aided awareness, NPS, share of voice and NRR use different units.
- Every finding quotes your value, names the rule and threshold, and gives a concrete fix; at most three ranked next actions.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | No findings (`PASS`) |
| 1 | Findings the user should act on (`FIX n issue(s)`) |
| 2 | Unusable input: missing, empty, not JSON, wrong shape, impossible values. One line on stderr starting `BLOCKED:` |

---

## Troubleshooting

| Problem | Likely Cause | Fix |
|---------|-------------|-----|
| Blended CAC increasing quarter over quarter | Channel saturation or scaling into less efficient channels | Run `python3 scripts/channel_mix_optimizer.py`; cut lowest-ROI channels; increase investment in highest-ROI |
| Marketing-sourced pipeline share low | Over-reliance on outbound/sales-sourced; marketing underinvesting in demand gen | Shift budget: set a marketing-sourced pipeline target from your own history; invest in content + paid channels |
| Aided awareness low in target market | Insufficient top-of-funnel investment; brand treated as afterthought | Fund brand explicitly; measure aided awareness quarterly |
| MQL-to-SQL conversion falling | Lead scoring threshold too low or ICP mismatch | Recalibrate MQL threshold; audit scoring model; tighten ICP definition |
| Marketing Efficiency Ratio (MER) below 1.0x | Spending more on marketing than generating in new ARR | Audit channel mix; pause negative-ROI channels; focus on proven converters |
| No brand tracking in place | Brand is not measured, so declines go unseen | Run a quarterly brand survey and check it with `python3 scripts/brand_health_tracker.py` |

---

## Success Criteria

- MER (new ARR / marketing spend) above 1.0x (break-even); set your own higher target from gross margin
- Blended CAC at or below the `target_cac` you set from payback goal and gross margin
- Pipeline coverage of 3x quarterly new ARR or your own measured ratio (3x is a heuristic)
- No channel with revenue attributed below spend without a written reason
- Brand metrics measured every quarter, with no unexplained decline (`brand_health_tracker.py`)
- Channel mix reviewed quarterly with `channel_mix_optimizer.py` and budget moved on the result

---

## Scope & Limitations

**In Scope**: Marketing ROI calculation, channel performance analysis, brand health tracking, lead scoring, campaign planning, budget allocation optimization, multi-touch attribution, competitive share of voice.

**Out of Scope**: Content creation, creative design, social media posting, email campaign execution, event logistics, PR execution, website development.

**Limitations**: Marketing ROI calculator uses provided attribution data -- accuracy depends on attribution model quality. Brand health tracker relies on survey data you supply which may have sampling bias. Channel mix optimizer uses historical performance with diminishing returns modeling -- future performance may differ due to market changes. MER calculation requires accurate new ARR attribution which many companies struggle to measure precisely.

---

## Integration Points

| Skill | Integration |
|-------|-------------|
| `cro-advisor` | Pipeline contribution alignment; marketing-sourced vs sales-sourced targets |
| `cfo-advisor` | Marketing budget as % of revenue; CAC payback for unit economics |
| `ceo-advisor` | Brand positioning alignment with company vision |
| `cpo-advisor` | Product marketing alignment; feature launch campaigns |
| `board-deck-builder` | Growth/marketing section with CAC, pipeline, channel performance |
| `chief-of-staff` | Routes market strategy and brand questions |
| `competitive-intel` | Competitive positioning; share of voice vs competitors |
