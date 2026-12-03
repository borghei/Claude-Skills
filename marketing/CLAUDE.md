# Marketing Skills - Claude Code Guidance

This guide covers the 46 production-ready marketing skills across content, SEO/AEO, demand gen, growth, PR, and analytics, plus Python automation tools.

## Marketing Skills Overview (46 skills)

**Core (highlighted; full inventory under `marketing/`):**
1. **content-creator/** - Content creation, brand voice, SEO optimization (2 Python tools)
2. **marketing-demand-acquisition/** - Demand generation and customer acquisition (1 Python tool)
3. **marketing-strategy-pmm/** - Product marketing and go-to-market strategy
4. **campaign-analytics/** - Multi-touch attribution, funnel conversion analysis, campaign ROI calculation (3 Python tools)

**SEO / AI search:**
- **seo-specialist/**, **seo-audit/**, **programmatic-seo/**, **ai-seo/** (AI search ranking — Perplexity, AI Overviews)
- **aeo/** *(Apr 2026)* — Answer Engine Optimization (LLM citation in ChatGPT/Claude/Gemini answers); distinct from ai-seo (3 Python tools: content auditor, citation extractor, Q&A schema generator)

**AI-era compliance & paid AI placements:**
- **ai-content-disclosure/** *(Sep 2026)* — Disclosure checks for AI-generated/assisted marketing content and reviews: EU AI Act Art. 50, FTC Reviews Rule (16 CFR 465) and Endorsement Guides, EU/UK fake-review law, New York synthetic performer law, platform AI labels (2 Python tools: disclosure checker, review authenticity linter — both exit 2 on unresolved high-risk items; not legal advice)
- **conversational-ads/** *(Sep 2026)* — Planning, copy and incrementality measurement for ads in ChatGPT, Google AI Overviews / AI Mode and Microsoft Copilot (2 Python tools: conversational ad planner, answer-adjacent copy linter — both exit 2 on blockers/errors)

**Added December 2026:**
- **case-study-writer/** *(Dec 2026)* — Case-study scaffold from interview notes and a metrics file (gaps marked `MISSING`), and a proof checker that traces every number and quote in a draft to evidence (2 Python tools)
- **local-seo/** *(Dec 2026)* — Audits a local business from your exports: NAP consistency across listings, hours, primary category, stuffed names, review reply rate and trend (3 Python tools)
- **newsletter/** *(Dec 2026)* — Pre-send issue check (subject, links, unsubscribe, one call to action) and performance against your own median (2 Python tools)
- **community-marketing/** *(Dec 2026)* — Checks a Reddit, Discord, Slack or forum draft against the community's pasted rules and audits promotion share and cadence (2 Python tools; posts and fetches nothing)
- **marketplace-listing/** *(Dec 2026)* — Amazon, Etsy and Shopify listing audit: limits, keyword coverage, risky claims, title formula (1 Python tool)

**Total Tools:** 35+ Python automation tools, 30+ knowledge bases, 25+ templates

## Agents

Three agents ship in `agents/` with this plugin. Each one finds the user's real input, runs the tools
below, rewrites what fails, re-runs the tool and reports before and after counts.

- **cs-content-strategist** - audits and rewrites page copy, article and tag-level SEO, voice, social content, case studies and newsletter issues, and mines reviews for customer wording (copywriting, content-creator, seo-audit, social-media-manager, case-study-writer, newsletter).
- **cs-growth-marketer** - landing page conversion, cold email and sequences, paid ads (incl. LinkedIn), audience size, CAC, local listings, marketplace listings and community posts (landing-page-generator, cold-email, paid-ads, marketing-demand-acquisition, local-seo, marketplace-listing, community-marketing).
- **cs-marketing-lead** - positioning, launch readiness and plans, marketing strategy, funnel and campaign data (marketing-strategy-pmm, launch-strategy, marketing-context, campaign-analytics).

Check them with `python3 scripts/agent_check.py marketing/agents/<file>` from the repo root. Pricing and
CRO funnels belong to `cs-revenue-lead` in the business-growth plugin.

## Python Automation Tools

Run every command from this `marketing/` folder. All tools are stdlib-only and offline. Rebuilt tools
share one contract: exit 0 clean, 1 findings, 2 unusable input (one-line `BLOCKED:` message), and
`--format text|json` (`--json` is an alias). Every finding quotes your input and gives a fix. Scores
and thresholds are heuristics unless the output cites a source and year. Each skill's
`assets/` folder has `sample_*` (exit 0), `flawed_*` (exit 1) and `malformed_*` (exit 2) inputs.

### 1. Copywriting (`copywriting/scripts/`)

`page_copy_auditor.py` audits a page and rewrites weak lines from the page's own words;
`cta_optimizer.py` judges button labels; `headline_scorer.py` checks headlines for outcome, buzzwords
and focus. Output: a verdict (`FIX 7 issues`), findings with quote, why and fix, and rewrites.
Flags: `--product`, `--offer`, `--page`, `--file`, `--format`. `review_miner.py` reads a reviews CSV
(`source, rating, date, text`) and prints a message map of pains, outcomes, objections and repeated
phrases with counts and quoted evidence; thin data is flagged (`--min-reviews`, `--brand`).

```bash
python3 copywriting/scripts/page_copy_auditor.py copywriting/assets/flawed_page.html --product "Stripe payouts" --offer trial
python3 copywriting/scripts/cta_optimizer.py --page copywriting/assets/flawed_page.html
python3 copywriting/scripts/headline_scorer.py --file copywriting/assets/flawed_headlines.txt --format json
python3 copywriting/scripts/review_miner.py copywriting/assets/sample_reviews.csv --brand ledgerline
```

### 2. Brand Voice Analyzer and SEO Optimizer (`content-creator/scripts/`)

`brand_voice_analyzer.py` profiles formality and reader focus, then rewrites sentences that break the
`--target` voice (`formal`, `neutral`, `casual`). `seo_optimizer.py` checks one article for on-page SEO
(title, meta description, keyword placement and stuffing, headings, image alt text, thin content) and
prints a paste-ready front matter block. Both read markdown, HTML or text. The primary keyword is
`--keyword` (or the second positional argument); `--secondary` takes a comma-separated list.

```bash
python3 content-creator/scripts/brand_voice_analyzer.py content-creator/assets/flawed_voice.md --target casual
python3 content-creator/scripts/seo_optimizer.py content-creator/assets/flawed_article.md --keyword "reconcile stripe payouts"
python3 content-creator/scripts/seo_optimizer.py content-creator/assets/sample_article.md --keyword "reconcile stripe payouts" --format json
```

### 3. SEO Audit (`seo-audit/scripts/`)

- `page_auditor.py` - tag-level audit of saved HTML (noindex, canonical host, title, meta, H1, alt, JSON-LD). It does not fetch URLs: pass saved `.html` files, and `--url` only to name the live host.
- `content_scorer.py` - article quality: keyword placement, thin content, duplicate H1, author and date (`--keyword`, `--min-words`, `--verbose`).
- `sitemap_analyzer.py --file` - sitemap protocol problems with corrected `<loc>` elements.
- `redirect_checker.py --map` - chains, loops and temporary redirects in a `source,status,target` CSV, with a `corrected_map`. `--url`/`--file` need the network; add `--patterns-only` to stay offline.

```bash
python3 seo-audit/scripts/page_auditor.py seo-audit/assets/flawed_page.html
python3 seo-audit/scripts/content_scorer.py seo-audit/assets/flawed_article.md --keyword "reconcile stripe payouts"
python3 seo-audit/scripts/sitemap_analyzer.py --file seo-audit/assets/flawed_sitemap.xml
python3 seo-audit/scripts/redirect_checker.py --map seo-audit/assets/flawed_redirects.csv
```

### 4. Cold Email (`cold-email/scripts/`)

`deliverability_checker.py` audits one email (merge tags, spam phrases, links, opener, unsubscribe and
auth headers when given a raw `.eml`) and prints a revised email. `subject_line_scorer.py` checks and
rewrites subject lines. `sequence_optimizer.py` reads send data (sent, bounced, replied, complaints per
step) and prints a revised plan. Flags: `--first-name`, `--company`, `--context`, `--daily-volume`,
`--spam-rate`.

```bash
python3 cold-email/scripts/deliverability_checker.py cold-email/assets/flawed_email.txt --first-name Dana --company Ledgerline
python3 cold-email/scripts/subject_line_scorer.py --file cold-email/assets/flawed_subjects.txt
python3 cold-email/scripts/sequence_optimizer.py cold-email/assets/flawed_sequence.json --format json
```

### 5. Paid Ads (`paid-ads/scripts/`)

`ad_copy_scorer.py` checks ad copy against platform limits (each limit cites its source) and rewrites
from your words. `audience_sizer.py` sizes an audience from numbers you supply (`--platform-estimate`,
`--base`, `--filter NAME=PCT`, `--daily-budget`, `--cpm`) and reports `UNKNOWN` rather than guessing.
`cpc_calculator.py` computes CPC, CPA and ROAS from your numbers against your own targets
(`--target-cpa`, `--target-roas`). `linkedin_ads_checker.py` checks a LinkedIn ad export (JSON or CSV)
against LinkedIn's published text limits, CTA names, audience minimum, budget minimum and
objective/format fit; performance is judged only against your own `--baseline-ctr`, `--baseline-cpc`,
`--baseline-cpa`.

```bash
python3 paid-ads/scripts/ad_copy_scorer.py paid-ads/assets/flawed_ads.json
python3 paid-ads/scripts/audience_sizer.py paid-ads/assets/sample_audience.json
python3 paid-ads/scripts/cpc_calculator.py paid-ads/assets/flawed_campaigns.json --format json
python3 paid-ads/scripts/linkedin_ads_checker.py paid-ads/assets/flawed_linkedin_ads.json --baseline-ctr 0.5
```

### 6. Social Media Manager (`social-media-manager/scripts/`)

`social_audit_scorer.py` checks profile fields, post habits and engagement from an audit JSON.
`content_calendar_generator.py` plans slots from your own post history (CSV or JSON, at least 6 dated
posts; `--weeks`, `--posts-per-week`, `--start`). `growth_tracker.py` reports follower growth,
engagement trend and a labelled linear projection from weekly analytics.

```bash
python3 social-media-manager/scripts/social_audit_scorer.py social-media-manager/assets/flawed_audit.json
python3 social-media-manager/scripts/content_calendar_generator.py social-media-manager/assets/sample_posts.csv --weeks 2
python3 social-media-manager/scripts/growth_tracker.py social-media-manager/assets/flawed_weekly.json
```

### 7. Email Sequence (`email-sequence/scripts/`)

`sequence_mapper.py` checks a lifecycle sequence definition before launch (branches, exits, timing).
`performance_analyzer.py` reads per-email metrics and flags clicks, unsubscribes and complaints against
cited sender limits (open rate is shown as directional only). `subject_line_scorer.py` rewrites
lifecycle subject lines (`--about` names the email's topic).

```bash
python3 email-sequence/scripts/sequence_mapper.py email-sequence/assets/flawed_sequence.json
python3 email-sequence/scripts/performance_analyzer.py email-sequence/assets/flawed_metrics.json
python3 email-sequence/scripts/subject_line_scorer.py --file email-sequence/assets/flawed_subjects.txt
```

### 8. Landing Page Generator (`landing-page-generator/scripts/`)

`conversion_checklist.py`, `cta_analyzer.py` and `page_speed_estimator.py` audit a saved HTML page.
Speed values are static estimates from the HTML, not a lab run.

```bash
python3 landing-page-generator/scripts/conversion_checklist.py landing-page-generator/assets/flawed_landing_page.html
python3 landing-page-generator/scripts/cta_analyzer.py landing-page-generator/assets/flawed_landing_page.html --format json
```

### 9. CAC Calculator (`marketing-demand-acquisition/scripts/calculate_cac.py`)

Per-channel and blended CAC from your spend and conversions (counts, or one row per customer). Flags
channels above `--max-cac`, spend with no customers, and rows it could not parse (exit 1). `--demo`
runs labelled illustrative numbers and is not for real analysis.

```bash
python3 marketing-demand-acquisition/scripts/calculate_cac.py marketing-demand-acquisition/assets/sample_spend.csv marketing-demand-acquisition/assets/sample_conversions.csv --max-cac 500
```

### Campaign Analytics Tools (`campaign-analytics/scripts/`)

These read your JSON and exit 2 with an `Error:` line on unusable input. In `campaign_roi_calculator.py`
trust the computed `metrics`; its built-in benchmark `assessments` and `flags` carry no source or year.

#### 10. Attribution Analyzer

Five models (`first-touch`, `last-touch`, `linear`, `time-decay`, `position-based`), `--half-life` for
time-decay, per-channel credit and revenue.

```bash
python3 campaign-analytics/scripts/attribution_analyzer.py campaign-analytics/assets/sample_campaign_data.json --model time-decay --half-life 14
```

#### 11. Funnel Analyzer

Stage conversion, drop-off, the biggest bottleneck and segment ranking.

```bash
python3 campaign-analytics/scripts/funnel_analyzer.py campaign-analytics/assets/sample_campaign_data.json --format json
```

#### 12. Campaign ROI Calculator

ROI, ROAS, CPA, CPL, CAC, CTR and conversion rate per campaign, channel and portfolio.

```bash
python3 campaign-analytics/scripts/campaign_roi_calculator.py campaign-analytics/assets/sample_campaign_data.json
```

### Newer skills (December 2026)

Each reads local files, exits 0/1/2 as above and ships `sample_*`, `flawed_*` and `malformed_*` inputs.

```bash
python3 case-study-writer/scripts/case_study_scaffold.py case-study-writer/assets/sample_notes.md --metrics case-study-writer/assets/sample_metrics.json
python3 case-study-writer/scripts/proof_checker.py case-study-writer/assets/flawed_draft.md --metrics case-study-writer/assets/sample_metrics.json --format json
python3 local-seo/scripts/nap_audit.py local-seo/assets/sample_profile.json local-seo/assets/flawed_citations.csv
python3 local-seo/scripts/profile_audit.py local-seo/assets/flawed_profile.json
python3 local-seo/scripts/review_audit.py local-seo/assets/flawed_reviews.csv --as-of 2026-12-03
python3 newsletter/scripts/issue_checker.py newsletter/assets/flawed_issue.html
python3 newsletter/scripts/performance_analyzer.py newsletter/assets/flawed_export.csv
python3 community-marketing/scripts/draft_checker.py community-marketing/assets/flawed_draft.md --rules community-marketing/assets/sample_rules.txt --own-domain brightleaf.example
python3 community-marketing/scripts/account_history.py community-marketing/assets/flawed_history.csv
python3 marketplace-listing/scripts/listing_optimizer.py marketplace-listing/assets/flawed_listing.json
```

### Strategy tools that need care

`marketing-context/scripts/context_completeness_checker.py <context.md>` and
`launch-strategy/scripts/launch_readiness_checker.py <checklist.json> --tier 1` read your input and
exit 1 when it is not ready. The other `marketing-strategy-pmm`, `brand-strategist`, `brand-guidelines`
and `marketing-context` scripts print placeholder defaults on empty input, so use them only with
complete data you wrote yourself, never `--demo`.

## Knowledge Bases

### Content Creator References

**Location:** `content-creator/references/`

1. **brand_guidelines.md** - Brand voice framework
   - 5 personality archetypes (Expert, Friend, Innovator, Guide, Motivator)
   - Voice characteristics matrix
   - Brand consistency checklist
   - Industry-specific adaptations

2. **content_frameworks.md** - 15+ content templates
   - Blog post structures (how-to, listicle, case study)
   - Email campaign frameworks
   - Social media content patterns
   - Video script templates
   - Landing page copy structure

3. **social_media_optimization.md** - Platform-specific best practices
   - LinkedIn: Professional tone, 1,300 chars, hashtag strategy
   - Twitter/X: Concise, 280 chars, thread patterns
   - Instagram: Visual-first, captions, hashtag limits
   - Facebook: Conversational, engagement tactics
   - TikTok: Short-form video, trending sounds

### Campaign Analytics References

**Location:** `campaign-analytics/references/`

1. **attribution-models-guide.md** - Deep dive into 5 attribution models with formulas, pros/cons, selection criteria
2. **campaign-metrics-benchmarks.md** - Industry benchmarks by channel and vertical for CTR, CPC, CPM, CPA, ROAS
3. **funnel-optimization-framework.md** - Stage-by-stage optimization strategies, common bottlenecks, best practices

## User Templates

### Content Creator Assets

**Location:** `content-creator/assets/`

- `content_calendar_template.md`
- Sample and flawed inputs (`sample_article.md`, `flawed_article.md`, `flawed_voice.md`, `flawed_page.html`)

**Usage:** Copy template and customize for your needs

## Integration Patterns

### Pattern 1: Content Quality Workflow

```bash
# 1. Check voice, then on-page SEO (replace the sample path with your draft)
python3 content-creator/scripts/brand_voice_analyzer.py content-creator/assets/flawed_voice.md --target casual
python3 content-creator/scripts/seo_optimizer.py content-creator/assets/flawed_article.md --keyword "reconcile stripe payouts"

# 2. Apply the fixes the tools print, then re-run until the verdict is PASS
python3 content-creator/scripts/seo_optimizer.py content-creator/assets/sample_article.md --keyword "reconcile stripe payouts"
```

### Pattern 2: Landing Page and Copy

```bash
python3 copywriting/scripts/page_copy_auditor.py copywriting/assets/flawed_page.html
python3 landing-page-generator/scripts/conversion_checklist.py landing-page-generator/assets/flawed_landing_page.html
python3 seo-audit/scripts/page_auditor.py seo-audit/assets/flawed_page.html
```

### Pattern 3: Campaign Performance Analysis

```bash
python3 campaign-analytics/scripts/attribution_analyzer.py campaign-analytics/assets/sample_campaign_data.json
python3 campaign-analytics/scripts/funnel_analyzer.py campaign-analytics/assets/sample_campaign_data.json
python3 campaign-analytics/scripts/campaign_roi_calculator.py campaign-analytics/assets/sample_campaign_data.json
# Document findings with campaign-analytics/assets/campaign_report_template.md
```

## Development Commands

```bash
# Content and copy
python3 content-creator/scripts/brand_voice_analyzer.py content-creator/assets/flawed_voice.md --target casual
python3 content-creator/scripts/seo_optimizer.py content-creator/assets/flawed_article.md --keyword "reconcile stripe payouts" --secondary "month-end,bank feed"
python3 copywriting/scripts/headline_scorer.py --file copywriting/assets/sample_headlines.txt

# Demand generation
python3 marketing-demand-acquisition/scripts/calculate_cac.py marketing-demand-acquisition/assets/sample_spend.csv marketing-demand-acquisition/assets/sample_conversions.csv

# Skill contract check (repo root)
python3 scripts/skill_contract_check.py --skill marketing/cold-email

# AI content disclosure (sound_* exit 0; flawed_* exit 1 with unresolved high-risk items)
python3 ai-content-disclosure/scripts/disclosure_checker.py ai-content-disclosure/assets/sound_content_manifest.json
python3 ai-content-disclosure/scripts/review_authenticity_linter.py ai-content-disclosure/assets/sound_reviews.json

# Conversational ads (exit 1 = blocker / copy finding, 2 = bad input)
python3 conversational-ads/scripts/conversational_ad_planner.py conversational-ads/assets/sample_plan_input.json
python3 conversational-ads/scripts/answer_adjacent_copy_linter.py conversational-ads/assets/sample_ad_copy.json
```

## Quality Standards

**All marketing Python tools must:**
- Use standard library only (no external dependencies)
- Support `--format text|json`
- Print a one-line message on unusable input, never a traceback
- Exit 0 clean, 1 findings, 2 unusable input
- Process files locally (no API calls)

## Roadmap

**Current (Phase 1-2):** 4 skills deployed
- ✅ Content creator (brand voice + SEO)
- ✅ Demand generation & acquisition
- ✅ Product marketing strategy
- ✅ Campaign analytics (attribution, funnel, ROI)

**Phase 3 (Q2 2026):** Marketing expansion
- SEO content optimizer (advanced)
- Social media manager (multi-platform)
- Email marketing automation

**Phase 4 (Q3 2026):** Growth marketing
- Growth hacking frameworks
- Viral content analyzer
- Influencer collaboration tools

See `marketing_skills_roadmap.md` for detailed expansion plans.

## Related Skills

- **Product Team:** User research, persona generation → `../product-team/`
- **Engineering:** Web analytics integration → `../engineering/`
- **C-Level:** Strategic marketing planning → `../c-level-advisor/`

## Best Practices

1. **Brand Consistency** - Always reference brand_guidelines.md before creating content
2. **SEO-First** - Run seo_optimizer.py on all published content
3. **Data-Driven** - Use analytics to inform content strategy
4. **Platform-Specific** - Adapt content using social_media_optimization.md guidelines
5. **Iterative** - Analyze, optimize, republish

## Additional Resources

- **Marketing Roadmap:** `marketing_skills_roadmap.md`
- **Team Overview:** `README.md`
- **Main Documentation:** `../CLAUDE.md`

---

**Last Updated:** February 2026
**Skills Deployed:** 4/4 marketing skills production-ready
**Total Tools:** 6 Python automation tools
