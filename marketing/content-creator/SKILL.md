---
name: content-creator
description: >
  Create and check marketing content: an SEO checker that reads the real title and
  meta description (HTML or markdown front matter) and writes corrected tags, a
  brand voice profiler that cites the sentences behind each score and rewrites
  off-voice ones, and content frameworks. Use when writing or editing blog posts,
  fixing on-page SEO of an article, or checking that copy matches a brand voice.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: marketing
  domain: content-marketing
  updated: 2025-10-20
  python-tools: brand_voice_analyzer.py, seo_optimizer.py
  tech-stack: SEO, social-media-platforms
  tags:
    - content-marketing
    - seo
    - brand-voice
    - blog
    - social-media
---
# Content Creator

Professional-grade brand voice analysis, SEO optimization, and platform-specific content frameworks.

---

## Table of Contents

- [Keywords](#keywords)
- [Quick Start](#quick-start)
- [Core Workflows](#core-workflows)
- [Tools](#tools)
- [Reference Guides](#reference-guides)
- [Best Practices](#best-practices)
- [Integration Points](#integration-points)

---

## Keywords

content creation, blog posts, SEO, brand voice, social media, content calendar, marketing content, content strategy, content marketing, brand consistency, content optimization, social media marketing, content planning, blog writing, content frameworks, brand guidelines, social media strategy

---

## Clarify First

Before creating the content, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Primary keyword & topic:** the search target and angle (drives SEO optimization and blog structure).
- **Content type & platform:** blog post, LinkedIn, X, Instagram (selects the framework template and length).
- **Brand voice:** archetype + formality/tone, or sample content to baseline against (keeps voice consistent across pieces).
- **Target audience:** who they are and their expertise level (sets readability target and messaging).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

### Brand Voice Development

1. Run `scripts/brand_voice_analyzer.py` on existing content to establish baseline
2. Review `references/brand_guidelines.md` to select voice attributes
3. Apply chosen voice consistently across all content

### Blog Content Creation

1. Choose template from `references/content_frameworks.md`
2. Research keywords for topic
3. Write content following template structure
4. Run `python3 scripts/seo_optimizer.py <file> "<primary keyword>"` and apply the fixes
5. Apply recommendations before publishing

### Social Media Content

1. Review platform best practices in `references/social_media_optimization.md`
2. Use appropriate template from `references/content_frameworks.md`
3. Optimize based on platform-specific guidelines
4. Schedule using `assets/content_calendar_template.md`

---

## Core Workflows

### Workflow 1: Establish Brand Voice (First Time Setup)

For new brands or clients:

**Step 1: Analyze Existing Content (if available)**

```bash
python3 scripts/brand_voice_analyzer.py existing_content.md
```

**Step 2: Define Voice Attributes**

- Review brand personality archetypes in `references/brand_guidelines.md`
- Select primary and secondary archetypes
- Choose 3-5 tone attributes
- Document in brand guidelines

**Step 3: Create Voice Sample**

- Write 3 sample pieces in chosen voice
- Test consistency using analyzer
- Refine based on results

### Workflow 2: Create SEO-Optimized Blog Posts

**Step 1: Keyword Research**

- Identify primary keyword (search volume 500-5000/month)
- Find 3-5 secondary keywords
- List 10-15 LSI keywords

**Step 2: Content Structure**

- Use blog template from `references/content_frameworks.md`
- Include keyword in title, first paragraph, and 2-3 H2s
- Aim for 1,500-2,500 words for comprehensive coverage

**Step 3: Optimization Check**

```bash
python3 scripts/seo_optimizer.py blog_post.md "primary keyword" "secondary,keywords,list"
```

**Step 4: Apply SEO Recommendations**

- Paste the corrected title and meta description from the "Paste-ready meta" block
- Apply each finding's fix (H1, keyword placement, alt text, internal links)
- Re-run until the verdict is `PASS`

### Workflow 3: Create Social Media Content

**Step 1: Platform Selection**

- Identify primary platforms based on audience
- Review platform-specific guidelines in `references/social_media_optimization.md`

**Step 2: Content Adaptation**

- Start with blog post or core message
- Use repurposing matrix from `references/content_frameworks.md`
- Adapt for each platform following templates

**Step 3: Optimization Checklist**

- Platform-appropriate length
- Optimal posting time
- Correct image dimensions
- Platform-specific hashtags
- Engagement elements (polls, questions)

### Workflow 4: Plan Content Calendar

**Step 1: Monthly Planning**

- Copy `assets/content_calendar_template.md`
- Set monthly goals and KPIs
- Identify key campaigns/themes

**Step 2: Weekly Distribution**

- Follow 40/25/25/10 content pillar ratio
- Balance platforms throughout week
- Align with optimal posting times

**Step 3: Batch Creation**

- Create all weekly content in one session
- Maintain consistent voice across pieces
- Prepare all visual assets together

---

## Tools

Two stdlib-only tools share a parser (`scripts/content_parse.py`) for markdown with YAML front matter, HTML and plain text. Both take `--format text|json` (`--json` still works) and exit `0` clean, `1` findings, `2` unusable input.

### SEO Optimizer (`scripts/seo_optimizer.py`)

```bash
python3 scripts/seo_optimizer.py assets/flawed_article.md "reconcile stripe payouts"
python3 scripts/seo_optimizer.py page.html --keyword "reconcile stripe payouts" --secondary "payout report,stripe fees" --format json
```

Reads the real meta description: `<meta name="description" content="...">` in HTML (any attribute case or order), or `description:` (also `meta_description`, `excerpt`, `summary`, folded `>` values) in front matter. Length is counted in characters after decoding entities. It then checks the title, H1 (missing or duplicate), keyword count, density and placement (first 100 words, H1), secondary keywords, body length, long paragraphs, images without alt and internal links. Each finding quotes the input and gives one corrected value that meets every rule at once; the output ends with a paste-ready meta block in the input's own format (front matter or HTML tags).

Thresholds are heuristics, not published limits: titles 30-60 characters and descriptions 70-160 (search engines truncate by pixel width), density above 3% with 3+ uses reads as stuffing, under 300 body words is thin for an article. There is no 0-100 score.

```
$ python3 scripts/seo_optimizer.py assets/flawed_article.md "reconcile stripe payouts"
FIX 6 issues
Read assets/flawed_article.md (markdown): 95 body words, 3 headings (1 H1), 1 images, 0 links (0 internal)
...
1. [medium] meta-description (line 3)
   Quote: Stripe payouts never match your bank feed on the first try. This guide shows ...
   Why:   200 characters; over 160 it is usually cut off in results (heuristic, pixel-based); does not contain the keyword 'reconcile stripe payouts'
   Fix:   Replace with (85 chars): description: "Reconcile Stripe payouts: Stripe payouts never match your bank feed on the first try."
```

### Brand Voice Analyzer (`scripts/brand_voice_analyzer.py`)

```bash
python3 scripts/brand_voice_analyzer.py assets/flawed_voice.md
python3 scripts/brand_voice_analyzer.py post.md --target casual --format json
python3 scripts/brand_voice_analyzer.py post.md json        # legacy positional format still works
```

Profiles formality (0 casual, 50 neutral, 100 formal, from formal vs casual markers), reader focus (you/your vs we/our), readability (Flesch Reading Ease, Flesch 1948) and passive voice. Every score lists the sentences that drive it, with line numbers and the markers found. Findings, each with a rewrite: off-register sentences (against `--target`, or the minority register when the text mixes both), buzzwords, sentences over 30 words, passive voice above 20% of sentences ("Reports are generated by the system every night." becomes "The system generated reports every night."), and Flesch under 30. Thresholds other than Flesch's bands are internal heuristics.

### Exit codes

| Script | 0 | 1 | 2 |
|---|---|---|---|
| `seo_optimizer.py` | no findings | any finding above | missing, unreadable or binary file; under 30 words; mostly non-words |
| `brand_voice_analyzer.py` | no findings | any finding above | as above |

### Samples

| File | seo_optimizer | brand_voice_analyzer |
|---|---|---|
| `assets/sample_article.md` | 0 | 0 |
| `assets/flawed_article.md` (200-char description, 107-char title, stuffing, image without alt) | 1 | - |
| `assets/flawed_page.html` (12-char `<META NAME="Description">`, two H1s) | 1 | - |
| `assets/flawed_voice.md` (mixed register, buzzwords, passive) | - | 1 |
| `assets/malformed_article.md` (non-words) | 2 | 2 |

`assets/contract.json` lists the runs. `examples/` holds two walkthroughs of real runs.

---

## Reference Guides

### When to Use Each Reference

**references/brand_guidelines.md**

- Setting up new brand voice
- Ensuring consistency across content
- Training new team members
- Resolving voice/tone questions

**references/content_frameworks.md**

- Starting any new content piece
- Structuring different content types
- Creating content templates
- Planning content repurposing

**references/social_media_optimization.md**

- Platform-specific optimization
- Hashtag strategy development
- Understanding algorithm factors
- Setting up analytics tracking

**references/analytics_guide.md**

- Tracking content performance
- Setting up measurement frameworks
- Creating performance reports
- Attribution modeling

---

## Best Practices

### Content Creation Process

1. Start with audience need/pain point
2. Research before writing
3. Create outline using templates
4. Write first draft without editing
5. Optimize for SEO
6. Edit for brand voice
7. Proofread and fact-check
8. Optimize for platform
9. Schedule strategically

### Quality Indicators

- `seo_optimizer.py` verdict is PASS
- Readability appropriate for audience
- Consistent brand voice throughout
- Clear value proposition
- Actionable takeaways
- Proper visual formatting
- Platform-optimized

### Common Pitfalls to Avoid

- Writing before researching keywords
- Ignoring platform-specific requirements
- Inconsistent brand voice
- Over-optimizing for SEO (keyword stuffing)
- Missing clear CTAs
- Publishing without proofreading
- Ignoring analytics feedback

---

## Integration Points

This skill works best with:

- **Analytics platforms** - Google Analytics, social media insights for tracking (see `references/analytics_guide.md`)
- **SEO tools** - For keyword research and competitive analysis
- **Design tools** - Canva, Figma for visual content
- **Scheduling platforms** - Buffer, Hootsuite for content distribution
- **Email marketing systems** - For newsletter content campaigns

---

## Troubleshooting

| Problem | Likely Cause | Solution |
|---------|-------------|----------|
| `seo_optimizer.py` reports "no meta description" but the CMS has one | The CMS injects it at render time; the file you checked is the source | Run the tool on the rendered HTML (save the page source), or add `description:` to the front matter |
| Description fix is shorter than you want | The tool cuts at a sentence end so the snippet never stops mid-phrase | Edit the suggested text; keep it 70-160 characters and keep the keyword |
| Keyword density finding on a short page | 3+ uses in a short text push density over 3% | Use the related terms the finding lists instead of repeating the keyword |
| Brand voice formality flips between pieces | Different authors, no shared target | Run with `--target formal|neutral|casual` on every piece; the off-register sentences come back with rewrites |
| Content ranks then drops | Thin content or no first-hand experience | Add original data, worked examples and an author byline; see `references/content_frameworks.md` |
| Social posts underperform despite a good article | Copy pasted without platform adaptation | Use the repurposing matrix in `references/content_frameworks.md` and `references/social_media_optimization.md` |

---

## Success Criteria

- `seo_optimizer.py` returns `PASS` for the target keyword on every published article.
- `brand_voice_analyzer.py --target <voice>` returns `PASS`, or every remaining finding is a deliberate exception.
- The keyword is in the title, the H1 and the first 100 words; the description is 70-160 characters and contains it (heuristics, see Tools).
- Every image has alt text that describes it.
- Readability: Flesch Reading Ease 60-70 suits a general audience (Flesch's "standard" band); technical B2B content can sit lower.

---

## Scope & Limitations

**In Scope:**
- Brand voice analysis: formality, reader focus, readability (Flesch Reading Ease), passive voice, each with the sentences that drive it; rewrites for off-voice sentences
- SEO content checks: real title and meta description (HTML and front matter), headings, keyword placement and density, alt text, internal links; corrected tags as output
- Content framework guidance via reference documents (blog templates, social media formats, email structures)
- Content calendar planning and platform-specific optimization guidance

**Out of Scope:**
- AI content generation (this skill analyzes and optimizes content, it does not generate it)
- Keyword research and search volume data (use dedicated SEO tools like Ahrefs, SEMrush, or Moz, or the app-store-optimization skill for mobile)
- Image or video creation and optimization (use design tools like Canva or Figma)
- Social media scheduling and publishing (use Buffer, Hootsuite, or native platform tools)
- Backlink analysis and link building (requires external SEO tools)
- Real-time SERP tracking or rank monitoring
- AI content detection scoring (Google does not penalize AI content by detection alone; focus on quality signals instead)

---
