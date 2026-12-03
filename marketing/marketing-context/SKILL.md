---
name: marketing-context
description: >
  Create and maintain the foundational context doc (positioning, ICP,
  competitive landscape, brand voice, customer language) that other marketing
  skills read first. Use when setting up context, defining the ICP, or setting
  brand voice.
license: MIT
metadata:
  version: 1.0.0
  author: borghei
  category: marketing
  domain: strategy
  updated: 2026-03-09
  tags:
    - positioning
    - icp
    - brand-voice
    - competitive-landscape
    - marketing-context
---
# Marketing Context

The foundational context document that every marketing skill reads before starting. Captures positioning, ICP, competitive landscape, brand voice, and customer language in one place.

---

## Table of Contents

- [Keywords](#keywords)
- [Clarify First](#clarify-first)
- [Quick Start](#quick-start)
- [Core Workflows](#core-workflows)
- [Context Sections](#context-sections)
- [Customer Research Methodology](#customer-research-methodology)
- [Competitive Analysis Framework](#competitive-analysis-framework)
- [Switching Dynamics (JTBD Four Forces)](#switching-dynamics-jtbd-four-forces)
- [Context Maintenance](#context-maintenance)
- [Best Practices](#best-practices)
- [Integration Points](#integration-points)

---

## Keywords

marketing context, brand voice, target audience, ICP, ideal customer profile, positioning, customer insights, competitive analysis, market research, customer language, brand personality, buyer persona, product marketing, go-to-market, messaging framework, competitive landscape, objection handling, proof points, switching dynamics, value proposition

---

## Clarify First

What most shapes this skill's output is whether a context document already exists and how much of it can rest on real customer evidence rather than internal assumptions. Settle the inputs below before producing anything. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Existing document:** if one exists, the job is a targeted update that keeps the accurate sections. If not, it is a fresh build. Rewriting a document that is mostly right throws away verbatim customer language that is hard to collect again.
- **Source material:** a repository with a README, landing pages and docs supports the auto-draft path. Customer interviews, sales calls and reviews are what fill the customer language, objections and switching dynamics sections; without them those sections are guesses, and the document says so.
- **Product and audience scope:** one product for one segment gives a single ICP and persona set. Several products or segments change how many personas, anti-personas and competitor sets the document needs.
- **What it feeds next:** if the immediate need is ads or cold email, the ICP, pain points and customer language come first. If it is content or SEO, the keyword and competitive sections matter more. This decides which sections get depth when time is short.

If the user already has a context document, read it first (`context_completeness_checker.py` shows which sections are missing or thin) and ask only about the gaps. Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

---

## Quick Start

### Auto-Draft from Codebase

1. Study the repository: README, landing pages, marketing copy, about pages, docs
2. Draft a V1 context document based on what exists
3. Present the draft and ask: "What needs correcting? What is missing?"
4. Iterate through corrections until the document is accurate

### Guided Interview

1. Walk through each section conversationally, one at a time
2. Ask focused questions (not all at once)
3. Capture exact customer language, not polished summaries
4. Validate each section before moving to the next

### Update Existing Context

1. Read the current context document
2. Summarize what is captured
3. Ask which sections need updating
4. Make targeted updates while preserving accurate sections

---

## Core Workflows

### Workflow 1: Build Context from Scratch

**Step 1: Gather Product Foundation**

```markdown
## Product Overview
- One-line description: [What it is in one sentence]
- What it does: [2-3 sentences explaining the product]
- Product category: [The "shelf" — how customers search for you]
- Product type: [SaaS / Marketplace / E-commerce / Service / Platform]
- Business model: [Subscription / Freemium / Usage-based / One-time]
- Pricing: [Starting price / tier structure]
- Stage: [Pre-launch / Early / Growth / Scale / Mature]
```

**Step 2: Define Target Audience**

```markdown
## Target Audience
- Target company type: [Industry, size, stage, geography]
- Target decision-makers: [Roles, departments, seniority levels]
- Primary use case: [The main problem you solve]
- Jobs to be done (3-5):
  1. [Job]: [What they hire your product to do]
  2. [Job]: [What they hire your product to do]
  3. [Job]: [What they hire your product to do]
- Specific scenarios: [2-3 situations where they need you most]
```

**Step 3: Build Buyer Personas**

For each stakeholder involved in the buying decision:

```markdown
## Persona: [Role Name]
- Title: [Job title]
- Role in purchase: [User / Champion / Decision Maker / Financial Buyer / Technical Influencer]
- What they care about: [Their top 3 priorities]
- Their challenge: [Specific problem related to your product]
- Value you promise them: [What you deliver to this persona]
- Language they use: [Exact phrases they use to describe their problem]
- Where they research: [Channels, communities, publications they trust]
```

**Step 4: Document Problems and Pain Points**

```markdown
## Problems & Pain Points
- Core challenge: [What customers face before finding you]
- Why current solutions fail: [Specific shortcomings of alternatives]
- Cost of the problem:
  - Time cost: [Hours/week wasted]
  - Financial cost: [Money lost or spent inefficiently]
  - Opportunity cost: [What they cannot do while dealing with this]
- Emotional tension: [Stress, fear, frustration, doubt they experience]
```

**Step 5: Map Competitive Landscape**

```markdown
## Competitive Landscape

### Direct Competitors (same solution, same problem)
| Competitor | Positioning | Weakness for Our ICP |
|-----------|------------|---------------------|
| [Name] | [How they position] | [Where they fall short] |

### Secondary Competitors (different solution, same problem)
| Competitor | Their Approach | Why Ours is Better |
|-----------|---------------|-------------------|
| [Name] | [Their method] | [Our advantage] |

### Indirect Competitors (do nothing, spreadsheets, manual process)
| Alternative | Why Customers Use It | Why They Should Switch |
|------------|---------------------|---------------------|
| [Name] | [Inertia reason] | [Switching benefit] |
```

**Step 6: Define Differentiation**

```markdown
## Differentiation
- Key differentiators (3-5):
  1. [Capability]: [What we do that alternatives cannot]
  2. [Capability]: [What we do that alternatives cannot]
  3. [Capability]: [What we do that alternatives cannot]
- How we solve it differently: [Our unique approach or mechanism]
- Why that matters: [Benefit of our approach vs. alternatives]
- Why customers choose us: [Top 3 reasons from actual customer feedback]
```

**Step 7: Capture Objections and Anti-Personas**

```markdown
## Objections
| Objection | Frequency | Response |
|-----------|-----------|----------|
| "[Objection 1]" | Common | [How to address it] |
| "[Objection 2]" | Occasional | [How to address it] |
| "[Objection 3]" | Rare but important | [How to address it] |

## Anti-Personas (Who is NOT a Good Fit)
- [Type]: [Why they should not buy]
- [Type]: [Why they should not buy]
```

**Step 8: Document Customer Language**

```markdown
## Customer Language (Verbatim)
- How they describe the problem:
  - "[Exact quote from customer]"
  - "[Exact quote from customer]"
- How they describe our solution:
  - "[Exact quote from customer]"
  - "[Exact quote from customer]"
- Words TO use: [List of customer-approved terms]
- Words to AVOID: [Terms that confuse or alienate]
- Glossary: [Product-specific terms with definitions]
```

**Step 9: Establish Brand Voice**

```markdown
## Brand Voice
- Tone: [Professional / Casual / Playful / Authoritative]
- Communication style: [Direct / Conversational / Technical / Storytelling]
- Personality (3-5 adjectives): [e.g., Confident, Clear, Warm]
- Voice DOs: [What we always do in writing]
- Voice DON'Ts: [What we never do in writing]
- Example paragraph: [A paragraph that perfectly captures our voice]
```

**Step 10: Compile Proof Points**

```markdown
## Proof Points
- Key metrics: [Numbers we cite regularly]
- Notable customers: [Logos we have permission to use]
- Testimonial snippets:
  - "[Quote]" — [Name], [Title] at [Company]
  - "[Quote]" — [Name], [Title] at [Company]
- Awards and recognition: [Current, with year]
- Certifications: [Active compliance certifications]
```

**Step 11: Content and SEO Context**

```markdown
## Content & SEO Context
- Target keywords by cluster:
  - Cluster 1: [keyword 1], [keyword 2], [keyword 3]
  - Cluster 2: [keyword 1], [keyword 2], [keyword 3]
- Writing examples (best-performing pieces):
  - [URL 1]: [Why it works well]
  - [URL 2]: [Why it works well]
- Content tone: [Educational / Authoritative / Conversational]
- Preferred content length: [Short-form / Long-form / Mix]
```

**Step 12: Define Goals**

```markdown
## Goals
- Primary business goal: [What success looks like]
- Key conversion action: [What you want people to do]
- Current metrics: [Baseline numbers if available]
- Target metrics: [What you are working toward]
```

---

## Customer Research Methodology

### Research Sources Ranked by Quality

| Source | Quality | What You Get | Time Required |
|--------|---------|-------------|---------------|
| Customer interviews (6-10) | Highest | Deep understanding of language, pain, decision process | 6-10 hours |
| Sales call recordings | High | Pre-purchase questions, objections, language | 2-4 hours |
| Support ticket analysis | High | Post-purchase confusion, unmet expectations | 1-2 hours |
| Product reviews (yours + competitors) | High | Candid praise and complaints | 1-2 hours |
| Customer surveys | Medium-High | Quantitative validation of qualitative findings | 2-3 hours |
| Community forums | Medium | Questions, debates, misconceptions | 1-2 hours |
| Competitor content analysis | Medium | Positioning gaps, messaging angles | 2-3 hours |
| Social listening | Medium | Trending topics, sentiment, language | 1 hour |
| Analytics data | Medium | Behavioral patterns, not motivations | 1 hour |

### Interview Question Framework

**Opening (establish context):**
- "Walk me through how you handled [problem area] before using our product."
- "What was the moment you decided to look for a solution?"

**Problem exploration:**
- "What was the hardest part about [problem area]?"
- "What did you try before finding us?"
- "What did those alternatives get wrong?"

**Decision process:**
- "What made you choose us over the alternatives?"
- "What almost stopped you from signing up?"
- "Who else was involved in the decision?"

**Language capture:**
- "How would you explain what we do to a colleague?"
- "If you were recommending us, what would you say?"

**Outcome validation:**
- "What has changed since you started using us?"
- "Can you put a number on the impact?"

---

## Competitive Analysis Framework

### Three-Layer Analysis

**Layer 1: Positioning**
- How do they describe themselves? (Tagline, hero copy, meta description)
- What category do they claim? (The "shelf" they put themselves on)
- Who do they target? (ICP signals from their copy, pricing, case studies)

**Layer 2: Messaging**
- What benefits do they lead with?
- What proof points do they emphasize?
- What objections do they proactively address?
- What is conspicuously absent from their messaging?

**Layer 3: Execution**
- Content: What topics do they cover? What formats? What frequency?
- Channels: Where are they active? (SEO, social, paid, events)
- Social proof: Who are their reference customers?
- Pricing: How are they positioned on price?

### Competitive Positioning Map

```
                    Premium
                      |
         Enterprise   |   Innovator
         (Salesforce)  |   (Your positioning?)
                      |
    Simple ———————————+——————————— Complex
                      |
         Budget       |   Technical
         (Competitor B)|  (Competitor C)
                      |
                   Affordable
```

---

## Switching Dynamics (JTBD Four Forces)

Understanding why customers switch (or do not) is critical for messaging:

### The Four Forces

```
PUSH ————————————> <———————————— HABIT
(Frustration with        (Comfort with
 current solution)        current approach)

PULL ————————————> <———————————— ANXIETY
(Attraction to           (Fear about
 your product)            switching)
```

**Push (maximize in messaging):**
- What frustrations drive them away from the current solution?
- What is the breaking point that triggers the search?

**Pull (amplify in messaging):**
- What attracts them to your product specifically?
- What is the "aha moment" they imagine?

**Habit (address in messaging):**
- What keeps them stuck with the current approach?
- What switching costs (real and perceived) exist?

**Anxiety (reduce in messaging):**
- What worries them about switching?
- What could go wrong during the transition?
- How do you make switching feel safe?

---

## Context Maintenance

### Freshness Rules

| Section | Review Frequency | Staleness Signal |
|---------|-----------------|------------------|
| Product overview | When features change | New features not reflected |
| Target audience | Quarterly | Win/loss data shows new segments |
| Competitive landscape | Monthly | New competitors emerging, positioning shifts |
| Customer language | Quarterly | New patterns in sales calls and reviews |
| Proof points | Monthly | New case studies, metrics, logos available |
| Brand voice | Semi-annually | Brand evolution or rebranding |
| Goals | Quarterly | Business priorities shift |

### Update Triggers

Flag a context review when:
- A major product launch changes positioning
- Win rate shifts significantly (new objections emerging)
- A new competitor enters the market
- Customer language patterns change (new terminology)
- The ICP shifts (moving upmarket, new verticals)
- Proof points become outdated (old metrics, former customer logos)

---

## Best Practices

1. **Be specific, not polished** — "I wish I knew this before we migrated" is more useful than "Customers value our migration support." Capture exact words.

2. **Validate with real customers** — Every positioning claim should be traceable to customer feedback. If customers do not say it, it might not be true.

3. **Update incrementally** — Do not wait for a full overhaul. Update individual sections as new information becomes available.

4. **Include anti-personas** — Knowing who is NOT a good fit prevents wasted marketing spend on the wrong audience.

5. **Capture switching dynamics** — Understanding push/pull/habit/anxiety produces better messaging than listing features.

6. **Keep it usable** — A 50-page context document nobody reads is worse than a 5-page one everyone references. Be concise.

7. **Document customer language verbatim** — Do not paraphrase. The exact words customers use should appear in your copy.

8. **Link to proof** — Every claim should reference its source (customer interview, survey, case study, metric).

9. **Share across teams** — Marketing context should be accessible to sales, product, and customer success. Shared language improves alignment.

10. **Review quarterly minimum** — Set a calendar reminder. Stale context produces stale messaging.

---

## Integration Points

- **Copywriting** — Reads brand voice and customer language from this context for page copy.
- **Content Strategy** — Reads target keywords, personas, and competitive landscape for topic planning.
- **Ad Creative** — Reads ICP, value proposition, and proof points for ad messaging.
- **Cold Email** — Reads ICP, pain points, and customer language for outreach personalization.
- **Marketing Ops** — Routes marketing questions using context as the foundation.
- **Social Content** — Reads brand voice and audience details for platform-specific content.
- **Brand Guidelines** — Aligns brand voice and personality between context and visual standards.
- **Paid Ads** — Reads audience targeting details and value proposition for campaign setup.

---

## Troubleshooting

| Symptom | Likely Cause | Resolution |
|---------|-------------|------------|
| Marketing copy sounds generic across all channels | Context document missing customer language section with verbatim quotes | Conduct 6-10 customer interviews; capture exact phrases used to describe problem and solution |
| Sales and marketing using different messaging | Context document exists but not shared cross-functionally, or multiple conflicting versions | Consolidate into single source of truth; share with sales, product, and CS; version-control updates |
| ICP keeps expanding until it includes everyone | No anti-persona defined; pressure to broaden targeting | Document who is NOT a good fit and why; validate ICP against top 20% customers by LTV |
| Competitive positioning feels reactive | Landscape section only updated after losing deals, not proactively | Set monthly competitive review cadence; monitor competitor websites, pricing, and job postings |
| Context document becomes stale within 2 months | No update triggers or review schedule defined | Assign section owners; set quarterly review calendar; flag automatic updates on product launches or ICP shifts |
| New team members cannot find or understand the context | Document too long (50+ pages) or buried in wiki structure | Keep context under 10 pages; use templates with clear headers; include in onboarding checklist |

---

## Success Criteria

- `context_completeness_checker.py` prints PASS (all 12 sections present with minimum depth)
- Every positioning claim traceable to specific customer feedback or data source
- Customer language section contains 10+ verbatim quotes (not paraphrased summaries)
- Context document reviewed and updated at least quarterly, with change log
- 100% of marketing skills reference context before starting work
- ICP definition validated against actual customer data: A-fit customers have lowest churn and fastest close
- Anti-personas defined with clear exclusion criteria to prevent wasted marketing spend

---

## Scope & Limitations

**In Scope:** Product positioning documentation, ICP definition and validation, buyer persona creation, competitive analysis framework, customer language capture, brand voice establishment, proof point compilation, objection handling, switching dynamics (JTBD Four Forces), content and SEO context, context maintenance and freshness management.

**Out of Scope:** Brand visual identity (see brand-guidelines skill), marketing execution and campaign management (see marketing-ops skill), product strategy and roadmap (see product-team skills), market sizing and TAM analysis (see c-level-advisor skills).

**Limitations:** Marketing context is only as accurate as the inputs — garbage in, garbage out. Context derived solely from internal assumptions (without customer interviews) will have blind spots. Competitive analysis is point-in-time; markets shift and require continuous monitoring.

---

## Scripts

| Script | Purpose | Usage |
|--------|---------|-------|
| `scripts/context_completeness_checker.py` | Report missing, empty (placeholder-only) or thin sections of a context doc, with a starter block per gap | `python3 scripts/context_completeness_checker.py assets/flawed_context.md` |
| `scripts/icp_fit_scorer.py` | Check prospects against an ICP you supply: per-criterion match, miss or missing, with a fix | `python3 scripts/icp_fit_scorer.py assets/flawed_prospects.json --icp assets/sample_icp.json` |
| `scripts/competitive_landscape_mapper.py` | Feature gaps, unique features, price position and missing data across competitors | `python3 scripts/competitive_landscape_mapper.py assets/flawed_competitors.json` |

All three take `--format text|json` (`--json` still works) and exit `0` clean, `1` findings, `2` unusable input
(missing, empty or unreadable file, invalid JSON, wrong shape; one-line message on stderr, never a traceback).
`icp_fit_scorer.py` and `competitive_landscape_mapper.py` also accept `--demo`, which runs built-in sample data and
labels the output `DEMO DATA`.

- **Checker:** markdown sections are found by heading only (`## Brand Voice`); text under deeper subheadings counts
  toward its parent. Words inside `[bracketed placeholders]` are not content. Minimum word counts are an internal
  heuristic. JSON input uses one key per section (`brand_voice`, `proof_points`, ...). The 12 section names are listed
  in the script.
- **ICP scorer:** no built-in ICP; pass `--icp`. Criteria are `{"min","max","weight"}` ranges or `{"values","weight"}`
  lists, grouped by category (see `assets/sample_icp.json`). A missing prospect field is reported as `missing` and left
  out of the fit percentage; a prospect with under half of the ICP weight observable is `UNSCORED`, not graded.
  `--min-fit` (default 60) is a heuristic threshold.
- **Competitive mapper:** input needs `our_product` and `competitors` (see `assets/sample_competitors.json`). Features
  match as exact lowercase strings, so use the same wording for every player. `tier` is `direct`, `adjacent` or
  `status_quo`. Mixed currencies are flagged rather than compared.

### Example

```
$ python3 scripts/context_completeness_checker.py assets/flawed_context.md
Read assets/flawed_context.md: 0/12 sections substantive

  [THIN   ] product_overview (4/50 words)
  [THIN   ] target_audience (4/75 words)
  [MISSING] buyer_personas (0/100 words)
  ...
Findings (highest weight first):
- product_overview: heading "Product Overview" has 4 words, minimum 50 (internal heuristic)
  Fix: Add description, category, product type, business model, pricing using real customer or product facts. Starter:
       ## Product Overview
       - One-line description: <what it is>
...
FIX 12 sections
```
