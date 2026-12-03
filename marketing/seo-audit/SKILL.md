---
name: seo-audit
description: >
  Technical SEO auditing: crawlability, indexation, Core Web Vitals, on-page
  and content quality, with an 85-point checklist, remediation plans, and tools
  that print the exact tag, sitemap entry or redirect row to change and its
  corrected version. Use when auditing a site or page for technical SEO,
  diagnosing indexation problems, or checking a sitemap or redirect map.
license: MIT + Commons Clause
metadata:
  version: 1.1.0
  author: borghei
  category: marketing-growth
  domain: seo
  updated: 2026-06-15
  tags:
    - seo
    - audit
    - technical-seo
    - core-web-vitals
    - indexation
    - crawl-analysis
---
# SEO Audit

Production-grade SEO audit framework with an 85-point checklist across 8 dimensions, severity-weighted scoring, automated diagnostic workflows, and prioritized remediation plans. Covers technical SEO, on-page optimization, content quality, competitive positioning, and migration readiness.

## Core Capabilities

- **85-point checklist across 8 dimensions** — crawlability, indexation, Core Web Vitals, on-page, content quality, infrastructure, off-page, analytics
- **Severity-weighted scoring** — Critical/High/Medium/Low multipliers roll up to an A–F health grade
- **Diagnostic deep dives** — CWV optimization stacks, indexation gap analysis, traffic-drop decision tree, cannibalization & intent matching, E-E-A-T and AI-content detection
- **Competitive gap analysis** — your site vs. 3 competitors across technical and content dimensions
- **Prioritized remediation** — P0–P4 priority framework, fix-list template, and migration checklists

## When to Use

Pick the operating mode that matches the situation:

- **Full Site Audit** — comprehensive audit across all 8 dimensions; use for initial assessment or annual reviews.
- **Focused Audit** — single-dimension deep dive when the problem area is already identified (e.g., failing Core Web Vitals, indexation issues).
- **Pre-Migration Audit** — for planned URL changes, platform switches, or redesigns; establishes baseline and redirect mapping.
- **Traffic Drop Diagnosis** — emergency diagnostic when organic traffic drops; follows the traffic-drop decision tree to isolate cause.

## Clarify First

Before auditing, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Audit mode:** full site, single-dimension focused, pre-migration, or traffic-drop diagnosis — sets scope and which of the 8 dimensions to run.
- **Site URL + available data:** GSC, analytics, and crawl exports on hand — determines what can be verified vs. assumed in the findings.
- **Primary symptom or goal:** e.g. ranking drop, indexation gap, failing Core Web Vitals — focuses the diagnostic deep-dives and remediation priority.
- **Competitor set:** the 3 sites to benchmark against — drives the competitive gap analysis.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

```bash
# Tag-level audit of saved HTML pages (title, description, robots, canonical, H1, alt, JSON-LD, lang, viewport)
python3 scripts/page_auditor.py assets/flawed_page.html --url https://ledgerline.com/guides/reconcile-stripe-payouts

# Content quality of an article or saved page (keyword placement, headings, thin text, byline/date, sources, filler)
python3 scripts/content_scorer.py assets/flawed_article.md --keyword "stripe payouts"

# Sitemap protocol and hygiene
python3 scripts/sitemap_analyzer.py --file assets/flawed_sitemap.xml

# Redirect map exported from a crawler or server config (offline), or live URLs (network)
python3 scripts/redirect_checker.py --map assets/flawed_redirects.csv
python3 scripts/redirect_checker.py --url https://example.com/old-page
```

All four are standard-library only and take `--format text|json` (`--json` still works). Each finding names the rule, quotes what was found (the tag with its line number, the sitemap element, the redirect row) and gives the corrected version to paste. Nothing is scored 0-100; findings are ranked critical, high, medium, low.

| Script | Reads | Checks |
|---|---|---|
| `page_auditor.py` | one or more saved `.html` files; `--url` = live address | `<title>` missing/empty/duplicate/length, meta description, robots `noindex`/`nofollow`, canonical missing/relative/duplicate/on another host (staging, preview and CDN hosts flagged even without `--url`), H1 missing or duplicate, `<img>` without `alt`, JSON-LD that does not parse (auto-repairs trailing commas, quotes, missing commas and prints the corrected block), missing `@context`/`@type`, `<html lang>`, viewport |
| `content_scorer.py` | markdown (front matter allowed) or HTML; `--keyword`, `--min-words` (default 300) | keyword absent/late/not in H1/stuffed, H1 count, skipped heading levels, thin text, 150+ word paragraphs, author and date (meta, JSON-LD, front matter or visible byline), statistics with no source link, AI filler words and hedge phrases with a rewritten sentence |
| `sitemap_analyzer.py` | `--file` XML (or `--sitemap` URL, network); `--today` pins the date | duplicates, relative URLs, other hosts, http entries, parameterised URLs, invalid/future `lastmod` (non-W3C dates converted when unambiguous), invalid `changefreq`/`priority`, 50,000-URL and 50 MB limits (sitemaps.org protocol) |
| `redirect_checker.py` | `--map` CSV `source,status,target` (offline); `--url`/`--file` live (network), `--patterns-only` for no network | chains (prints the one-hop row), loops, 302/307 for permanent moves, redirects to 4xx/5xx, https to http, mixed-case targets; prints the corrected map |

Thresholds without a named source are heuristics: title 30-60 and description 70-160 characters (engines truncate by pixel width), keyword density over 3% with 3+ uses, 3+ filler words per 1,000.

Real run (excerpt):

```
$ python3 scripts/page_auditor.py assets/flawed_page.html --url https://ledgerline.com/guides/reconcile-stripe-payouts
FIX 8 issues
Read assets/flawed_page.html: 0 title, 1 description, 1 canonical, 2 H1, 3 images, 1 JSON-LD block(s), 59 words; page host: ledgerline.com
1. [critical] noindex (line 6)
   Tag:       <meta name="robots" content="noindex, nofollow">
   Why:       tells search engines not to index this page
   Change to: <meta name="robots" content="index, follow">
2. [critical] canonical-other-host (line 8)
   Tag:       <link rel="canonical" href="https://staging.ledgerline-cdn.net/guides/reconcile-stripe-payouts">
   Change to: <link rel="canonical" href="https://ledgerline.com/guides/reconcile-stripe-payouts">
...
4. [high] jsonld-invalid (line 15)
   Tag:       "datePublished": "2026-10-02",
   Why:       JSON-LD does not parse (Illegal trailing comma before end of object at line 15); engines ignore the whole block
```

### Exit codes

| Script | 0 | 1 | 2 |
|---|---|---|---|
| `page_auditor.py` | no findings | any finding | file missing, binary, or not HTML |
| `content_scorer.py` | no findings | any finding | file missing or binary; under 30 words of text; mostly non-words |
| `sitemap_analyzer.py` | no findings | any finding | file missing or unfetchable, XML does not parse, root not `<urlset>`/`<sitemapindex>`, no `<loc>` |
| `redirect_checker.py` | no findings | any finding | map missing or without valid rows; no URLs; every live URL unreachable |

### Samples

`assets/sample_*` exit 0, `assets/flawed_*` exit 1, `assets/malformed_*` exit 2. `flawed_page.html` is a real-world-shaped page: no title, two H1s, `noindex`, canonical on a staging CDN host, two images without alt, JSON-LD with a trailing comma, no `lang`. `assets/contract.json` lists every run.

## References

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/audit-checklist.md](references/audit-checklist.md)** — initial scoping questions, the full 85-point checklist across all 8 dimensions, and the severity-weighted scoring formula. Read when starting an audit or scoring results.
- **[references/diagnostics-and-analysis.md](references/diagnostics-and-analysis.md)** — Core Web Vitals optimization stacks, indexation gap analysis, traffic-drop decision tree, cannibalization/intent scoring, AI-content & E-E-A-T detection, competitive gap framework. Read when diagnosing a specific problem area.
- **[references/remediation-and-migration.md](references/remediation-and-migration.md)** — migration checklist (pre/during/post), P0–P4 remediation framework and plan template, output artifacts, troubleshooting table, and success criteria. Read when turning findings into an action plan.

## Scope & Limitations

**In scope:** technical SEO across all 8 audit dimensions, severity-weighted scoring with prioritized remediation, traffic-drop diagnosis, competitive gap analysis, pre/post-migration checklists, AI content quality detection.

**Out of scope:** content creation or rewriting (use Content Creator), structured data implementation (use Schema Markup), site architecture redesign (use Site Architecture), link building execution, paid search audits, server/CDN provisioning.

**Known limitations:** field CWV data requires sufficient traffic for CrUX; off-page signals need third-party tools (Ahrefs, SEMrush); AI Overview impact on CTR varies by query type; ranking systems change often, so findings are point-in-time.

## Integration Points

- **AI SEO** — run after audit to optimize for AI search citation alongside traditional findings.
- **Schema Markup** — use when audit reveals missing or broken structured data opportunities.
- **Site Architecture** — use when audit uncovers structural issues requiring architectural redesign.
- **Content Humanizer** — use when audit flags AI content detection signals on key pages.
- **Content Strategy / programmatic-seo** — use when audit reveals content gaps or keyword-gap clusters addressable at scale.
