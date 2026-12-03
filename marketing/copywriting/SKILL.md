---
name: copywriting
description: >
  Write and audit conversion copy for homepages, landing, pricing and feature pages: headlines, CTAs, objections, plus a review miner that turns customer reviews into a message map. Use when writing page copy or mining reviews.
license: MIT
metadata:
  version: 1.1.0
  author: borghei
  category: marketing
  domain: copywriting
  updated: 2026-12-03
  tags:
    - copywriting
    - landing-pages
    - headlines
    - cta
    - conversion
    - voice-of-customer
    - review-mining
---
# Copywriting

## What you get

Paste your page HTML; get each weak line quoted with a rewrite built from your own product words.

**Before** (`assets/flawed_page.html`):

```html
<h2>Welcome to Ledgerline</h2>
<p>We provide innovative solutions for modern finance teams that want to reconcile Stripe payouts.</p>
<a class="btn" href="/info">Learn more</a>
```

**After running `page_copy_auditor.py`** (exit 1):

```
FIX 7 issues
Read assets/flawed_page.html: 82 words, 10 sentences, 0 H1, 2 CTA(s); product phrase: 'Stripe payouts', offer: trial

1. [high] headline-missing (line 6)
   Quote: "Welcome to Ledgerline"
   Fix:   <h1>Reconcile Stripe payouts [in N minutes / without the pain you remove]</h1>
2. [high] cta-vague (line 9)
   Quote: "Learn more"
   Fix:   'See how Ledgerline handles Stripe payouts'
4. [medium] buzzwords+company-first (line 7)
   Quote: "We provide innovative solutions for modern finance teams that want to reconcile Stripe payouts."
   Fix:   'For modern finance teams that want to reconcile Stripe payouts.'
```

Apply the rewrites and `assets/sample_page.html` prints `PASS` (112 words, 1 H1, risk reversal found).

**Quick start** (from this skill folder):

```bash
python3 scripts/page_copy_auditor.py assets/flawed_page.html
python3 scripts/cta_optimizer.py --file assets/flawed_ctas.txt --product "invoice tool"
python3 scripts/headline_scorer.py --file assets/flawed_headlines.txt
python3 scripts/review_miner.py assets/sample_reviews.csv --brand ledgerline
```

For the whole job end to end, use the `cs-content-strategist` agent (installed with the plugin, or `npx @borghei/claude-skills add-agent cs-content-strategist`).

---

Conversion-focused marketing copy that is clear, compelling, and drives action across every page type.

---

## Table of Contents

- [Keywords](#keywords)
- [Quick Start](#quick-start)
- [Core Principles](#core-principles)
- [Frameworks, Page Structures and Headline Formulas](#frameworks-page-structures-and-headline-formulas)
- [CTA Framework](#cta-framework)
- [Objection Handling in Copy](#objection-handling-in-copy)
- [Voice and Tone Calibration](#voice-and-tone-calibration)
- [Mine Reviews for Customer Language](#mine-reviews-for-customer-language)
- [Best Practices](#best-practices)
- [Integration Points](#integration-points)
- [Python Tools](#python-tools)

---

## Keywords

copywriting, marketing copy, conversion copy, headline writing, CTA copy, landing page copy, homepage copy, pricing page copy, feature page copy, persuasive writing, value proposition, benefit-driven copy, sales copy, page copy, web copy, product copy, SaaS copy, PAS framework, AIDA framework, BAB framework, objection handling

---

## When to Use

- **A page needs copy** (homepage, landing, pricing, feature) with a headline, CTA and objection plan
- **Existing copy underperforms** and needs each weak line quoted with a rewrite
- **You have customer reviews** (G2, app store, Amazon exports) and want the pains, outcomes and objections in the customers' own words
- **A headline or button label** needs a quick pass before it ships

## Clarify First

Before writing the copy, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Page type:** homepage, landing, pricing, feature, or product page (selects the page structure template).
- **Desired action / CTA goal:** the single action the page drives (write the CTA first; everything leads to it).
- **Target audience & awareness level:** who they are and what they know (selects the framework PAS/AIDA/BAB and CTA friction).
- **Core value prop / differentiator:** the one benefit to lead with (drives the headline and hero).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

### Write Page Copy

1. Define the page purpose, target audience, and desired action
2. Select the appropriate page structure template
3. Write the headline using a formula from the library (generate 5 options)
4. Write each section following the structure framework
5. Add social proof, objection handling, and CTA
6. Review against the quality checklist

### Improve Existing Copy

1. Identify the page goal and target audience
2. Audit headline for specificity and benefit clarity
3. Check every feature for a corresponding benefit ("which means...")
4. Verify social proof is specific and attributed
5. Evaluate CTA for action orientation and friction level
6. Test: Would a first-time visitor understand the value in 5 seconds?

---

## Core Principles [PROVEN]

### 1. Clarity Over Cleverness

If you have to choose between clear and creative, choose clear. A confused reader does not convert.

### 2. Benefits Over Features

Features describe what it does. Benefits describe what it means for the customer.

| Feature | Benefit |
|---------|---------|
| "Real-time analytics dashboard" | "See exactly what's working right now — no waiting for reports" |
| "AI-powered recommendations" | "Get suggestions that actually match your data, not generic advice" |
| "99.99% uptime SLA" | "Your customers never see a down page" |
| "SOC 2 Type II certified" | "Pass your enterprise security review without the 6-month scramble" |

### 3. Specificity Over Vagueness

- Vague: "Save time on your workflow"
- Specific: "Cut your weekly reporting from 4 hours to 15 minutes"
- Vague: "Trusted by thousands"
- Specific: "Used by 2,847 teams including Stripe, Notion, and Linear"

### 4. Customer Language Over Company Language

Mirror the words your customers use. Pull language from reviews, support tickets, sales calls, and interviews.

### 5. One Idea Per Section

Each section advances one argument. Build a logical flow down the page: problem > solution > proof > action.

### 6. Honest Over Sensational

Never fabricate statistics, testimonials, or claims. Exaggeration erodes trust. Specificity and honesty convert better than hype.

---

## Frameworks, Page Structures and Headline Formulas

PAS, AIDA, BAB, 4 Ps and QUEST; homepage, landing, pricing and feature page structures; and the outcome-first, problem-first, category, proof and question headline formulas live in [references/frameworks-and-headlines.md](references/frameworks-and-headlines.md). Load it when drafting a page from scratch.

---

## CTA Framework

### CTA Formula

```
[Action Verb] + [What They Get] + [Qualifier if needed]
```

### CTA Strength Spectrum

| Weak (avoid) | Moderate | Strong (use) |
|-------------|----------|-------------|
| Submit | Sign Up | Start My Free Trial |
| Click Here | Get Started | Get the Complete Checklist |
| Learn More | Try Free | See [Product] in Action |
| Contact Us | Book a Demo | Create My First [Thing] |
| Send | Download | Get My Free Analysis |

### CTA Friction Calibration

Match CTA friction to visitor readiness:

| Visitor State | CTA Friction Level | Examples |
|-------------|-------------------|---------|
| Cold (first visit) | Very low | "See how it works," "Watch 2-min demo" |
| Warm (return visit) | Low | "Start free trial," "Try it free" |
| Hot (pricing page) | Medium | "Start my plan," "Get started today" |
| Returning (abandoned) | Low + urgency | "Pick up where you left off" |

### Supporting CTA Copy

Below the CTA button, reduce friction:
- "No credit card required"
- "Free for 14 days, cancel anytime"
- "Takes 2 minutes to set up"
- "Join 2,847 teams already using [Product]"

---

## Objection Handling in Copy

### Common Objections and Copy Responses

| Objection | Where to Address | Copy Approach |
|-----------|-----------------|---------------|
| "Too expensive" | Pricing page, FAQ | ROI framing: "Saves X hours/week at $Y/hour = $Z saved" |
| "Not sure it works" | Social proof sections | Named testimonials with specific metrics |
| "Too complex to set up" | How it works section | "3 steps, 10 minutes, no code required" |
| "What if I don't like it?" | Near CTA | Guarantee: "30-day money-back, no questions asked" |
| "I need to check with my team" | Near CTA | "Share a free trial with your team" |
| "Is it secure?" | Trust section or footer | Certifications: "SOC 2, GDPR, ISO 27001" |
| "Will it integrate?" | Feature or FAQ section | "Connects with 200+ tools including [key ones]" |

### Risk Reversal Techniques

Position risk reversals near CTAs:
- Money-back guarantee with specific timeframe
- Free trial (no credit card)
- "Cancel anytime" commitment
- Success guarantee ("If you don't see X result in Y days...")
- "Keep the content/data even if you cancel"

---

## Voice and Tone Calibration

### Formality Spectrum

| Level | When | Example |
|-------|------|---------|
| Casual | Consumer, community, social | "Let's make your reporting suck less." |
| Conversational | SaaS, mid-market, blog | "Your weekly reports shouldn't take 4 hours." |
| Professional | B2B, enterprise, sales | "Reduce reporting overhead by 80% with automated dashboards." |
| Formal | Legal, healthcare, finance | "Our platform ensures compliance with regulatory reporting requirements." |

### Personality Calibration

| Bold | Understated |
|------|------------|
| "We built the fastest analytics platform. Period." | "Our analytics platform is designed for speed." |
| Strong opinions, definitive statements | Measured claims, qualified statements |
| Best for: Startups, challenger brands | Best for: Enterprise, regulated industries |

### Consistency Rules

- Headlines can be bolder than body copy
- Body copy should be clearer than clever
- CTAs should be action-oriented regardless of formality
- Maintain the same personality throughout the entire page
- Adjust intensity, not identity, between sections

---

## Mine Reviews for Customer Language

Principle 4 says to mirror your customers' words. `scripts/review_miner.py` does the digging: give it a reviews CSV (G2, app store or Amazon export, columns `source, rating, date, text`) and it builds a message map from what customers actually wrote.

```bash
python3 scripts/review_miner.py reviews.csv --brand "YourProduct"
```

Real output on `assets/sample_reviews.csv` (40 fictional reviews, excerpt, exit 0):

```
PASS
Read assets/sample_reviews.csv: 40 reviews (0 duplicate dropped, 0 empty row skipped); sources: G2 19, App Store 11, Amazon 10; 2026-01-08 to 2026-10-22 (40 dated)
Bands: positive 24, mixed 8, negative 8, unrated 0

Objections (what gives them pause)
  - price: 9 of 40 reviews [mixed 5, negative 4] (recurring)
      "Overpriced and the interface is overwhelming." (G2, 2/5, 2026-10-22, line 41)
      "Took us weeks and the price is not worth it." (Amazon, 1/5, 2026-09-28, line 40)
...
Phrases worth reusing (in 3+ reviews; verbatim customer wording)
  - "month-end close": 8 reviews [positive 8]
      e.g. "Saves hours at month-end close." (G2, 5/5, 2026-08-18, line 21)
```

What the map holds, each entry with a count of distinct reviews, a split by rating band (positive 4-5, mixed 3, negative 1-2) and quoted evidence with source, rating, date and file line:

- **Pains**: how customers describe the problem before and around your product.
- **Desired outcomes**: what they say they got (mined from positive, mixed and unrated reviews only).
- **Objections**: what gives them pause, mostly from mixed and negative reviews.
- **Phrases worth reusing**: wording that repeats across reviews, verbatim.

**Thin data is flagged, not hidden.** Under 30 reviews (`--min-reviews`), a rating band with fewer than 5 reviews, over 20% missing ratings, mostly one-line reviews or heavy duplication each produce a finding with the quote, the rule (internal heuristic) and a fix, and the verdict becomes `FIX n issues` (exit 1). The map still prints, but a theme in fewer than 3 reviews (`--min-theme`) is labelled "anecdote". Missing ratings are shown as "unrated", never as 0 stars. See `assets/flawed_reviews.csv` for the flagged case.

### Workflow: voice-of-customer copy [RECOMMENDED]

1. Export reviews (use the long-form fields: G2 "like best" / "dislike", Amazon body, store review text) from one or two sources and run the miner. Fix any data finding first.
2. Read the quoted evidence, not just the labels: matching is keyword-based (internal heuristic) and a label can be wrong.
3. Turn each recurring pain into the hero's problem line, each outcome into a headline candidate (then run `headline_scorer.py`), each objection into an FAQ answer or a line beside the CTA (then run `page_copy_auditor.py`).
4. Verify every claim against your product before it goes on the page: a customer saying "saves hours" is a lead for a number you measure, not a number to print.

Match the audience: reviews come from people who already bought. Pains and outcomes in 5-star reviews describe converted customers; the objections that stopped non-buyers are only partly visible. Use sales calls and lost-deal notes to fill that gap.

## Best Practices

1. **Write the CTA first** — Know what action you want before writing anything else. Every sentence leads to that action.

2. **Lead with "you," not "we"** — Count how many sentences start with "We" or your brand name. Rewrite to lead with the customer.

3. **Cut 30% on the second pass** — First drafts are always too long. The second pass should cut ruthlessly.

4. **Show, don't tell** — "Fast" means nothing. "Page loads in 200ms" means something. Replace every adjective with evidence.

5. **One argument per scroll** — Each scroll depth should advance exactly one argument. Problem, then solution, then proof, then action.

6. **Match headline to traffic source** — A landing page headline must mirror the ad, email, or link that brought the visitor. Mismatched expectations cause bounce.

7. **Social proof near CTAs** — Place testimonials and trust signals near every CTA. Proof reduces friction at the moment of decision.

8. **Provide alternatives, not just options** — "Start free trial" + "Book a demo" + "See pricing" gives three paths for three readiness levels.

9. **Read it aloud** — If it sounds like a brochure, rewrite it. If it sounds like a person explaining the product to a friend, it is close.

10. **Test headlines relentlessly** — The headline is the highest-leverage element on any page. A/B test the top 2-3 options.

---

## Integration Points

- **Copy Editing** — Use after drafting to systematically polish through the seven sweeps (clarity, voice, so what, prove it, specificity, emotion, risk).
- **Content Strategy** — Use for deciding what pages to create. Copywriting handles the writing.
- **Landing Page Generator** — Use for generating the code/design. Copywriting handles the words.
- **Marketing Psychology** — Use psychological principles (anchoring, social proof, loss aversion) to strengthen copy.
- **Brand Guidelines** — Reference brand voice and visual standards for consistency.
- **Ad Creative** — Use for platform-specific ad copy. Copywriting handles page-level copy.
- **Content Humanizer** — Use if AI-drafted copy sounds robotic and needs voice injection.

---

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|-------------|-----|
| Page not converting despite traffic | Headline-to-traffic mismatch or weak CTA | Verify headline matches the ad/email source. Run `headline_scorer.py`. |
| Visitors bounce without scrolling | Hero section fails the 5-second test | Rewrite headline: benefit + specificity. Remove jargon. |
| High scroll depth but no clicks | CTA is weak, buried, or too many options | Run `cta_optimizer.py`. Place CTA above fold and after every major section. |
| Copy sounds like a brochure | Too company-focused, not customer-focused | Run `page_copy_auditor.py`. Ensure you/your outnumbers we/our 2:1. |
| Features listed without impact | Missing "which means..." bridges | Connect every feature to a business outcome the reader cares about. |
| Social proof feels generic | "Great product!" without specifics | Replace with named testimonials + specific metrics + outcomes. |
| Pricing page has high drop-off | No objection handling or risk reversal | Add FAQ, guarantees, and "no credit card required" near CTA. |

---

## Anti-Patterns

### Invented Proof
**Mistake:** A fabricated testimonial, customer count or "saves hours" claim you did not measure.
**Why it happens:** Proof converts, and an empty proof slot looks unfinished.
**Instead:** Quote real customers (with permission, or anonymously) and print only numbers you can show. A customer saying "saves hours" is a lead for a figure you measure.

### Writing From One Loud Review
**Mistake:** Building a headline on a theme that appears in one or two reviews.
**Why it happens:** A vivid quote feels like the voice of the customer.
**Instead:** Run `review_miner.py`; treat anything labelled "anecdote" or any `thin-data` finding as a lead to verify, not a message.

### Burying the Objection
**Mistake:** Leaving the pricing, setup or support doubts that reviews repeat out of the page, or hiding them in a footer.
**Why it happens:** Objections feel like bad news.
**Instead:** Answer them in an FAQ or beside the CTA, and fix real product gaps rather than writing around them.

### Vague Buttons and Company-First Copy
**Mistake:** "Learn more" under a sharp headline, and a hero where "we" outnumbers "you".
**Why it happens:** Both fit every page.
**Instead:** Run `cta_optimizer.py` and `page_copy_auditor.py`; a verb plus what the visitor gets, and you/your at least 2:1.

---

## Success Criteria

- Every headline passes the 5-second test: visitor understands value without scrolling
- You/your language outnumbers we/our by at least 2:1 across the page
- Every feature has a corresponding benefit with "which means..." bridge
- CTA appears 2-3 times on every page (hero, mid-page, footer)
- Risk reversal text appears near every CTA ("No credit card," "Cancel anytime")
- Specific numbers used instead of vague claims ("2,847 teams" not "thousands")
- A/B test running on headline at all times for top-traffic pages

---

## Scope & Limitations

**In Scope:** Voice-of-customer mining of a reviews CSV you export; marketing page copy for homepages, landing pages, pricing pages, feature pages, and product pages. Headline formulas, CTA frameworks, objection handling, voice calibration.

**Out of Scope:** Scraping or fetching reviews (you export them; nothing here touches the network), sentiment scoring by language model (matching is keyword based), review authenticity or disclosure checks (use ai-content-disclosure), ad copy (use ad-creative), email copy (use email-sequence), blog/content writing (use content-creator), page design/code (use landing-page-generator), copy editing (use copy-editing).

---

## Python Tools

Four stdlib-only tools plus a shared module (`scripts/copy_rules.py`; `review_miner.py` is self-contained). All read your copy, quote the line they judge, and rewrite it from your own words. Facts only you know (a number, a customer name) stay in `[brackets]`; nothing is invented. All take `--format text|json` (`--json` still works).

```bash
# Audit a whole page (HTML, markdown or text)
python3 scripts/page_copy_auditor.py assets/flawed_page.html
python3 scripts/page_copy_auditor.py page.md --product "payout matching" --offer trial --format json

# Judge CTA labels: as arguments, from a file, or read from a page
python3 scripts/cta_optimizer.py "Learn more" "Submit" --product "payout matching" --offer trial
python3 scripts/cta_optimizer.py --file assets/flawed_ctas.txt --product "payout matching"
python3 scripts/cta_optimizer.py --page assets/flawed_page.html

# Mine reviews for customer language (CSV: source, rating, date, text)
python3 scripts/review_miner.py assets/sample_reviews.csv --brand ledgerline
python3 scripts/review_miner.py reviews.csv --min-reviews 50 --format json

# Check headlines
python3 scripts/headline_scorer.py "We provide innovative solutions for finance teams" --product "payout matching"
python3 scripts/headline_scorer.py --file assets/flawed_headlines.txt --format json
```

What each checks:

- **`page_copy_auditor.py`**: H1 present and single; every button and CTA-like link (vague labels get a rewrite from the page's product phrase and offer); buzzword lines; company-first lines when we/our outnumbers you/your; sentences over 30 words (internal heuristic). Risk reversal ("Cancel anytime", "cancel any time", "No credit card needed", money-back, refund policy, free trial) and social proof (counts, ratings, attributed quotes) are read from the page in any casing and listed under "Already on the page". If they are missing the tool says so, but this never sets the exit code: the fix is your real terms or your real customer, or nothing.
- **`cta_optimizer.py`**: a label passes when it starts with an action verb and says what the visitor gets. "Learn more", "Submit", "Click here", "Get started" and non-words fail and get a rewrite such as "Start my free 14-day trial" or "See how Ledgerline handles Stripe payouts".
- **`review_miner.py`**: reads the reviews CSV (header aliases such as `review`, `stars`, `platform`, G2-style "like best" / "dislike" columns are accepted) and prints a message map of pains, outcomes, objections and repeated phrases with counts, band split and quotes. Thresholds (`--min-reviews`, `--min-theme`, `--min-phrase`) are configurable internal heuristics. Findings are about data quality: thin overall, thin band, missing ratings, mostly one-line reviews, duplicates.
- **`headline_scorer.py`**: no 0-100 score (a pattern score could not separate a headline from keyword soup). It reports failed checks: no outcome, buzzwords, We/Our opening, length outside 4-14 words (internal heuristic), non-words.

Real run (excerpt):

```
$ python3 scripts/page_copy_auditor.py assets/flawed_page.html
FIX 7 issues
Read assets/flawed_page.html: 82 words, 10 sentences, 0 H1, 2 CTA(s); product phrase: 'Stripe payouts', offer: trial
...
2. [high] cta-vague (line 9)
   Quote: "Learn more"
   Why:   vague label: it names an action but not what the visitor gets
   Fix:   'See how Ledgerline handles Stripe payouts'
...
Already on the page (no action)
  + risk reversal (cancel anytime): "CANCEL ANYTIME."
  + risk reversal (free trial): "Try it with a free 14-day trial."
```

### Exit codes

| Script | 0 | 1 | 2 |
|---|---|---|---|
| `page_copy_auditor.py` | no findings | missing/duplicate H1, no CTA, vague CTA, buzzword, company-first or run-on lines | missing, unreadable or binary file; under 10 words; mostly non-words |
| `cta_optimizer.py` | every label is specific | at least one weak label | no labels given, unreadable file, page without buttons |
| `review_miner.py` | enough reviews, no data finding | thin or lopsided data (map still printed) | missing, empty, binary or JSON file; no text column; no review text |
| `headline_scorer.py` | every headline passes | at least one fails a check | no headlines given or unreadable file |

### Samples

`assets/sample_*` exit 0, `assets/flawed_*` exit 1, `assets/malformed_*` exit 2 for each tool; `assets/contract.json` lists the runs.

---

## Files

- `scripts/page_copy_auditor.py`, `scripts/cta_optimizer.py`, `scripts/headline_scorer.py`, `scripts/review_miner.py`: the four tools
- `scripts/copy_rules.py`, `scripts/copy_data.py`, `scripts/copy_parse.py`: shared rules for the page tools; `scripts/review_lexicon.py`, `scripts/review_reader.py`, `scripts/review_mining.py`: the review miner's helpers
- `references/frameworks-and-headlines.md`: PAS, AIDA, BAB, page structures, headline formulas
- `assets/`: `sample_*`, `flawed_*`, `malformed_*` inputs for every tool and `contract.json`
