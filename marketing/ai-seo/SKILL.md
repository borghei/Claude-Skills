---
name: ai-seo
description: >
  Optimize content to rank in AI search engines (AI Overviews, Perplexity,
  ChatGPT) via generative engine optimization (GEO), citability audits, and
  schema markup. Use when optimizing for AI search, generative search, or LLM
  visibility, when auditing a page for AI citability, when checking which
  passage answers a query, or when classifying keywords by intent for AI answers.
license: MIT
metadata:
  version: 1.0.0
  author: borghei
  category: marketing
  domain: seo
  updated: 2026-09-21
  tags:
    - ai-search
    - geo
    - ai-overviews
    - citability
    - schema-markup
---
# AI SEO

Generative engine optimization (GEO) for getting cited by AI search platforms — not just ranked in traditional results.

---

## Table of Contents

- [Keywords](#keywords)
- [Quick Start](#quick-start)
- [How AI Search Differs from Traditional SEO](#how-ai-search-differs-from-traditional-seo)
- [The Three Pillars of AI Citability](#the-three-pillars-of-ai-citability)
- [Core Workflows](#core-workflows)
- [Content Patterns, Schema, and Bot Access](#content-patterns-schema-and-bot-access)
- [Monitoring and Tracking](#monitoring-and-tracking)
- [Best Practices](#best-practices)
- [Anti-Patterns](#anti-patterns)
- [Integration Points](#integration-points)

---

## Keywords

AI SEO, generative engine optimization, GEO, AI overviews, Google SGE, ChatGPT citations, Perplexity SEO, Claude citations, AI search optimization, semantic search, entity optimization, LLM visibility, AI-generated answers, structured data, schema markup, content extractability, AI citability, GPTBot, PerplexityBot, ClaudeBot, answer engine optimization

---

## Clarify First

Before optimizing, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Target queries:** the questions you want to be cited for (drives which pages to optimize and the extractable blocks to add).
- **Target AI platform(s):** Perplexity / ChatGPT / Google AI Overviews / Claude (crawling, indexing, and citation behavior differ per platform).
- **Brand/entity name:** exact wording to track (drives citation testing and entity optimization).
- **The page/content to optimize:** the URL or draft being restructured (drives extractability scoring + schema selection).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

### Run an AI Visibility Audit

1. Check robots.txt for AI bot access — the search/retrieval crawlers first (OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot), then the training crawlers (GPTBot, ClaudeBot, Google-Extended)
2. Test top 10 target queries on Perplexity, ChatGPT, and Google AI Overviews
3. Document which queries cite you, which cite competitors, and what content format wins
4. Score key pages against the Extractability Checklist
5. Prioritize pages with highest gap between search volume and current AI citation presence

### Optimize a Page for AI Citation

1. Add a clear definition block in the first 200 words for informational queries
2. Structure content with self-contained H2 sections that can be extracted independently
3. Add numbered steps for process queries, comparison tables for "X vs Y" queries
4. Replace all vague claims with attributed statistics ("According to [Source], [Year]")
5. Implement schema that matches the page type (Article, Product, Organization, BreadcrumbList) — for accurate entity understanding, not as an AI-citation shortcut (Google states no special schema is needed for AI features)
6. Verify AI bots are allowed in robots.txt

---

## How AI Search Differs from Traditional SEO

### The Fundamental Shift

Traditional SEO gets your page ranked. AI SEO gets your content cited. These are different optimization targets.

| Dimension | Traditional SEO | AI SEO |
|-----------|----------------|--------|
| Goal | Rank on page 1 | Get cited in AI-generated answers |
| Success metric | Click-through rate | Citation frequency |
| Content priority | Keyword density | Answer extractability |
| Authority signal | Backlinks + domain authority | Backlinks + answer quality + attribution |
| User interaction | User clicks your link | AI extracts your answer; user may never visit |
| Content format | Long-form comprehensive | Self-contained extractable blocks |
| Optimization unit | The page | The paragraph or section |

### What Carries Over from Traditional SEO

- Domain authority still matters. AI systems prefer credible sources.
- Backlinks still signal trust and expertise.
- Technical SEO fundamentals (page speed, mobile-friendly, clean HTML) still apply.
- Quality content with original insights still wins.

### What Changes

- Keyword density matters less than answer clarity and directness
- Page-level optimization expands to section-level and paragraph-level optimization
- Internal linking serves discoverability for AI crawlers, not just PageRank flow
- Structured data helps machines disambiguate entities and page type, but it is not a gate: Google states there is no special schema.org markup required to appear in AI Overviews or AI Mode (as of September 2026)

---

## The Three Pillars of AI Citability

### Pillar 1: Structure (Extractable)

AI systems pull content in chunks. They find the paragraph, list, or definition that directly answers a query and extract it. Your content must be structured so answers are self-contained.

**Extractability requirements:**
- Definition blocks for "what is X" queries — tight, 1-2 sentence definitions in the first 200 words
- Numbered steps for "how to do X" queries — verb-first, self-contained steps
- Comparison tables for "X vs Y" queries — clean table format with headers
- FAQ blocks for question-based queries — explicit Q&A pairs
- Statistics with full attribution for data-oriented queries

**Anti-patterns that kill extractability:**
- Burying the answer in paragraph 8 of a 4,000-word essay
- Requiring context from previous sections to understand any individual section
- Using narrative prose for comparisons that should be tables
- Placing key definitions only in the conclusion

### Pillar 2: Authority (Citable)

AI systems do not just extract the most relevant answer — they extract the most credible one.

**Authority signals in the AI era:**
- **Domain authority** — High-DA domains get preferential citation
- **Author attribution** — Named authors with credentials outperform anonymous pages
- **Citation chains** — Your content cites credible sources, making you credible in turn
- **Recency** — AI systems prefer current information for time-sensitive queries
- **Original data** — Proprietary research, surveys, and studies get cited more because AI cannot find this data elsewhere
- **Consistent entity presence** — Your brand appears across authoritative sources as an entity

### Pillar 3: Presence (Discoverable)

AI systems must be able to find and index your content.

**Technical requirements:**
- AI crawlers allowed in robots.txt
- Fast page load and clean HTML
- No JavaScript-only rendering for important content
- Schema markup for content type classification
- Proper canonical signals
- HTTPS with valid certificates

---

## Core Workflows

### Workflow 1: AI Visibility Audit

**Step 1: Bot Access Verification**

Check robots.txt for AI crawler permissions:

```
# Search / retrieval crawlers — blocking these removes you from that platform's AI answers:
Googlebot         # Google Search, incl. AI Overviews and AI Mode
OAI-SearchBot     # ChatGPT search
Claude-SearchBot  # Claude search
PerplexityBot     # Perplexity search
# Training crawlers — blocking these does NOT remove you from AI search answers:
GPTBot            # OpenAI model training
ClaudeBot         # Anthropic model training
Google-Extended   # Gemini training + grounding (not AI Overviews / AI Mode)
Applebot-Extended # Apple Intelligence training
```

If a search/retrieval crawler is blocked, that is the single highest priority fix — zero visibility on that platform until resolved. A blocked training crawler is a policy choice, not a visibility bug. See [Bot Access Configuration](#content-patterns-schema-and-bot-access) for the full matrix.

**Step 2: Citation Testing**

Test top 10 target queries on each platform:

| Platform | How to Test | What to Record |
|----------|-------------|----------------|
| Perplexity | Search at perplexity.ai, check Sources panel | Cited? Which competitors cited? Content format winning? |
| ChatGPT | Web browsing enabled, check citations | Same |
| Google AI Overviews | Google query, check AI Overview panel | Same |
| Microsoft Copilot | Search at copilot.microsoft.com, check source cards | Same |
| Claude | Web search enabled queries | Same |

**Step 3: Content Extractability Scoring**

Score each key page (0-7):

- [ ] Clear definition of core concept in first 200 words
- [ ] Numbered lists or step-by-step sections for process queries
- [ ] FAQ section with direct Q&A pairs
- [ ] Statistics cited with source name and year
- [ ] Comparisons in table format (not narrative)
- [ ] H1 phrased as an answer or direct statement
- [ ] Valid schema markup matching the page type (Article, Product, Organization, BreadcrumbList)

Interpretation: 0-3 = needs major restructuring. 4-5 = good baseline. 6-7 = strong.

**Step 4: Competitive Citation Analysis**

For each target query, document:
- Who is currently being cited (top 3 sources per platform)
- What content format wins (definition, list, table, quote)
- What your content lacks that cited competitors provide
- Where you have unique data or expertise competitors lack

### Workflow 2: Page Optimization for AI Citation

**Step 1: Lead with the Answer**

The first paragraph must contain the core answer to the target query. No preamble, no context-setting, no "In today's landscape..." openers.

**Step 2: Structure Self-Contained Sections**

Every H2 section must be answerable as a standalone excerpt:
- Each section opens with its main point
- Each section contains its own evidence
- No section requires reading previous sections to be understood
- Each section could be quoted out of context and still make sense

**Step 3: Add Extractable Content Blocks**

Insert 2-3 of these per key page:
- Definition block (first 200 words)
- Numbered how-to steps (5-10 max, verb-first)
- Comparison table (clean headers, structured data)
- FAQ pairs (question matches natural language query)
- Attributed statistics ("According to [Source] ([Year]), X% of...")
- Expert quote block ("[Name], [Role at Organization]: '[quote]'")

**Step 4: Replace Vague with Specific**

Find and replace every vague claim:
- "Many companies" → name the companies or cite the count
- "Studies show" → name the study, organization, and year
- "Significantly improved" → state the percentage improvement
- "Leading brands" → name at least one
- "Experts say" → name the expert with credentials

**Step 5: Add Schema Markup**

Implement JSON-LD in the page head:

| Content Type | Schema | Impact (as of September 2026) |
|-------------|--------|--------|
| Articles and posts | Article | Medium — Article rich result + clear author/date signals |
| Product pages | Product (+ Review snippet) | Medium — Product rich results; product comparison queries |
| Company pages | Organization | Medium — entity authority, logo/knowledge panel signals |
| All pages | BreadcrumbList | Low-Medium — Breadcrumb rich result, site hierarchy |
| Author pages | Person / ProfilePage | Low-Medium — author credibility signal |
| FAQ sections | FAQPage | Low — FAQ rich results removed from Google Search (May 2026); valid vocabulary, no Google search feature |
| Step-by-step guides | HowTo | Low — HowTo rich results removed from Google Search (2023); no Google search feature |

The visible on-page structure (Q&A headings, numbered steps) is what AI systems extract. Google states no special schema is required for AI features — do not sell FAQPage/HowTo markup as an AI-citation lever.

### Workflow 3: Entity Optimization

**Step 1: Define Your Entity**

Ensure your brand exists as a recognized entity across the web:
- Wikipedia or Wikidata presence
- Google Knowledge Panel
- Consistent NAP (name, address, phone) across citations
- Structured About page with Organization schema

**Step 2: Build Entity Associations**

Connect your entity to relevant topics:
- Publish original research on topics you want to be cited for
- Get mentioned (with links) on authoritative sites in your domain
- Contribute expert quotes to industry publications
- Maintain active presence on platforms AI systems index

**Step 3: Strengthen the Citation Chain**

Create a network of credible references:
- Your content cites authoritative sources
- Authoritative sources cite your content
- Your author pages link to credentials and publications
- Your brand appears in industry roundups and comparisons

---

## Content Patterns, Schema, and Bot Access

Definition blocks, numbered steps, comparison tables, FAQ blocks, attributed statistics, expert quotes, JSON-LD schema examples, the AI crawler matrix and the robots.txt template live in [references/patterns-schema-and-bot-access.md](references/patterns-schema-and-bot-access.md). Read it when writing a page or editing robots.txt. The three crawler rules to remember: search/retrieval crawlers decide AI-answer visibility; training crawlers do not; Google AI Overviews use Googlebot.

---

## Monitoring and Tracking

### Weekly Citation Tracking (20 minutes/week)

Test top 10 target queries on Perplexity and ChatGPT:
- Were you cited? (yes/no)
- Citation rank (1st source, 2nd, 3rd)
- What text was used from your content?
- Any new competitors appearing?

### Google Search Console for AI Overviews and AI Mode

There is no "AI Overviews" search-type filter in the Performance report. Clicks and impressions from AI Overviews and AI Mode are counted inside the standard **Web** search type, blended with regular results ([AI features and your website](https://developers.google.com/search/docs/appearance/ai-features)).

As of September 2026, Search Console also has a dedicated **Generative AI performance report** (announced June 2026, rolled out to all sites by August 31, 2026; sites need enough impressions to see data) ([announcement](https://developers.google.com/search/blog/2026/06/gen-ai-performance-reports), [help](https://support.google.com/webmasters/answer/16984139)):
- Impressions only — no click data — for links to your site shown in AI Overviews and AI Mode
- Group by page, country, device, and date to see which pages get surfaced most
- Standard Performance-report limits apply (1,000-row cap, preliminary recent data)

For clicks, use the Web search type in the Performance report plus landing-page analytics; AI-feature clicks cannot be isolated there.

### Monthly Monitoring Checklist

| Signal | What to Check | Tool |
|--------|---------------|------|
| Perplexity citations | Top 10 queries | Manual testing |
| ChatGPT citations | Top 10 queries | Manual testing |
| Google AI Overviews / AI Mode | Impressions (Generative AI report); clicks only blended into Web search type | Google Search Console |
| Copilot citations | Top 5 queries | Manual testing |
| AI bot crawl activity | Crawl frequency and pages | Server logs / Cloudflare |
| Competitor citations | Who is getting cited for your queries | Manual testing |
| Content freshness | Date signals on key pages | Content audit |

### When Citations Drop

Diagnostic checklist when you lose a citation:
1. Did robots.txt change? (Check for accidental AI bot blocks)
2. Did a competitor publish more extractable content?
3. Did your page structure change? (Restructuring can break citation patterns)
4. Did your domain authority drop? (Check backlink profile)
5. Did the query intent shift? (AI systems may reinterpret the query)

---

## Best Practices

1. **Optimize at the section level, not just the page level** — AI extracts paragraphs and sections, not entire pages. Every H2 block should be independently citable.

2. **Lead with the answer, always** — The first 200 words determine whether AI systems find your content useful. Put the answer there.

3. **Attribute everything** — Unattributed statistics, unnamed experts, and sourceless claims reduce your citability. Name names.

4. **Update quarterly** — AI systems prefer recent content. Update publish dates and refresh data points every 90 days.

5. **Build entity presence** — The stronger your brand's entity recognition across the web, the more AI systems trust and cite you.

6. **Do not choose between traditional SEO and AI SEO** — They are complementary. Many optimization signals overlap. Run both.

7. **Test on multiple platforms** — A page cited on Perplexity may not be cited on ChatGPT. Optimize for the platforms your audience uses.

8. **Monitor competitors monthly** — Track who gets cited for your target queries and study what content patterns they use.

9. **Avoid JavaScript-rendered content for key answers** — AI crawlers may not execute JavaScript. Ensure important content is in the initial HTML.

10. **Implement schema accurately, not as a hack** — Article, Product, Organization, and BreadcrumbList markup that matches visible content helps entity understanding. Google says no special schema is required for AI features, and FAQ/HowTo rich results no longer display.

---

## Anti-Patterns

### Burying the answer in prose
**Mistake:** The page answers the question in paragraph six, after background and brand story.
**Why it happens:** It was written the way long-form SEO content used to be written, for a reader who scrolls.
**Instead:** AI systems extract sections, not pages. Put the answer in the first 200 words and make each H2 block citable on its own.

### Blocking AI crawlers without knowing it
**Mistake:** OAI-SearchBot or PerplexityBot is disallowed in robots.txt.
**Why it happens:** A CMS update or security plugin rewrote robots.txt, and nobody checks it after updates.
**Instead:** Audit robots.txt after every CMS or plugin change, and keep key answers in the initial HTML, because AI crawlers may not run JavaScript.

### Treating schema markup as a ranking trick
**Mistake:** FAQ or HowTo markup goes on every page in the hope of AI citations.
**Why it happens:** Rich-result tricks once worked for classic search.
**Instead:** Mark up what the page visibly contains (Article, Product, Organization, BreadcrumbList). Google says AI features need no special schema, and FAQ and HowTo rich results no longer display.

---

## Integration Points

- **SEO Specialist** — Use for traditional search ranking optimization. Run AI SEO and traditional SEO in parallel.
- **Content Production** — Use to create the underlying content before optimizing for AI citation.
- **Content Humanizer** — Use after writing. AI-sounding content performs worse in AI citations — AI systems prefer credible, human-sounding writing.
- **Content Strategy** — Use when deciding which topics and queries to target for AI visibility.
- **Marketing Analytics** — Use campaign analytics tools to track the business impact of AI citation traffic.

---

## Troubleshooting

| Problem | Likely Cause | Fix |
|---------|-------------|-----|
| Content not cited despite high DA | Poor extractability — answers buried in prose | Restructure with definition blocks, numbered steps, and FAQ pairs in first 200 words |
| Cited on Perplexity but not ChatGPT | Different crawling and indexing pipelines per platform | Verify bot access for all AI crawlers; test rendering without JavaScript |
| AI Overview shows competitor instead | Competitor has more extractable, better-attributed content | Audit competitor's cited content format and match or exceed specificity |
| Citation dropped after site update | Page restructure broke the extraction pattern AI was using | Compare old vs new page structure; restore extractable blocks |
| OAI-SearchBot / PerplexityBot blocked in robots.txt unknowingly | CMS update or security plugin overwrote robots.txt | Audit robots.txt after every CMS or plugin update; set up monitoring |
| Schema markup present but no rich results | Missing required fields or content-markup mismatch | Validate with Google Rich Results Test; ensure schema matches visible page content |
| AI cites your data but not your brand | Missing entity signals — no Organization schema or sameAs links | Implement Organization schema with sameAs to Wikidata, LinkedIn, and social profiles |

---

## Success Criteria

- **AI citation rate**: Achieve citation in 30%+ of target queries across Perplexity, ChatGPT, and Google AI Overviews within 90 days of optimization
- **Extractability score**: Score 6-7 out of 7 on the Content Extractability Scoring checklist for all key pages
- **Bot access**: Zero AI search/retrieval crawlers blocked in robots.txt (training crawlers per documented policy) — verified monthly with automated monitoring
- **Entity recognition**: Brand appears in Google Knowledge Panel and is recognized as an entity on Wikidata
- **Schema coverage**: 100% of content pages have JSON-LD schema matching the page type (e.g., Article, Product, Organization, BreadcrumbList) validated without errors
- **Freshness cadence**: All key pages updated within the last 90 days with current dateModified signals
- **CTR from AI Overviews**: Track organic CTR separately for queries where AI Overviews appear and hold it at or above your own pre-optimization baseline for those queries in Search Console

---

## Scope & Limitations

**In scope:**
- Optimizing content structure for AI extraction and citation
- Bot access configuration and monitoring
- Schema markup implementation for AI discoverability
- Entity optimization and Knowledge Graph presence
- Citation tracking across AI search platforms
- Content pattern design (definitions, steps, tables, FAQs)

**Out of scope:**
- Traditional organic ranking optimization (use SEO Specialist)
- Content creation from scratch (use Content Production)
- Paid search or paid AI placement strategies
- AI model training data licensing or opt-out negotiations
- Platform-specific API integrations for automated tracking
- Social media optimization for AI-adjacent platforms

**Known limitations:**
- AI citation tracking is largely manual — no standardized API exists across platforms
- Citation algorithms are opaque and change frequently without notice
- Blocking AI training while allowing citation works per vendor via separate user agents (OpenAI, Anthropic, Perplexity); Google AI Overviews / AI Mode use Googlebot, so appearance there is controlled in Search Console, not robots.txt
- User-initiated fetchers (`ChatGPT-User`, `Perplexity-User`) may not honor robots.txt
- AI summaries are reported to reduce clicks on traditional results (Pew Research Center, July 2025: users clicked a traditional result in 8% of visits with an AI summary vs. 15% without; Google reports overall organic click volume as relatively stable), and this cannot be fully mitigated

---

## Scripts

Three stdlib Python tools. Each reads your file or keywords, quotes what it found and gives a fix per finding. Thresholds are internal heuristics, not platform rules; no score or grade is shown because none could be validated.

```bash
# Citability audit of one page (Markdown or HTML)
python3 scripts/content_scorer.py assets/flawed_page.md

# Which passage best answers a query (term-overlap simulation)
python3 scripts/serp_simulator.py --content assets/sample_page.md --query "what is rightsizing"

# Intent and page format per keyword (CSV with keyword/query/term column, or one per line)
python3 scripts/keyword_analyzer.py --keywords assets/sample_keywords.csv --format json
```

All three accept `--format text|json` (`--json` is an alias) and `--input` for the file (`-` reads stdin).

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | No findings (`PASS`) |
| 1 | Findings to fix (`FIX n issues`); `keyword_analyzer.py` returns 1 when a keyword has no intent word and stays unclassified; `serp_simulator.py` returns 1 when no block contains at least half the query terms |
| 2 | Unusable input: missing, empty, too short (under 30 words for the audit, 20 for the simulator), non-UTF-8, or an empty keyword list. One-line `ERROR:` message on stderr |

### Real output

`python3 scripts/content_scorer.py assets/flawed_page.md` (excerpt):

```
Read assets/flawed_page.md: markdown, 94 words, 0 H2, 0 question headings, 0 numbered steps, 0 table rows

1. [extractability] faq_headings
   Found: 0 question-style H2/H3 headings
   Rule: at least 2 headings phrased as the question a user asks (heuristic)
   Fix: Rename a heading to a question, e.g. "## What is Our Platform?" and answer it in the next 40-60 words.
...
FIX 14 issues
```

`assets/sample_page.md` exits 0 with `PASS`. Samples and the runs the checker replays are in `assets/contract.json`.
