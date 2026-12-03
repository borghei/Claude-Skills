# Fix Your Marketing Copy, Pages and Funnel: Marketing Skills

Give Claude a landing page, a cold email, a post or a campaign export and get the exact lines at fault
with a fix for each. 46 skills with stdlib Python tools that run offline on your own files; nothing is uploaded.

## Try it in 60 seconds

Three wins from the repo root, on the bundled flawed samples (a fourth follows):

```bash
# 1. Landing page: every weak CTA quoted with its position
python3 marketing/landing-page-generator/scripts/cta_analyzer.py marketing/landing-page-generator/assets/flawed_landing_page.html

# 2. Cold email: problems quoted, with a fix for each, before you hit send
python3 marketing/cold-email/scripts/deliverability_checker.py marketing/cold-email/assets/flawed_email.txt

# 3. Page copy: each weak line quoted with a rewrite from your own product words
python3 marketing/copywriting/scripts/page_copy_auditor.py marketing/copywriting/assets/flawed_page.html

# 4. Social profile: failed checks from your own 30-day numbers
python3 marketing/social-media-manager/scripts/social_audit_scorer.py marketing/social-media-manager/assets/flawed_audit.json
```

Swap in your own file. All four exit `1` here because the samples are flawed on purpose.

## Real output

Verbatim from the commands above, trimmed with `...`.

**1. Landing page CTAs** (`cta_analyzer.py`, exit 1):

```
  Score: 35/100 (F) | CTAs Found: 3
  Placement: Above-fold: 0 | Mid-page: 0 | Bottom: 3

  CTA Analysis:
    "Learn more" | vague | bottom (94.5%) | Score: 20
    "Explore" | vague | bottom (96.7%) | Score: 20
    "Click here" | vague | bottom (97.8%) | Score: 20

  Issues:
    ! No CTA above the fold. Primary CTA must be visible without scrolling.
    ! Vague CTA label: Learn more, Explore, Click here
```

**2. Cold email** (`deliverability_checker.py`, exit 1):

```
FIX 13 issue(s) (3 hard)
...
1. [hard] merge-tag: "Hi {{first_name}},"
   unrendered token {{first_name}}. rule: an unrendered token tells the reader this is a mail merge
   Fix: "Hi," (pass --first-name/--company to fill it)
...
```

**3. Page copy** (`page_copy_auditor.py`, exit 1):

```
FIX 7 issues
Read marketing/copywriting/assets/flawed_page.html: 82 words, 10 sentences, 0 H1, 2 CTA(s); product phrase: 'Stripe payouts', offer: trial

Findings
1. [high] headline-missing (line 6)
   Quote: "Welcome to Ledgerline"
   Why:   no H1 headline: the first thing a visitor reads is not marked as the headline
   Fix:   <h1>Reconcile Stripe payouts [in N minutes / without the pain you remove]</h1>
2. [high] cta-vague (line 9)
   Quote: "Learn more"
   Why:   vague label: it names an action but not what the visitor gets
   Fix:   'See how Ledgerline handles Stripe payouts'
```

**4. Social profile** (`social_audit_scorer.py`, exit 1):

```
FIX 12 issues  social audit (linkedin): 2 of 14 checks passed
Engagement rate: 1.2% (engagements ÷ impressions, reported average)
...
```

Fix the findings and the sound samples pass: `deliverability_checker.py` on `assets/sample_email.txt`
prints `PASS: no findings` and exits 0.

## Which skill do I need?

One command per skill, from the repo root. Replace `<file>` placeholders with your own file.

| My job | Skill | One command |
|---|---|---|
| A/B test: how long must it run | `ab-test-setup` | `python3 marketing/ab-test-setup/scripts/sample_size_calculator.py --baseline 0.04 --mde 0.2 --daily-traffic 1500` |
| Is my ad creative worn out | `ad-creative` | `python3 marketing/ad-creative/scripts/creative_fatigue_detector.py <campaign.json>` |
| Will an AI answer engine quote my page | `aeo` | `python3 marketing/aeo/scripts/aeo_content_auditor.py <article.md>` |
| Are my AI-generated assets labelled as required | `ai-content-disclosure` | `python3 marketing/ai-content-disclosure/scripts/disclosure_checker.py <manifest.json>` |
| Will this page surface in AI search | `ai-seo` | `python3 marketing/ai-seo/scripts/content_scorer.py <page.md>` |
| Are my GA4 events well-formed | `analytics-tracking` | `python3 marketing/analytics-tracking/scripts/event_schema_checker.py <events.json>` |
| Fix my app store listing | `app-store-optimization` | `python3 marketing/app-store-optimization/scripts/metadata_optimizer.py <listing.json>` |
| Is my brand consistent | `brand-guidelines` | `python3 marketing/brand-guidelines/scripts/brand_audit_scorer.py <audit.json>` |
| Where do I sit against rivals | `brand-strategist` | `python3 marketing/brand-strategist/scripts/positioning_map_generator.py <map.json>` |
| Which campaigns pay back | `campaign-analytics` | `python3 marketing/campaign-analytics/scripts/campaign_roi_calculator.py <campaigns.json>` |
| Is my case study backed by evidence | `case-study-writer` | `python3 marketing/case-study-writer/scripts/proof_checker.py <draft.md> --metrics <metrics.json> --notes <notes.md>` |
| Will this cold email land in the inbox | `cold-email` | `python3 marketing/cold-email/scripts/deliverability_checker.py <email.txt>` |
| Will my post survive the community's rules | `community-marketing` | `python3 marketing/community-marketing/scripts/draft_checker.py <draft.md> --rules <rules.txt>` |
| Does my brand voice hold up | `content-creator` | `python3 marketing/content-creator/scripts/brand_voice_analyzer.py <voice.md>` |
| Does this read like AI wrote it | `content-humanizer` | `python3 marketing/content-humanizer/scripts/ai_pattern_detector.py <post.md>` |
| Score headlines for a keyword | `content-production` | `python3 marketing/content-production/scripts/headline_analyzer.py <headlines.txt> --keyword "<keyword>"` |
| Turn a topic list into a calendar | `content-strategy` | `python3 marketing/content-strategy/scripts/content_calendar_planner.py <topics.csv> --start 2027-01-04 --weeks 4` |
| Lint ads that sit inside AI answers | `conversational-ads` | `python3 marketing/conversational-ads/scripts/answer_adjacent_copy_linter.py <ad_copy.json>` |
| Edit a draft in focused passes | `copy-editing` | `python3 marketing/copy-editing/scripts/style_checker.py <draft.md>` |
| Audit page copy, find weak lines | `copywriting` | `python3 marketing/copywriting/scripts/page_copy_auditor.py <page.html>` |
| Turn customer reviews into a message map | `copywriting` | `python3 marketing/copywriting/scripts/review_miner.py <reviews.csv> --brand <name>` |
| Where does my lifecycle sequence leak | `email-sequence` | `python3 marketing/email-sequence/scripts/sequence_mapper.py <sequence.json>` |
| Will this HTML email hit spam | `email-template-builder` | `python3 marketing/email-template-builder/scripts/spam_score_checker.py <email.html>` |
| Which growth experiment first | `growth-marketer` | `python3 marketing/growth-marketer/scripts/experiment_prioritizer.py <experiments.json>` |
| Is my landing page ready to convert | `landing-page-generator` | `python3 marketing/landing-page-generator/scripts/conversion_checklist.py <page.html>` |
| Go or no-go on a launch | `launch-strategy` | `python3 marketing/launch-strategy/scripts/launch_readiness_checker.py <checklist.json>` |
| Is my local listing consistent and answered | `local-seo` | `python3 marketing/local-seo/scripts/nap_audit.py <profile.json> <citations.csv>` |
| Do my cohorts retain | `marketing-analyst` | `python3 marketing/marketing-analyst/scripts/cohort_analyzer.py <cohorts.json>` |
| Is my positioning doc complete | `marketing-context` | `python3 marketing/marketing-context/scripts/context_completeness_checker.py <context.md>` |
| What does a customer cost me | `marketing-demand-acquisition` | `python3 marketing/marketing-demand-acquisition/scripts/calculate_cac.py <spend.csv> <conversions.csv> --max-cac 300` |
| Rank my campaign ideas | `marketing-ideas` | `python3 marketing/marketing-ideas/scripts/idea_scorer.py <ideas.json>` |
| Audit my martech stack | `marketing-ops` | `python3 marketing/marketing-ops/scripts/martech_stack_auditor.py <stack.json>` |
| Which persuasion levers does my copy use | `marketing-psychology` | `python3 marketing/marketing-psychology/scripts/persuasion_auditor.py <copy.txt>` |
| Why do we lose deals | `marketing-strategy-pmm` | `python3 marketing/marketing-strategy-pmm/scripts/win_loss_analyzer.py <deals.json>` |
| Fix my Amazon, Etsy or Shopify listing | `marketplace-listing` | `python3 marketing/marketplace-listing/scripts/listing_optimizer.py <listing.json>` |
| Is this newsletter issue ready to send | `newsletter` | `python3 marketing/newsletter/scripts/issue_checker.py <issue.html>` |
| Score ad copy before it runs | `paid-ads` | `python3 marketing/paid-ads/scripts/ad_copy_scorer.py <ads.json>` |
| Do my LinkedIn ads fit the format limits | `paid-ads` | `python3 marketing/paid-ads/scripts/linkedin_ads_checker.py <ads.json>` |
| Is my page template safe to scale | `programmatic-seo` | `python3 marketing/programmatic-seo/scripts/template_scorer.py <template.html>` |
| Is my JSON-LD valid | `schema-markup` | `python3 marketing/schema-markup/scripts/schema_validator.py <page.html>` |
| Audit title, meta, headings, links | `seo-audit` | `python3 marketing/seo-audit/scripts/page_auditor.py <page.html>` |
| Which keywords to target | `seo-specialist` | `python3 marketing/seo-specialist/scripts/keyword_analyzer.py --keywords <keywords.csv>` |
| Is my sitemap clean | `site-architecture` | `python3 marketing/site-architecture/scripts/sitemap_analyzer.py --file <sitemap.xml>` |
| What is my real engagement rate | `social-content` | `python3 marketing/social-content/scripts/engagement_calculator.py <posts.json>` |
| Did this social campaign work | `social-media-analyzer` | `python3 marketing/social-media-analyzer/scripts/analyze_performance.py <campaign.json>` |
| Is my social profile working | `social-media-manager` | `python3 marketing/social-media-manager/scripts/social_audit_scorer.py <audit.json>` |
| Optimise a video title and description | `video-content-strategist` | `python3 marketing/video-content-strategist/scripts/video_seo_optimizer.py <video.json> --platform youtube` |
| Which tweets beat my median | `x-twitter-growth` | `python3 marketing/x-twitter-growth/scripts/tweet_analyzer.py <tweets.csv>` |

Run any tool with `--help` for every option. Most skills hold two to four tools; the table shows one each.

## Agents: hand over the whole job

The skills are tools you run. The agents run them in order, read the output and answer in one verdict.

| Agent | Hand it | It does |
|---|---|---|
| `cs-content-strategist` | A landing page, article, headline or CTA list, saved HTML, sitemap, redirect map, brand voice sample, social export, reviews, case-study draft or newsletter issue | Audits and rewrites page copy, article SEO, tag-level SEO, social content, case studies and newsletter issues, and mines reviews for customer wording; every finding quoted with a paste-ready fix. Uses `copywriting`, `content-creator`, `seo-audit`, `social-media-manager`, `case-study-writer`, `newsletter`. |
| `cs-growth-marketer` | A landing page HTML file, a cold email or send data, ad copy or campaign exports, spend and customer CSVs, a business profile and citations, a marketplace listing or a community post draft | Finds where the funnel leaks (page, inbox, ad, budget, local listing, marketplace listing, community post) and computes CAC from your spend. Uses `landing-page-generator`, `cold-email`, `paid-ads`, `marketing-demand-acquisition`, `local-seo`, `marketplace-listing`, `community-marketing`. |
| `cs-marketing-lead` | Your product, buyer, competitor and proof facts; a launch checklist; funnel or campaign exports | Builds positioning, messaging and launch plans from your own context document, checks readiness item by item, reads funnel, attribution and ROI data. Uses `marketing-strategy-pmm`, `launch-strategy`, `marketing-context`, `campaign-analytics`. |

Install:

```bash
# Claude Code plugin: all marketing skills plus the agents
/plugin marketplace add borghei/Claude-Skills
/plugin install marketing-skills@claude-code-skills

# or one agent with its skills, via the CLI
npx @borghei/claude-skills add-agent cs-growth-marketer

# or a single skill
npx @borghei/claude-skills add cold-email
```

Then ask in plain words: "Use cs-growth-marketer on `landing.html`: why is it not converting?"

## Workflows

**A. Landing page launch check (copy, CTA, conversion, speed).**

```bash
P=marketing/landing-page-generator/assets/flawed_landing_page.html
python3 marketing/copywriting/scripts/page_copy_auditor.py marketing/copywriting/assets/flawed_page.html
python3 marketing/landing-page-generator/scripts/cta_analyzer.py $P
python3 marketing/landing-page-generator/scripts/conversion_checklist.py $P
python3 marketing/landing-page-generator/scripts/page_speed_estimator.py $P
```

Fix the copy first, then the CTAs, then the missing proof and risk-reversal items the checklist lists.
Re-run each until it exits 0. The checklist only asks for logos, testimonials and numbers you can source; it
never invents them.

**B. Cold outbound (subject lines, deliverability, sequence).**

```bash
C=marketing/cold-email/assets
python3 marketing/cold-email/scripts/subject_line_scorer.py $C/flawed_subjects.txt
python3 marketing/cold-email/scripts/deliverability_checker.py $C/flawed_email.txt --first-name Priya --company Northwind
python3 marketing/cold-email/scripts/sequence_optimizer.py $C/flawed_sequence.json
```

Pass a raw `.eml` to `deliverability_checker.py` to also check unsubscribe headers and SPF/DKIM/DMARC, and
`--spam-rate` from Postmaster Tools to check your complaint rate.

**C. Content (voice, SEO, social).**

```bash
python3 marketing/content-creator/scripts/brand_voice_analyzer.py marketing/content-creator/assets/flawed_voice.md
python3 marketing/content-creator/scripts/seo_optimizer.py marketing/content-creator/assets/flawed_article.md "reconcile stripe payouts"
python3 marketing/social-content/scripts/hashtag_analyzer.py marketing/social-content/assets/flawed_post.txt --platform linkedin
```

## Exit codes, JSON and samples

Every tool uses the same contract:

| Exit | Meaning |
|---|---|
| `0` | Clean: no findings |
| `1` | Findings: the output lists them with a fix |
| `2` | Blocked: unusable input (empty, wrong shape); the message says what is missing |

Add `--format json` (or `--json`) for machine-readable output, for example
`deliverability_checker.py <email.txt> --format json`. Each skill ships its own files in `assets/`:
`sample_*` or `sound_*` pass (exit 0), `flawed_*` fail on purpose (exit 1), `malformed_*` are
unusable on purpose (exit 2), and `contract.json` lists every run with its expected exit code. For
example, `deliverability_checker.py` on `assets/malformed_email.txt` prints `BLOCKED: ... has no email body to
check (0 words)` and exits 2.

## Privacy

Tools read the local file you point them at and write nothing unless you pass an output flag. They use the
Python standard library only, with no API keys and no model calls. The only tools that touch the network are the ones you aim at a live URL: `seo-audit/scripts/redirect_checker.py`
with `--url` or `--file`, `seo-audit/scripts/sitemap_analyzer.py --sitemap <url>`, and
`site-architecture/scripts/redirect_checker.py` with `--url` or `--live`. Every other tool is offline.

## All 46 skills

- `ab-test-setup`: Sample size, duration and a reviewable test plan; reads results with the guards intact
- `ad-creative`: Ad variant matrices, headline generation and creative-fatigue detection across platforms
- `aeo`: Checks a page for the structures answer engines quote: definitions, tables, steps, sourced numbers
- `ai-content-disclosure`: Checks AI-generated content and reviews for required disclosures (EU AI Act, FTC and others)
- `ai-seo`: Scores content and keywords for AI search surfaces and simulates how a page appears
- `analytics-tracking`: Event schema, UTM and funnel drop-off checks for GA4 and GTM setups
- `app-store-optimization`: Keyword, metadata, competitor, review and launch tooling for app listings
- `brand-guidelines`: Brand audit, color accessibility and messaging-consistency checks
- `brand-strategist`: Positioning maps, brand architecture and brand health tracking
- `campaign-analytics`: Attribution models, funnel analysis and campaign ROI from your own data
- `case-study-writer`: Builds a case-study scaffold from interview notes and metrics; checks a draft so every number and quote traces to evidence
- `cold-email`: Subject lines, deliverability and sequences for B2B cold outreach
- `community-marketing`: Checks a post against a community's pasted rules and audits your promotion share and cadence
- `content-creator`: Brand voice analysis and an SEO checker that reads the real title and meta
- `content-humanizer`: Detects AI writing patterns and scores readability to guide a rewrite
- `content-production`: Content briefs, headline analysis and readability from blank page to publish
- `content-strategy`: Pillars, topic clusters, briefs and a publishing calendar
- `conversational-ads`: Plans, lints and measures ads inside AI assistants and AI search
- `copy-editing`: Seven focused editing passes with AI-pattern, readability and style checks
- `copywriting`: Audits page copy line by line with rewrites built from your own product words; mines customer reviews into a message map
- `email-sequence`: Maps and diagnoses lifecycle email sequences and their performance
- `email-template-builder`: React Email and MJML template systems with spam, size and validity checks
- `growth-marketer`: Experiment prioritization (ICE/RICE), growth loops and viral coefficient
- `landing-page-generator`: Page structure, CTA analysis, conversion checklist and speed estimate
- `launch-strategy`: Launch timeline, readiness go/no-go and launch metrics
- `local-seo`: Audits a local business from your exports: NAP consistency, hours, category, review reply rate and trend
- `marketing-analyst`: Channel mix, cohort analysis and marketing forecasts
- `marketing-context`: The foundational positioning and ICP document, with completeness and fit checks
- `marketing-demand-acquisition`: Multi-channel demand generation planning and CAC calculation
- `marketing-ideas`: Scores and briefs marketing ideas against your stage, budget and goal
- `marketing-ops`: Budget allocation, lead scoring simulation and martech stack audit; routes to the right skill
- `marketing-psychology`: Cognitive-bias, persuasion and pricing-psychology checks on your copy
- `marketing-strategy-pmm`: Positioning, GTM plans, battlecards and win/loss analysis
- `marketplace-listing`: Audits Amazon, Etsy and Shopify listings for limits, keyword coverage, risky claims and title formula
- `newsletter`: Checks an issue before sending and its performance after: clicks, churn and complaints against your own median
- `paid-ads`: Ad copy scoring, audience sizing, CPC/CPA math and a LinkedIn Ads checker for paid channels
- `programmatic-seo`: Template, data and keyword-pattern checks for pages generated at scale
- `schema-markup`: Generates, validates and audits JSON-LD structured data
- `seo-audit`: Technical SEO: page, sitemap, redirect and content audits
- `seo-specialist`: On-page SEO, keyword and SERP-snippet checks
- `site-architecture`: URL hierarchy, internal linking, sitemap and redirect checks
- `social-content`: Posts for LinkedIn, X, Instagram and TikTok, with engagement, hashtag and scheduling tools
- `social-media-analyzer`: Campaign performance and ROI metrics from your own exports
- `social-media-manager`: B2B social strategy, profile audit, content calendar and growth tracking
- `video-content-strategist`: Video calendar, title and thumbnail checks, video SEO
- `x-twitter-growth`: Analytics audit against your own median, thread builder, tweet analysis
