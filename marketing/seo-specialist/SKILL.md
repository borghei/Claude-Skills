---
name: seo-specialist
description: >
  Checks an article's on-page SEO, a page's title/meta/URL snippet and a
  keyword list's intent and priority, and guides technical audits and link
  building. Use when you have an article, SERP snippet or keyword export to
  review, or when auditing technical SEO and organic performance.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: marketing-growth
  domain: seo
  updated: 2026-03-31
  tags: [seo, search, keywords, technical-seo, link-building]
---
# SEO Specialist

The agent operates as a senior SEO specialist, delivering technical audits, keyword strategies, on-page optimization, link building plans, and performance analysis for organic search growth.

## Clarify First

Before starting, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Deliverable:** technical audit, keyword research, on-page optimization, link plan, or performance report — selects which workflow runs.
- **Domain & seed topics/keywords:** the site and the terms you want to rank for — drives keyword research and prioritization.
- **Business goal:** the conversion or revenue outcome behind ranking — sets prioritization by business value × ranking opportunity.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflow

1. **Run technical audit** - Check crawlability (robots.txt, sitemap, canonical tags), indexability (duplicate content, thin pages), performance (Core Web Vitals), and structure (URL hierarchy, internal linking). Checkpoint: zero critical crawl errors in Search Console.
2. **Research keywords** - Start with seed keywords, expand via competitor analysis and search suggest, analyze by volume/difficulty/intent, and prioritize by business value and ranking opportunity. Checkpoint: each target keyword has a mapped content asset.
3. **Optimize on-page elements** - Apply title tag, meta description, heading hierarchy, keyword placement, image alt text, and schema markup. Checkpoint: primary keyword appears in H1, first 100 words, and title tag.
4. **Build link acquisition plan** - Identify content-based (original research, guides), outreach-based (guest posts, HARO), and relationship-based (partners, testimonials) opportunities. Checkpoint: target links have DA 50+ and topical relevance.
5. **Monitor and report** - Track organic traffic, keyword rankings, Core Web Vitals, and conversion rate. Review weekly; report monthly. Checkpoint: dashboard covers visibility, engagement, and conversions.

## Technical SEO Audit Checklist

**Crawlability:**
- [ ] Robots.txt properly configured
- [ ] XML sitemap submitted and current
- [ ] No critical crawl errors in Search Console
- [ ] Canonical tags on all indexable pages
- [ ] Noindex/nofollow used correctly

**Performance (Core Web Vitals):**

| Metric | Good | Needs Improvement | Poor |
|--------|------|-------------------|------|
| LCP (Largest Contentful Paint) | < 2.5s | 2.5s - 4s | > 4s |
| INP (Interaction to Next Paint) | ≤ 200ms | 200 - 500ms | > 500ms |
| CLS (Cumulative Layout Shift) | < 0.1 | 0.1 - 0.25 | > 0.25 |

**Structure:**
- [ ] Clean, descriptive URL slugs
- [ ] Proper heading hierarchy (single H1, logical H2/H3)
- [ ] Internal linking between related content
- [ ] Breadcrumbs implemented

## Keyword Research Process

1. **Seed** - Brainstorm topics, analyze competitors, mine customer interviews
2. **Expand** - Use Ahrefs/SEMrush, Google Suggest, People Also Ask, related searches
3. **Analyze** - Score by search volume, keyword difficulty, search intent, SERP features
4. **Prioritize** - Rank by business value x ranking opportunity

### Keyword Metrics Guide

Rules of thumb (heuristic, not a published standard; tool difficulty scales differ):

| Metric | Good | Moderate | Difficult |
|--------|------|----------|-----------|
| Volume | 1000+ | 100-1000 | < 100 |
| Difficulty | < 30 | 30-60 | > 60 |
| CPC (commercial signal) | > $5 | $1-5 | < $1 |

### Search Intent Classification

| Intent | Signal Words | Content Type |
|--------|-------------|-------------|
| Informational | "how to", "what is", "guide" | Blog posts, tutorials |
| Navigational | Brand names, product names | Homepage, product pages |
| Commercial | "best", "reviews", "vs" | Comparison pages, reviews |
| Transactional | "buy", "discount", "pricing" | Product pages, landing pages |

## On-Page Optimization Checklist

**Title Tag:** primary keyword front-loaded, 50-60 characters, compelling for CTR
**Meta Description:** includes keyword, clear value prop, CTA, 150-160 characters
**Headings:** H1 contains primary keyword, H2s contain secondary keywords, logical hierarchy
**Content:** keyword in first 100 words, natural density, related terms (LSI), comprehensive coverage
**Images:** descriptive filenames, keyword-rich alt text, compressed, lazy-loaded

## Example: Optimized Page Structure

```html
<!-- Title: ~55 chars, keyword front-loaded -->
<title>Cloud Cost Optimization: 7 Ways to Lower Your AWS Bill</title>

<!-- Meta: ~120 chars; extend to 150-160 with your own proof, keyword + value prop + CTA -->
<meta name="description" content="Learn 7 proven cloud cost optimization
strategies for lowering AWS spend without sacrificing performance.
Checklist inside.">

<!-- Schema markup for article -->
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "Cloud Cost Optimization: 7 Ways to Lower Your AWS Bill",
  "author": {"@type": "Person", "name": "<Author Name>"},
  "datePublished": "<YYYY-MM-DD>",
  "publisher": {
    "@type": "Organization",
    "name": "<Publisher Name>"
  }
}
</script>

<h1>Cloud Cost Optimization: 7 Ways to Lower Your AWS Bill</h1>
<p>Cloud cost optimization is the #1 priority for engineering leaders in 2026...</p>

<h2>1. Right-Size EC2 Instances Using Usage Data</h2>
<h3>How to Identify Oversized Instances</h3>

<h2>FAQ</h2>
<h3>What is cloud cost optimization?</h3>
<h3>How much can cloud optimization save?</h3>
```

## Link Quality Assessment

| Factor | High Quality | Low Quality |
|--------|-------------|-------------|
| Domain Authority | 50+ | < 20 |
| Relevance | Same industry | Unrelated |
| Traffic | Active site | Dead site |
| Link Type | Editorial | Paid/Spam |
| Anchor Text | Natural variation | Exact match spam |

## SEO Performance Dashboard

Template only. Every value below is a placeholder to fill from your own Search Console, analytics and rank-tracking exports; none is real data.

```
SEO Performance - <month> <year>   [TEMPLATE: fill from your own exports]
  Organic Traffic: <sessions> (<+/-x%> MoM)
  Rankings: Top 3: <n> | Top 10: <n>
  Conversions: <n> (<+/-x%> MoM)

  Top Growing Keywords
  1. "<keyword>" - #<old> -> #<new>
  2. "<keyword>" - #<old> -> #<new>

  Technical Health
  Core Web Vitals: <pass/fail> | Indexed pages: <n> | Crawl errors: <n>
```

---

## Troubleshooting

| Problem | Likely Cause | Fix |
|---------|-------------|-----|
| Rankings dropped after Google core update | E-E-A-T signals insufficient or content quality below new thresholds | Audit content against December 2025 / March 2026 core update criteria — add experience signals, author credentials, original data |
| High impressions but low CTR | Title tags and meta descriptions not compelling enough for the SERP | Rewrite titles with numbers, power words, and clear value props; test meta descriptions with hooks |
| FID replaced by INP — pages now failing CWV | INP measures all interactions, not just first — JS-heavy pages fail | Break long JS tasks, defer third-party scripts, audit event handlers. INP replaced FID as a Core Web Vital on March 12, 2024 ("good" = 200 ms or less) |
| Indexed pages declining in Search Console | Google tightening quality bar — deindexing thin or duplicate content | Consolidate thin pages, add unique content, improve E-E-A-T signals on remaining pages |
| AI Overviews stealing clicks from position 1 | AI Overviews answer the query on the results page, which can lower organic CTR (measure the effect in your own Search Console data) | Optimize for AI citation (extractable content blocks), add FAQ schema, target queries less likely to trigger AI Overviews |
| Keyword cannibalization across blog and product pages | Multiple pages competing for same keyword with conflicting intent | Map one primary keyword per page, consolidate or redirect competing pages, differentiate intent |

---

## Success Criteria

- **Organic traffic growth**: 10%+ month-over-month organic traffic growth sustained over 6 months
- **Top 10 rankings**: 50%+ of target keywords ranking in top 10 positions within 6 months
- **Core Web Vitals**: All three metrics passing (LCP < 2.5s, INP < 200ms, CLS < 0.1) at 75th percentile
- **CTR performance**: Set CTR targets per position from your own Search Console baseline (no universal benchmark; vary by query type and SERP features)
- **Conversion from organic**: Organic conversion rate tracked against your own prior-period baseline (internal target, not an industry benchmark)
- **Indexation health**: 95%+ of target pages indexed with zero critical crawl errors
- **E-E-A-T compliance**: Author bylines, credentials, and experience signals on 100% of content pages

---

## Scope & Limitations

**In scope:**
- Technical SEO auditing (crawlability, indexation, Core Web Vitals, site structure)
- Keyword research, intent classification, and prioritization
- On-page optimization (title tags, meta descriptions, headings, content, schema)
- Link building strategy and opportunity identification
- Organic search performance monitoring and reporting
- Algorithm update impact assessment and recovery planning

**Out of scope:**
- Paid search / Google Ads management
- Social media marketing and optimization
- Content writing and production (use Content Production skill)
- AI-specific search optimization (use AI SEO skill)
- Website development or code deployment
- Brand strategy and positioning

**Known limitations:**
- Keyword difficulty scores vary significantly across tools — no single source of truth
- Google changes its ranking systems continually (check its public Search Status Dashboard for current updates); strategies require continuous adaptation
- AI Overviews are reducing organic CTR — position 1 no longer guarantees high click volume
- Backlink analysis requires third-party tools (Ahrefs, SEMrush, Moz) for comprehensive data
- INP optimization often requires developer involvement for JavaScript refactoring

---

## Integration Points

- **SEO Audit** — Use for comprehensive 85-point site audits when detailed diagnostic is needed.
- **AI SEO** — Use alongside traditional SEO for AI search citation optimization.
- **Schema Markup** — Use for structured data implementation after on-page optimization.
- **Site Architecture** — Use when structural issues (deep nesting, orphan pages) block ranking progress.
- **Content Strategy** — Use for topic selection and editorial calendar planning before SEO optimization.
- **Content Humanizer** — Use when content flagged as AI-generated needs authenticity improvement.

---

## Scripts

All three are standard-library Python, read your files, and print findings that quote the input with a threshold and a fix. Thresholds marked "heuristic" are internal rules of thumb, not Google limits. Add `--format json` for machine output (`--json` still works).

```bash
# On-page checks for an article (markdown or HTML); keyword checks need --keyword
python3 scripts/content_scorer.py assets/flawed_article.md --keyword "cloud cost optimization"

# Title, meta description and URL checks with rewrites
python3 scripts/serp_simulator.py --file assets/flawed_page.md --url /guides/cloud_cost --keyword "cloud cost optimization"

# Intent and priority for a keyword export (columns: keyword, volume, difficulty)
python3 scripts/keyword_analyzer.py --keywords assets/flawed_keywords.csv
```

Real output of the first command (excerpt):

```
Read assets/flawed_article.md: 73 words, 2 H1, 0 H2, 0 links, 1 images

1. single_h1
   found: 2 H1 headings: ['Cloud stuff', 'Another heading']
   rule:  exactly 1 H1 (convention)
   fix:   Keep one H1 that names the page topic; demote the others to H2.
...
FIX 7 issues
```

Priority in `keyword_analyzer.py` is assigned only when both volume and difficulty are in the file (High: volume >= 500 and KD <= 40; Low: volume < 100 or KD > 60; heuristic bands). Otherwise the keyword is `unscored`; the tool never guesses missing data. Intent is a word-pattern heuristic; terms with no intent word are `unclassified`.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | No findings (`PASS`) |
| 1 | Findings to act on (`FIX n issues`) |
| 2 | Unusable input: missing or empty file, under 50 words, no keyword column, no title or URL (one-line message) |

Samples for every tool are in `assets/` (`sample_*` exit 0, `flawed_*` exit 1, `malformed_*` exit 2); `assets/contract.json` lists the runs.
