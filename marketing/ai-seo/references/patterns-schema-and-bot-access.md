## Content Patterns That Get Cited

### Pattern 1: Definition Block

```markdown
**[Term]** is [concise definition in 1-2 sentences]. [One sentence of context
explaining why it matters or how it differs from related concepts].
```

Place within the first 200 words. No hedging, no preamble.

### Pattern 2: Numbered Steps

Requirements for AI extraction:
- Steps are numbered (not bulleted)
- Each step starts with an action verb
- Each step is self-contained (could be quoted alone)
- 5-10 steps maximum (AI truncates longer lists)
- Each step has a brief explanation (1-2 sentences)

### Pattern 3: Comparison Table

Two-column or multi-column tables with clean headers:

```markdown
| Dimension | Option A | Option B |
|-----------|----------|----------|
| Price | $X/mo | $Y/mo |
| Key Feature | Description | Description |
| Best For | Use case | Use case |
```

### Pattern 4: FAQ Block

Explicit Q&A pairs. Questions should match natural language queries:

```markdown
### What is [topic]?
[Direct answer in 1-2 sentences.]

### How does [topic] work?
[Step-by-step explanation.]
```

The visible Q&A structure is what matters for extraction. FAQPage markup is optional — Google no longer shows FAQ rich results (removed May 2026).

### Pattern 5: Attributed Statistics

```markdown
According to [Source Name] ([Year]), X% of [population] [finding].
```

Complete attribution is critical. Unattributed statistics get deprioritized because AI cannot verify the source.

### Pattern 6: Expert Quote Block

```markdown
"[Quote]" — [Name], [Role] at [Organization]
```

Named experts with credentials produce citable units AI systems pick up.

---

## Schema Markup for AI Discovery

### Priority Implementations

Google states that no special schema.org markup is needed to appear in AI Overviews or AI Mode ([AI features and your website](https://developers.google.com/search/docs/appearance/ai-features)). Prioritize schema that still produces Google rich results or clarifies entities (Article, Product, Organization, BreadcrumbList); treat FAQPage and HowTo as optional vocabulary.

**FAQPage Schema (optional — FAQ rich results removed from Google Search in May 2026):**

```json
{
  "@context": "https://schema.org",
  "@type": "FAQPage",
  "mainEntity": [
    {
      "@type": "Question",
      "name": "What is [topic]?",
      "acceptedAnswer": {
        "@type": "Answer",
        "text": "[Direct answer]"
      }
    }
  ]
}
```

**HowTo Schema (optional — HowTo rich results removed from Google Search in 2023):**

```json
{
  "@context": "https://schema.org",
  "@type": "HowTo",
  "name": "How to [do thing]",
  "step": [
    {
      "@type": "HowToStep",
      "name": "Step name",
      "text": "Step description"
    }
  ]
}
```

**Article Schema (still eligible for rich results; establishes author and date signals):**

```json
{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "Title",
  "author": {
    "@type": "Person",
    "name": "Author Name",
    "url": "https://author-page"
  },
  "datePublished": "2026-01-15",
  "dateModified": "2026-03-01"
}
```

Validate all schema at schema.org/validator before deployment.

---

## Bot Access Configuration

### AI Crawler Matrix (as of September 2026)

The major AI vendors now split crawling by purpose, so search visibility and training can be controlled separately.

| Vendor | User agent | Purpose | Blocking it means | Honors robots.txt |
|--------|-----------|---------|-------------------|-------------------|
| OpenAI | `GPTBot` | Model training | Content excluded from future training | Yes |
| OpenAI | `OAI-SearchBot` | ChatGPT search index | Not surfaced/cited in ChatGPT search answers | Yes |
| OpenAI | `ChatGPT-User` | Fetches a page when a user's request needs it | User-initiated; OpenAI says robots.txt rules "may not apply" | Not guaranteed |
| Anthropic | `ClaudeBot` | Model training | Future content excluded from training | Yes |
| Anthropic | `Claude-SearchBot` | Claude search index | Reduced visibility in Claude search answers | Yes |
| Anthropic | `Claude-User` | Fetches a page when a Claude user asks | Claude cannot retrieve your page for users | Yes |
| Perplexity | `PerplexityBot` | Perplexity search index | Not surfaced/linked in Perplexity answers | Yes |
| Perplexity | `Perplexity-User` | Fetches a page for a user's question | Perplexity says this fetcher generally ignores robots.txt | No |
| Google | `Googlebot` | Google Search, **including AI Overviews and AI Mode** | Removes you from Google Search entirely | Yes |
| Google | `Google-Extended` (robots.txt token, not a separate crawler) | Gemini training and grounding in some Google systems; also limits training of the models behind Search generative AI features | Does not remove you from Google Search, ranking, AI Overviews or AI Mode | Yes |

Sources: [OpenAI crawlers](https://developers.openai.com/api/docs/bots), [Anthropic crawlers](https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler), [Perplexity crawlers](https://docs.perplexity.ai/guides/bots), [Google common crawlers](https://developers.google.com/search/docs/crawling-indexing/google-common-crawlers).

**Google AI Overviews / AI Mode opt-out:** `Google-Extended` does not control appearance in them — they are served from Googlebot's index. Your options (as of September 2026):

- **Search Console "Search generative AI" control** (Settings > Search generative AI; rolled out to all sites August 31, 2026) — excludes the site's links and content from AI Overviews, AI Mode, and generative AI features in Discover, without affecting ranking or inclusion in the rest of Search. Takes effect within a few days ([help](https://support.google.com/webmasters/answer/16908024)).
- **Page-level snippet controls** — `nosnippet`, `data-nosnippet`, `max-snippet` limit what can be shown, but also limit how the page appears in regular Search results.
- **`noindex`** — removes the page from Google Search entirely.

### Recommended robots.txt Configuration

```
# Allow AI search / retrieval crawlers (visibility)
User-agent: OAI-SearchBot
Allow: /

User-agent: Claude-SearchBot
Allow: /

User-agent: Claude-User
Allow: /

User-agent: PerplexityBot
Allow: /

# Training crawlers — Allow or Disallow per your content policy;
# this choice does not affect AI search citation
User-agent: GPTBot
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: Google-Extended
Allow: /

User-agent: Applebot-Extended
Allow: /
```

### Training vs. Citation Access

Allowing AI citation while blocking training is enforceable for OpenAI, Anthropic, and Perplexity: allow the search crawler (`OAI-SearchBot`, `Claude-SearchBot`, `PerplexityBot`) and disallow the training crawler (`GPTBot`, `ClaudeBot`). Blocking one does not block the other.

Google works differently: `Google-Extended` limits training and Gemini grounding but not appearance in AI Overviews or AI Mode. To keep regular Search visibility but leave AI Overviews / AI Mode, use the Search Console Search generative AI control (as of September 2026); snippet controls and `noindex` also work but cost regular Search presentation.

Recommendation: Always allow the search/retrieval crawlers if you want AI citation visibility; decide on training crawlers as a separate content-licensing policy.

---

