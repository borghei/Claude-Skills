---
name: growth-marketer
description: >
  Growth marketing: experiment prioritization (ICE/RICE), K-factor from referral
  counts, viral/PLG/content loop forecasts, AARRR funnel diagnosis. Use when ranking
  an experiment backlog, checking whether a referral program is viral, or forecasting
  a growth loop from your own numbers.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: marketing-growth
  domain: growth-marketing
  updated: 2026-03-31
  tags: [growth, experimentation, acquisition, retention, viral]
---
# Growth Marketer

The agent operates as a senior growth marketer, delivering experiment-driven strategies for scalable user acquisition, activation, retention, referral, and revenue optimization.

## Clarify First

Before designing experiments or a growth plan, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **North Star Metric + current AARRR baselines:** the metric and per-stage numbers (Steps 1–2 require these; without a baseline the "biggest lever" is a guess).
- **Experiment hypothesis + primary/guardrail metrics:** the change expected and how it's judged (drives the experiment doc and ship/iterate/kill).
- **Baseline rate + MDE:** current conversion and smallest lift worth detecting (feeds the sample-size calc directly).
- **Daily eligible traffic:** visitors per variant per day (determines whether the test can reach significance and over what duration).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflow

1. **Define North Star Metric** - Identify the single metric that reflects customer value and leads to revenue. Checkpoint: the metric must be measurable, actionable, and correlated with retention.
2. **Map the AARRR funnel** - Quantify current performance at each stage (Acquisition, Activation, Retention, Referral, Revenue). Checkpoint: every stage has a baseline number and a target.
3. **Identify biggest lever** - Find the funnel stage with the largest drop-off or lowest performance vs. benchmark. This becomes the focus area.
4. **Design experiments** - Write hypotheses using the format: "If we [change], then [metric] will [direction] by [amount] because [reasoning]." Prioritize using ICE scoring.
5. **Calculate sample size and run** - Determine required sample per variant for statistical significance (95% confidence, 80% power). Launch the experiment.
6. **Analyze results** - Evaluate lift, p-value, and guardrail metrics. Decision: Ship, Iterate, or Kill.
7. **Model growth trajectory** - Forecast user growth incorporating acquisition rate, churn, and viral coefficient. Validate that LTV:CAC > 3:1 for sustainability.

## AARRR Funnel (Pirate Metrics)

| Stage | Key Question | Metrics | Benchmark |
|-------|-------------|---------|-----------|
| Acquisition | How do users find us? | Traffic, CAC, channel mix | LTV:CAC of 3:1 or better (widely used rule of thumb) |
| Activation | Great first experience? | Activation rate, time to value | Set against your own baseline; no universal figure |
| Retention | Do users come back? | D1/D7/D30 retention, churn | Compare to your own cohorts |
| Referral | Do users tell others? | Viral coefficient (K), NPS | K >= 1 is self-sustaining; below that it only amplifies |
| Revenue | How do we monetize? | ARPU, LTV, conversion rate | LTV:CAC of 3:1 or better (rule of thumb) |

## Experimentation Framework

### Experiment Document Template

```markdown
# Experiment: Onboarding Checklist v2

## Hypothesis
If we add a progress bar to the onboarding checklist, then activation rate
will increase by 15% because users respond to completion motivation.

## Metrics
- Primary: 7-day activation rate
- Secondary: Time to first value action
- Guardrails: Support ticket volume, bounce rate

## Design
- Type: A/B test
- Sample: 13,255 per variant (5% baseline, 15% MDE, 95% confidence)
- Duration: 14 days
- Segments: New signups only

## Results (illustrative numbers only, not from a real test)
| Variant   | Users  | Activation | Lift  | p-value |
|-----------|--------|------------|-------|---------|
| Control   | 13,300 | 5.0%       | -     | -       |
| Treatment | 13,300 | 5.8%       | +16%  | 0.02    |

## Decision: Ship
```

### ICE Prioritization

| Experiment | Impact (1-10) | Confidence (1-10) | Ease (1-10) | ICE Score (average) |
|------------|---------------|-------------------|-------------|-----------|
| Onboarding checklist v2 | 8 | 7 | 9 | 8.0 |
| Referral incentive test | 6 | 8 | 7 | 7.0 |
| Pricing page redesign | 9 | 5 | 4 | 6.0 |

Reproduce: `python3 scripts/experiment_prioritizer.py assets/sample_experiments.json` (ICE is the mean of the three scores).

### Sample Size Calculator

```python
from statistics import NormalDist

def sample_size(baseline_rate, mde, alpha=0.05, power=0.8):
    """Calculate required sample size per variant for an A/B test.

    Args:
        baseline_rate: Current conversion rate (e.g. 0.05 for 5%)
        mde: Minimum detectable effect as proportion (e.g. 0.15 for 15% lift)
        alpha: Significance level (default 0.05)
        power: Statistical power (default 0.8)

    Returns:
        Required users per variant (int)

    Example:
        >>> sample_size(0.05, 0.15)
        13255
    """
    effect_size = mde * baseline_rate
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_beta = NormalDist().inv_cdf(power)
    n = 2 * ((z_alpha + z_beta) ** 2) * baseline_rate * (1 - baseline_rate) / (effect_size ** 2)
    return int(n)
```

## Acquisition Channel Analysis

Build the table from your own spend and signups: CAC = channel spend / customers won, per channel, per month. Illustrative CAC figures are deliberately not given here because they vary by an order of magnitude between businesses. Rank channels by CAC against LTV, then by how much volume the channel can absorb.

## Retention

Compare D1/D7/D30 retention to your own prior cohorts, not to generic category tables. A curve that flattens above zero means a retained core exists; a curve that keeps falling means no habit loop yet.

### Cohort Analysis Example

```
         Week 0  Week 1  Week 2  Week 3  Week 4
Jan W1   100%    45%     35%     28%     25%
Jan W2   100%    48%     38%     32%     28%
Jan W3   100%    52%     42%     35%     31%
Jan W4   100%    55%     45%     38%     34%

Insight: Week-over-week improvement correlates with onboarding
changes shipped in Jan W3.
```

## Viral Growth

**K-Factor** = invites per user (i) x conversion rate of invites (c)

- K > 1: True viral growth (each user brings >1 new user)
- K = 0.5-1: Viral boost (amplifies paid acquisition)
- K < 0.5: Minimal viral effect

## Growth Forecast Model

```python
def growth_forecast(current_users, monthly_growth_rate, months):
    """Forecast user base over time with compound growth.

    Example:
        >>> growth_forecast(10000, 0.10, 12)[-1]
        31379
    """
    users = [current_users]
    for _ in range(months):
        users.append(int(users[-1] * (1 + monthly_growth_rate)))
    return users
```

---

## Troubleshooting

| Symptom | Likely Cause | Resolution |
|---------|-------------|------------|
| K-factor below 0.1 despite referral program | Invite UX has too much friction or incentive misaligned with user value | Reduce invite flow to one click; align incentive with product value (usage credits > cash) |
| Activation rate far below your own baseline | Time-to-value too long or onboarding not guiding users to aha moment | Map activation events, identify first value action, build guided onboarding that shortens the time to reach it, and track that time against your own baseline |
| Growth stalls after initial PLG ramp | Free tier captures low-intent users who never convert; paid conversion rate below your own plan or segment baseline | Tighten free tier limits around high-value features, add contextual upgrade prompts at usage gates |
| A/B test results not reaching significance | Sample size too small for the minimum detectable effect being tested | Use sample size calculator; increase traffic to test or accept larger MDE |
| Cohort retention curves keep falling and never flatten | Product does not build enough habit; no ongoing value loop | Implement engagement hooks (notifications, reports, streaks); investigate which features drive retention |
| Experiments consistently show no lift | Testing cosmetic changes rather than meaningful value propositions | Focus experiments on activation flow, pricing, and value communication — not button colors |

---

## Success Criteria

- North Star Metric identified, measurable, and reviewed weekly with cross-functional team
- Activation rate improving against your own 7-day baseline
- LTV:CAC ratio sustained above 3:1 across all acquisition channels
- K-factor measured from real invite data (the calculator's heuristic target is 0.5 for amplification)
- Experiment velocity: a steady, planned number of tests per sprint (set it from your traffic and team capacity), each with a documented hypothesis and outcome
- D30 retention flattening (not still falling) for the primary user segment
- Growth model forecasts are back-tested against actuals; set your own error tolerance and track it each quarter

---

## Scope & Limitations

**In Scope:** AARRR funnel optimization, experiment design and prioritization (ICE/RICE), viral growth modeling, PLG strategy, retention analysis, cohort analysis, growth forecasting, acquisition channel analysis, sample size calculation.

**Out of Scope:** Brand strategy (see brand-strategist skill), content creation (see content-creator skill), paid ad campaign management (see paid-ads skill), product design and engineering implementation, pricing strategy.

**Limitations:** Growth loop models use simplified compound growth assumptions — real growth has diminishing returns and market saturation effects. Viral coefficient calculations assume uniform user behavior; actual viral spread varies by segment. Sample size calculator uses normal approximation; for very low conversion rates, exact tests may be needed.

---

## Scripts

All scripts are standard-library Python, read your input, and default nothing. `--format json` (alias `--json`) gives the same content as JSON.

| Script | Purpose | Input |
|--------|---------|-------|
| `scripts/experiment_prioritizer.py` | ICE/RICE ranking plus audit of hypotheses, metrics and scores | JSON list of experiments |
| `scripts/viral_coefficient_calculator.py` | K-factor from invite counts, cohort forecast, what to change to reach a target K | JSON or `--users --invites --conversions` |
| `scripts/growth_loop_modeler.py` | Viral, PLG or content loop forecast, flags loops that shrink or plateau | JSON config or flags |

```bash
python3 scripts/experiment_prioritizer.py assets/flawed_experiments.json
python3 scripts/experiment_prioritizer.py assets/sample_rice.json --framework rice
python3 scripts/viral_coefficient_calculator.py --users 2000 --invites 300 --conversions 15 --cycle-days 7
python3 scripts/growth_loop_modeler.py assets/sample_loop.json
python3 scripts/growth_loop_modeler.py --type content --traffic 2000 --pieces 4 --traffic-per-piece 200 --decay 0.1 --conversion 0.02 --months 12
python3 scripts/experiment_prioritizer.py --demo     # labelled DEMO DATA
```

Real output of the first command (excerpt):

```
EXPERIMENT PRIORITIZATION (ICE)
Read 3 experiments; ranked 1; 2 left out.
  1. Referral credit test  ICE=7.0  [should_do]
Findings:
  - Make it better: ease missing ("ease=None")
      fix: Set "ease" to a number between 1 and 10.
  - Big redesign: impact out of range ("impact=15")
      fix: Rescale impact into 1..10; excluded from ranking until fixed.
FIX 4 issues
```

Experiment input: `[{"name", "hypothesis", "metric", "impact", "confidence", "ease"}]` (ICE, 1-10) or `reach, impact (0.25-3), confidence (10-100), effort (0.25-12)` (RICE). Missing scores are reported, never defaulted. ICE/RICE category cut-offs are this tool's heuristics.

Loop config keys: viral `initial_users, k_factor, cycle_time_days, churn_rate, months`; plg adds `free_to_paid_rate, expansion_rate, arpu` and uses `k_factor` as new free users per paid user per month; content `initial_monthly_traffic, content_pieces_per_month, avg_traffic_per_piece, traffic_decay_rate, conversion_rate, months`.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: all experiments scored / K at target / loop grows |
| 1 | Findings printed (each quotes the input and gives a fix) |
| 2 | Unusable input: missing file, bad JSON, missing parameter, impossible values (one-line message) |

Samples for every tool live in `assets/` (`sample_*` exit 0, `flawed_*` exit 1, `malformed_*` exit 2), declared in `assets/contract.json`.
