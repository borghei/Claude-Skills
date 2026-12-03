# Paid Ads Campaign Playbook

> **About the numbers in this file.** CPC ranges, budget minimums, CPA/CTR/CPM benchmarks, frequency
> thresholds and scaling percentages below are directional heuristics from practitioner experience, not
> sourced statistics. They vary by industry, country and auction. Replace them with your own account data
> before using them as targets; the scripts in this skill never use them.

## Platform Selection Guide

### Platform Comparison

| Platform | Best For | Audience Signal | Typical CPC | Minimum Budget |
|----------|----------|----------------|-------------|----------------|
| **Google Search** | High-intent demand capture | Search keywords (what they want now) | $1-8 (B2B: $5-20) | $1,500/mo |
| **Google Display** | Awareness, retargeting | Browsing behavior, interests | $0.30-1.50 | $1,000/mo |
| **Google Performance Max** | Multi-format automation | Mixed signals, Google's ML | Varies | $2,000/mo |
| **Meta (FB/IG)** | Demand generation, B2C, visual products | Interests, behaviors, lookalikes | $0.50-3.00 | $1,000/mo |
| **LinkedIn** | B2B, decision-maker targeting | Job title, company, industry, seniority | $5-15 | $2,000/mo |
| **Twitter/X** | Tech audiences, thought leadership | Followers, interests, keywords | $0.50-3.00 | $500/mo |
| **TikTok** | 18-34 demographics, brand awareness | Interests, behaviors, creator affinity | $0.30-1.50 | $1,000/mo |
| **Reddit** | Niche communities, tech/gaming | Subreddit targeting | $0.50-2.00 | $500/mo |

### Platform Selection Decision Tree

```
Is the audience actively searching for your solution?
├── Yes → Google Search Ads
└── No → Do you know their job title or company?
    ├── Yes → LinkedIn Ads (B2B) or Meta Ads (B2C)
    └── No → Is your product visual or lifestyle?
        ├── Yes → Meta Ads (Instagram) or TikTok
        └── No → Is your audience technical?
            ├── Yes → Reddit Ads or Twitter/X
            └── No → Meta Ads (Facebook) or Google Display
```

## Campaign Structure Framework

### Account Hierarchy

```
Account
├── Campaign 1: [Objective] - [Product/Offer]
│   ├── Ad Group/Set 1: [Audience Segment A]
│   │   ├── Ad 1: [Creative Variant 1]
│   │   ├── Ad 2: [Creative Variant 2]
│   │   └── Ad 3: [Creative Variant 3]
│   └── Ad Group/Set 2: [Audience Segment B]
│       ├── Ad 1: [Creative Variant 1]
│       └── Ad 2: [Creative Variant 2]
└── Campaign 2: [Objective] - [Product/Offer]
```

### Naming Conventions

```
[Platform]_[Objective]_[Audience]_[Offer]_[Date]

Examples:
GOOG_Search_Brand_FreeTrial_2026Q1
META_Conv_Lookalike-Customers_Demo_Mar26
LI_LeadGen_CMOs-SaaS-500_Whitepaper_2026Q1
TIKTOK_Aware_18-34-Tech_BrandVideo_Mar26
```

### Campaign Types by Objective

| Objective | Google | Meta | LinkedIn |
|-----------|--------|------|----------|
| Awareness | Display, YouTube, PMax | Reach, Video Views | Brand Awareness |
| Consideration | Search, Display | Traffic, Engagement | Website Visits |
| Conversion | Search, PMax | Conversions, Leads | Lead Gen Forms |
| Retargeting | Display, Search (RLSA) | Custom Audiences | Matched Audiences |

## Audience Targeting by Platform

### Google Ads Targeting

| Targeting Type | Use When | How |
|---------------|----------|-----|
| Keyword targeting | Capturing search intent | Exact, phrase, and broad match keywords |
| Audience targeting | Layering intent signals | In-market, affinity, custom intent |
| RLSA | Retargeting in search | Website visitor lists on search campaigns |
| Customer Match | Targeting known contacts | Upload email lists for matched targeting |
| Optimized targeting / audience signals | Expanding from known customers | Similar audiences were retired in Aug 2023. Use optimized targeting (Display, Demand Gen), audience signals (Performance Max), or Lookalike segments seeded from Customer Match / site visitors (Demand Gen, Video) |

**Keyword match type strategy:**
- **Exact match** [keyword]: Highest intent, lowest volume, highest CPC
- **Phrase match** "keyword": Medium intent, medium volume
- **Broad match** keyword: Lowest intent, highest volume, lowest CPC (use with smart bidding)

### Meta Ads Targeting

| Targeting Type | Use When | How |
|---------------|----------|-----|
| Interest targeting | Cold prospecting | Layer 2-3 related interests |
| Lookalike audiences | Expanding from customers | 1-3% lookalike from best customers (by LTV); in Advantage+ audience, lookalikes act as suggestions, not hard limits |
| Custom audiences | Retargeting | Website visitors, email lists, video viewers |
| Broad targeting / Advantage+ audience | Trusting Meta's ML | Only audience controls (location, minimum age, language, custom audience exclusions) are hard limits; everything else is a suggestion |
| Detailed targeting | Narrow audience needed | Combine demographics + interests + behaviors |

**Lookalike best practices:**
- Seed with best customers (by LTV), not all customers
- Start with 1% lookalike (most similar), expand to 3-5% once proven
- Create separate lookalikes from different seeds (customers, trial users, email subscribers)

### LinkedIn Ads Targeting

| Targeting Type | Use When | How |
|---------------|----------|-----|
| Job title | Targeting decision-makers | Specific titles (CMO, VP Marketing, Head of Growth) |
| Job function | Broader role targeting | Marketing, Engineering, Finance |
| Company size | Enterprise vs. SMB | Employee count ranges |
| Industry | Vertical-specific campaigns | LinkedIn's industry categories |
| Seniority | C-suite vs. individual contributor | Manager, Director, VP, CXO |
| Skills | Technical targeting | Listed skills on profiles |
| Company list | ABM targeting | Upload target account lists |

**LinkedIn targeting rules:**
- Minimum audience size: 50,000 for awareness, 20,000 for conversion
- Layer 2-3 targeting dimensions maximum (more layers = too narrow)
- Exclude competitors, agencies, and job seekers if not relevant

## Automated Campaign Types

Both Google and Meta now default new campaigns toward AI-driven, goal-based formats. Treat them as a trade: you give up placement, query, and audience control in exchange for reach and machine optimization. Feed them good inputs and set guardrails. (As of September 2026 — these products change frequently; check each platform's help center before launch.)

| Campaign type | Platform | What it does | What you give up |
|---------------|----------|--------------|------------------|
| **Advantage+ sales / app / leads campaigns** | Meta | End-to-end automation of audience, placements, budget, and creative combinations for the sales, app promotion, and leads objectives | Detailed targeting becomes suggestions; placement and budget split handled by Meta |
| **Advantage+ audience** | Meta | Uses your audience inputs as suggestions and expands beyond them when likely to improve results | Interests/lookalikes are no longer limits — only location, minimum age, language, and custom audience exclusions are hard controls |
| **Performance Max** | Google | One goal-based campaign across Search, Shopping, YouTube, Display, Discover, Gmail, and Maps | Channel mix and most placement choice; audience signals guide learning but are not targeting |
| **AI Max for Search** (2025) | Google | Optimization layer on a Search campaign: search term matching beyond your keywords (broad match + keywordless), text customization, final URL expansion | Exact query control; generated headlines/descriptions; landing-page choice (if URL expansion is on) |
| **Demand Gen** | Google | Visual/video campaigns on YouTube (incl. Shorts), Discover, Gmail, and Display with Lookalike segments and optimized targeting | Fine placement control; lookalike reach can extend past seed similarity |

**Ads in AI Overviews and AI Mode (Google):** there is no separate campaign type and no direct placement targeting. Text and Shopping ads from Search (with broad match or AI Max), Shopping, and Performance Max campaigns are eligible automatically; you cannot opt out, and Google Ads does not segment AI Overview ad reporting. Ads *within* AI Overviews are limited to English in a subset of countries (incl. the US), while ads above/below AI Overviews run in all AI Overview markets. ([About ads and AI Overviews](https://support.google.com/google-ads/answer/16297775))

**When to use automated campaigns:**
- Conversion tracking is verified and the account has steady conversion volume (automation learns from your conversion data)
- You can supply creative volume (multiple images, videos, headlines per asset group / ad set)
- You have a tested manual baseline to compare against — run as an experiment where the platform supports it (e.g., AI Max experiments)

**How to feed them:**
- **Conversion quality** — optimize for the event that correlates with revenue (qualified lead, purchase, value), not cheap proxies (page views, form starts). Pass values and import offline conversions / CAPI events so the model learns from real outcomes.
- **Creative volume and variety** — supply all asset types; refresh fatigued assets rather than restarting campaigns.
- **Audience signals** — Customer Match lists, converters, and site-visitor lists as signals (Google) or suggestions (Meta).

**Guardrails:**

| Guardrail | Google | Meta |
|-----------|--------|------|
| Brand traffic | Brand exclusions (PMax, Search/AI Max); brand inclusions in AI Max | Exclude existing-customer custom audiences |
| Query control | Account- and campaign-level negative keywords (PMax negatives apply to Search/Shopping inventory) | n/a |
| Landing pages | Turn off final URL expansion or use URL exclusions / URL inclusions | Set destination per ad |
| Audience limits | Location and language settings | Audience controls: location, minimum age, language, custom audience exclusions |
| Reporting | PMax channel performance and search terms reports; AI Max search terms reporting | Breakdowns by placement/age/gender |

Sources: [About Performance Max](https://support.google.com/google-ads/answer/10724817), [About AI Max for Search](https://support.google.com/google-ads/answer/15910366), [How AI Max works](https://support.google.com/google-ads/answer/15910187), [Brand exclusions](https://support.google.com/google-ads/answer/14505308), [Demand Gen Lookalike segments](https://support.google.com/google-ads/answer/13541369), [Meta Advantage+](https://www.facebook.com/business/ads/meta-advantage-plus), [Advantage+ audience](https://www.facebook.com/business/help/273363992030035).

## Budget Allocation Strategy

### Budget by Campaign Phase

**Phase 1: Testing (Weeks 1-4)**

| Allocation | Purpose |
|-----------|---------|
| 40% | Proven/safe campaigns (brand search, retargeting) |
| 40% | Testing new audiences and creative |
| 20% | Experimental channels or formats |

**Phase 2: Optimization (Weeks 5-8)**

| Allocation | Purpose |
|-----------|---------|
| 60% | Winning combinations from testing |
| 25% | Iterating on promising but unproven |
| 15% | New tests |

**Phase 3: Scaling (Weeks 9+)**

| Allocation | Purpose |
|-----------|---------|
| 70% | Proven performers |
| 20% | Expansion (new audiences, lookalikes, broader targeting) |
| 10% | Ongoing testing |

### Budget Scaling Rules

- Increase budget by 20-30% at a time, never more
- Wait 3-5 days between increases for algorithm learning
- Monitor CPA for 48 hours after increase — if CPA spikes, hold
- Never double a budget overnight (disrupts algorithm learning)
- If CPA increases > 30% after scaling, revert and investigate

### Budget Minimums by Platform

| Platform | Minimum Viable Monthly Budget | Optimal Monthly Budget |
|----------|------------------------------|----------------------|
| Google Search | $1,500 | $5,000+ |
| Google Display | $1,000 | $3,000+ |
| Meta Ads | $1,000 | $3,000+ |
| LinkedIn Ads | $2,000 | $5,000+ |
| TikTok Ads | $1,000 | $3,000+ |
| Reddit Ads | $500 | $2,000+ |

## Bid Strategy Progression

### Strategy Ladder

| Stage | Strategy | When to Use | Requirements |
|-------|----------|-------------|-------------|
| 1 | Manual CPC | Starting out, need control | None |
| 2 | Max Clicks | Building traffic data | Budget cap set |
| 3 | Target CPA | Optimizing for conversions | 30+ conversions/month |
| 4 | Target ROAS | Optimizing for revenue | 50+ conversions/month + revenue data |
| 5 | Value-based | Maximizing revenue | Conversion value tracking, 100+ conversions/month |

### Bid Strategy Rules

- Start with Manual CPC or Max Clicks until you have conversion data
- Switch to automated bidding after 30+ conversions in 30 days
- Set CPA targets 10-20% above your actual target (give the algorithm room)
- Never change bid strategy and creative at the same time
- Allow 14 days of learning phase after switching strategies

## Retargeting Playbook

### Funnel-Based Retargeting

| Funnel Stage | Audience | Message | Window | Frequency |
|-------------|----------|---------|--------|-----------|
| Top | Blog readers, video viewers | Educational, social proof | 30-90 days | 1-2x/week |
| Middle | Pricing/feature page visitors | Case studies, demos, comparisons | 7-30 days | 3-5x/week |
| Bottom | Cart/trial abandoners | Urgency, objection handling, offer | 1-7 days | Daily OK |

### Retargeting Audience Setup

| Audience | Source | Platform | Priority |
|----------|--------|----------|----------|
| All website visitors (30 days) | Pixel | All platforms | Medium |
| Pricing page visitors (14 days) | Pixel | All platforms | High |
| Cart/trial abandoners (7 days) | Pixel + Events | All platforms | Highest |
| Email subscribers (non-customers) | Email list | Meta, LinkedIn | Medium |
| Video viewers (50%+ watched) | Platform event | Meta, YouTube | Medium |
| Blog readers (engaged, 60s+) | Pixel + Events | All platforms | Low-Medium |

### Exclusions (Critical)

Always exclude:
- Existing paying customers (unless running upsell campaigns)
- Recent converters (7-14 day exclusion window)
- Bounced visitors (under 10 seconds on site)
- Irrelevant page visitors (careers, support, legal)
- Competitor employees (LinkedIn)

## Performance Optimization

### Optimization Decision Tree

```
Is CPA above target?
├── CTR is low (< 1% search, < 0.5% social)
│   ├── Creative fatigue? → Refresh creative
│   ├── Audience mismatch? → Refine targeting
│   └── Ad relevance low? → Improve message match
├── CTR is good, conversion rate low
│   ├── Landing page issue? → Audit page (speed, copy, CTA)
│   ├── Offer mismatch? → Align ad promise with page offer
│   └── Audience too broad? → Narrow targeting
└── CTR and CVR are good, CPA still high
    ├── CPM too high? → Try different placements/platforms
    ├── Competition driving up bids? → Adjust bid strategy
    └── Attribution issue? → Check conversion tracking
```

### Key Metrics by Objective

| Objective | Primary Metrics | Benchmarks (B2B SaaS) |
|-----------|----------------|----------------------|
| Awareness | CPM, Reach, Video View Rate | CPM: $5-15, VVR: 15-25% |
| Consideration | CTR, CPC, Time on Site | CTR: 1-3%, CPC: $2-8 |
| Conversion | CPA, ROAS, Conversion Rate | CPA: $50-200, CR: 2-5% |
| Retargeting | CPA, ROAS, Frequency | CPA: 30-50% lower than prospecting |

### Creative Fatigue Detection

| Signal | Threshold | Action |
|--------|-----------|--------|
| CTR declining week over week | 20%+ decline over 2 weeks | Refresh creative |
| Frequency above threshold | > 3 (display), > 5 (retargeting) | Expand audience or refresh |
| CPA increasing with stable CTR | 15%+ increase over 2 weeks | Test new creative angles |
| Engagement rate dropping | 30%+ decline | Full creative overhaul |

### Weekly Optimization Routine

| Task | Time | What to Check |
|------|------|---------------|
| Budget pacing | 5 min | Spend vs. plan, daily/weekly trends |
| CPA/ROAS check | 10 min | Performance vs. targets, by campaign |
| Top/bottom performers | 10 min | Pause worst, scale best |
| Audience analysis | 10 min | Which segments are converting? |
| Creative performance | 10 min | CTR by creative, fatigue signals |
| Frequency check | 5 min | Any audiences over-exposed? |
| Landing page CVR | 5 min | Post-click conversion rate |
| Competitor check | 5 min | New competitors in auction? |

## Attribution and Measurement

### Attribution Reality Check

| What Platforms Report | Reality |
|---------------------|---------|
| "This campaign drove 100 conversions" | Platform attribution is inflated by 20-50% |
| "ROAS is 5x" | Likely includes assisted conversions that would have converted anyway |
| Last-click attribution | Ignores all touchpoints before the final click |
| View-through conversions | Often just people who would have converted regardless |

**Meta attribution windows (as of September 2026):** Meta stopped returning the 7-day view and 28-day view windows on January 12, 2026. The remaining windows are 1-day click, 7-day click, 28-day click (Insights API), 1-day engaged view, and 1-day view ([Meta for Developers, Oct 2025](https://developers.facebook.com/blog/post/2025/10/16/ads-insights-api-metric-availability-updates/)). Historical reports that used 7- or 28-day view will not match current numbers — note the break in any trend line.

### Practical Attribution Approach

1. **Use UTM parameters consistently** — Tag every campaign, ad, and link
2. **Track in GA4 as source of truth** — Compare platform data to GA4
3. **Calculate blended CAC** — Total marketing spend / Total new customers
4. **Use incrementality testing** — Hold-out tests to measure true lift
5. **Compare platform data vs. CRM data** — The gap is your attribution inflation

### UTM Standards

```
utm_source: google | meta | linkedin | twitter | tiktok | reddit
utm_medium: cpc | paid-social | display | video | sponsored
utm_campaign: [campaign-name-lowercase-hyphenated]
utm_content: [ad-variant-identifier]
utm_term: [keyword] (search only)
```

