# Customer Success Metric Thresholds (heuristics)

**Status: working heuristics, not sourced benchmarks.** Every number below is a rule-of-thumb starting threshold. None is taken from a named survey or dataset, so none is an industry median or quartile. Replace each with a figure from your own base, or from a published source you cite with its year, before using it to judge a team or a customer.

---

## Core SaaS Metrics

### Net Revenue Retention (NRR)

NRR measures revenue retained from existing customers including expansion, contraction, and churn. It is the single most important metric for SaaS customer success.

**Formula:** (Starting ARR + Expansion - Contraction - Churn) / Starting ARR * 100

| Performance Level | NRR Range | Interpretation |
|-------------------|-----------|----------------|
| Strong | > 130% | Strong expansion engine, very low churn |
| Excellent | 120-130% | Healthy growth from existing customers |
| Good | 110-120% | Solid retention with moderate expansion |
| Target | > 110% | Minimum for sustainable growth |
| Acceptable | 100-110% | Revenue stable but limited expansion |
| Below target | 90-100% | Churn exceeds expansion |
| Concerning | < 90% | Significant revenue erosion |

### Gross Revenue Retention (GRR)

GRR measures revenue retained without counting expansion. It isolates the churn and contraction signal.

**Formula:** (Starting ARR - Contraction - Churn) / Starting ARR * 100

| Performance Level | GRR Range | Interpretation |
|-------------------|-----------|----------------|
| Strong | > 95% | Minimal churn, highly sticky product |
| Excellent | 92-95% | Strong retention |
| Good | 90-92% | Healthy with room to improve |
| Target | > 90% | Common working target (heuristic) |
| Acceptable | 85-90% | Moderate churn, needs focus |
| Below target | 80-85% | High churn impacting growth |
| Concerning | < 80% | Urgent retention problem |

---

## Health Score Benchmarks

### Portfolio Health Distribution (Target)

A healthy CS portfolio should have the following approximate distribution:

| Classification | Target Distribution | Alert Threshold |
|---------------|-------------------|-----------------|
| Green (Healthy) | 60-70% | < 50% triggers portfolio review |
| Yellow (Attention) | 20-30% | > 35% signals systemic issues |
| Red (At Risk) | 5-10% | > 15% requires executive intervention |

## Churn Metrics

### Logo Churn Rate (Annual)

| Performance Level | Rate | Interpretation |
|-------------------|------|----------------|
| Strong | < 5% | Exceptional retention |
| Excellent | 5-8% | Very strong |
| Good | 8-12% | Healthy |
| Acceptable | 12-15% | Room for improvement |
| Below target | 15-20% | Significant churn problem |
| Concerning | > 20% | Urgent -- product-market fit issues likely |

### Churn Leading Indicators

The following metrics have the highest predictive power for churn events:

| Indicator | Lead Time | Correlation with Churn |
|-----------|-----------|----------------------|
| Login frequency decline (>30%) | 60-90 days | Very High |
| NPS drop (>3 points) | 30-60 days | High |
| Executive sponsor departure | 30-90 days | Very High |
| Support escalation rate increase | 30-60 days | High |
| Meeting cancellation increase | 30-45 days | Moderate-High |
| Feature adoption decline | 60-90 days | Moderate |
| Competitor mentions | 30-60 days | Moderate |

---

## Expansion Metrics

### Expansion Revenue Rate

| Performance Level | Rate | Notes |
|-------------------|------|-------|
| Strong | > 30% of total revenue | Strong land-and-expand motion |
| Excellent | 25-30% | Effective expansion engine |
| Good | 20-25% | Solid upsell/cross-sell |
| Target | > 20% | Minimum for healthy growth |
| Below target | 10-20% | Expansion motion needs development |
| Concerning | < 10% | Missing significant expansion opportunity |

### Expansion by Type

| Expansion Type | Typical Contribution | Average Deal Size |
|---------------|---------------------|-------------------|
| Seat Expansion | 40-50% of expansion | 15-25% of contract value |
| Tier Upsell | 25-35% of expansion | 40-80% of contract value |
| Module Cross-sell | 15-25% of expansion | 10-20% of contract value |
| Department Expansion | 5-15% of expansion | 50-100% of contract value |

### Expansion Readiness Indicators

| Signal | Interpretation |
|--------|---------------|
| Seat utilisation > 90% | Ready for seat expansion |
| Feature requests for higher tier | Upsell opportunity |
| Usage of 70%+ of current modules | Ready for cross-sell |
| New department interest | Department expansion play |
| Customer referral activity | Strong relationship, open to expansion |

---

## Engagement Metrics

### Customer Engagement Score (CES) Benchmarks

| Metric | Target | Typical (heuristic) | Warning |
|--------|--------|--------|---------|
| Meeting attendance rate | > 80% | 72% | < 50% |
| Average NPS | > 50 | 35 | < 20 |
| Average CSAT | > 4.2/5 | 3.8/5 | < 3.0/5 |
| Response time (days) | < 2 | 3 | > 5 |
| QBR completion rate | > 90% | 75% | < 60% |

### Time to First Value (TTFV)

| Segment | Target TTFV | Typical TTFV (heuristic) | Warning Threshold |
|---------|------------|------------|-------------------|
| Enterprise | < 30 days | 45 days | > 60 days |
| Mid-Market | < 21 days | 30 days | > 45 days |
| SMB | < 14 days | 21 days | > 30 days |

---

## CSM Operational Metrics

### Portfolio Management

| Metric | Enterprise CSM | Mid-Market CSM | SMB CSM (Tech-Touch) |
|--------|---------------|----------------|---------------------|
| Accounts per CSM | 10-25 | 30-60 | 100-300+ |
| ARR per CSM | $2M-$5M | $2M-$4M | $1M-$3M |
| Touch frequency | Weekly-biweekly | Biweekly-monthly | Quarterly-automated |
| QBR frequency | Quarterly | Semi-annually | Annually |
| Health score reviews | Weekly | Bi-weekly | Monthly |

### CSM Activity Benchmarks

| Activity | Target per Month | Purpose |
|----------|-----------------|---------|
| Strategic calls | 2-4 per account | Relationship building |
| Health score reviews | 4 (weekly) | Portfolio monitoring |
| QBR preparation | 3-5 per quarter | Executive engagement |
| Escalation handling | < 2 per month | Issue resolution |
| Expansion conversations | 1-2 per account | Revenue growth |

---

## Metric Relationships

### Key Correlations

| If This Metric Moves | This Also Tends to Move | Direction |
|---------------------|------------------------|-----------|
| Health score down | Churn probability up | Inverse |
| NPS up | NRR up | Direct |
| TTFV down | GRR up | Inverse |
| Feature adoption up | Expansion rate up | Direct |
| Escalation rate up | NPS down | Inverse |
| Multi-threading depth up | GRR up | Direct |

### The SaaS Retention Equation

**Sustainable Growth requires:** NRR > 110% AND GRR > 90%

If NRR is high but GRR is low: You are churning customers and replacing with expansion from survivors. Not sustainable.

If GRR is high but NRR is low: You retain well but do not expand. Leaving money on the table.

Both high: Healthy, compounding growth from existing customers.

---

**Last Updated:** December 2026. All figures are unsourced heuristics; see the status note at the top.
