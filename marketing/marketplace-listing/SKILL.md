---
name: marketplace-listing
description: >
  Audit Amazon, Etsy and Shopify listings for limits, keyword coverage, risky claims and title formula.
  Use when optimising listing SEO, backend keywords, Etsy tags or product titles.
license: MIT
metadata:
  version: 1.0.0
  author: borghei
  category: marketing
  domain: marketplace
  updated: 2026-12-03
  tags:
    - amazon
    - etsy
    - shopify
    - listing-seo
    - product-titles
    - keywords
---
# Marketplace Listing

## What you get

Hand it a listing file (platform, title, bullets, description, backend keywords or tags, image count, price, attributes, target keywords). Get every problem quoted from your own text with the rule behind it and a fix, plus a paste-ready title and keyword field built only from the words you supplied.

Real run (`python3 scripts/listing_optimizer.py assets/flawed_etsy_listing.json`, excerpt, exit 1):

```
FIX 14 issues

Read assets/flawed_etsy_listing.json: platform: etsy, fields: 6 (attributes, description, images, keywords, price, title), target keywords: 3

  5. [over-limit] tags: 38 chars: "ceramic coffee mug with speckled glaze"
     rule: etsy tag limit is 20 characters (source: Etsy Help Center listing and tag articles, checked 2026-12-03; check current guidelines)
     fix:  Shorten "ceramic coffee mug with speckled glaze" to 20 characters or fewer.

Revised title (paste-ready, 51 chars):
  Ceramic Coffee Mug | Stoneware Mug | Tea Lover Gift

Revised tags (paste-ready, 6/13 tags):
  ceramic coffee mug, stoneware mug, tea lover gift, mug, gift, pottery
  note: "ceramic coffee mug with speckled glaze" is 38 chars, over the 20 limit; shorten it by hand

Next actions:
  1. Remove the 3 restricted claim(s) first; they can get the listing suppressed.
  2. Fix the 2 over-limit field(s); the platform truncates or rejects them.
  3. Supply the 3 missing field(s) or attribute(s); the listing is filtered on them.
```

The sound Etsy listing (`assets/sample_etsy_listing.json`) prints `PASS`, leaves the title unchanged and exits 0.

## When to Use

- A new Amazon, Etsy or Shopify listing needs a check before it goes live
- A listing ranks poorly and you want to know whether the keywords are indexed anywhere
- Backend search terms or tags are stuffed, repeated or over the limit
- Copy contains health, "best" or guarantee wording that can get a listing suppressed

## Clarify First

Settle these before editing; when one is missing and would change the result, ask, otherwise use a default and say which.

- **Platform:** Amazon, Etsy or Shopify (different limits, different indexed fields).
- **Target keywords, most important first:** your own research. The first one is treated as the primary keyword. The tool never invents keywords or search volumes.
- **Brand name and category:** the brand leads Amazon titles; some Amazon categories have shorter title limits than the general one.
- **Policy sources:** whether you have the current style guide for the category, since limits in `references/platform-limits.json` must be confirmed.

Ask about the two or three that matter most, not the whole list. If the user wants a result now, run it and state the assumptions.

## Quick Start

```bash
python3 scripts/listing_optimizer.py assets/flawed_listing.json            # Amazon
python3 scripts/listing_optimizer.py assets/flawed_etsy_listing.json       # Etsy
python3 scripts/listing_optimizer.py assets/flawed_shopify_listing.json    # Shopify
python3 scripts/listing_optimizer.py my_listing.json --format json
python3 scripts/listing_optimizer.py my_listing.json --limits my_limits.json --claims my_claims.json
```

Listing JSON keys: `platform`, `title`, `brand`, `bullets` (list), `description`, `backend_keywords` (Amazon) or `tags` (Etsy, Shopify), `images` (a count or a list), `price`, `attributes` (object), `target_keywords` (list), plus `seo_title` and `seo_description` for Shopify. See `assets/sample_listing.json`.

Exit codes: `0` clean, `1` findings, `2` unusable input (one `BLOCKED:` line on stderr). Fields you leave out are listed under "Not read (missing)" and never scored as zero.

## Workflows

### 1. Audit an existing listing

1. Export the live listing into the JSON shape above; add your target keywords.
2. Run `listing_optimizer.py`. Fix claims first (they risk suppression), then limits, then coverage.
3. Paste the revised title and keyword field; re-run until it prints `PASS`.

### 2. Draft a new listing

1. Write title, bullets and description from your product facts.
2. Run the tool; any target keyword reported `NOT COVERED` needs a place in the title, a bullet or a tag.
3. Move words already in the title and bullets out of Amazon backend terms; the revised field does this for you.

### 3. Adapt to a changed rule

1. Copy the platform block from `references/platform-limits.json`, change the figure, and pass the file with `--limits`.
2. Add phrases your category forbids to a claims file and pass it with `--claims`.

## Checks

| Rule | What it catches | Basis |
|---|---|---|
| over-limit | Title, bullets, description, backend bytes, tag length and count, image count | Platform limits file (source named, check current guidelines) |
| keyword coverage | Target keywords with no indexed field holding all their words; primary keyword missing from the title | Internal heuristic on the platform's indexed fields |
| wasted keyword | Backend words already in visible copy, repeated words or tags, commas, unused Etsy tag slots | Internal heuristic |
| claim | Health, superlative, guarantee and promo wording | Configurable lists in `references/claims.json` |
| missing field | Absent bullets, description, images, price, required attributes | Limits file `required_fields`, `required_attributes` |
| title formula | Symbols, ALL CAPS, a word repeated 3+ times, brand not first (Amazon), primary keyword late | Internal heuristic |

## The Most Damaging Mistakes (Anti-Patterns)

### Health or guarantee claims in copy

**Mistake:** leaving "relieves pain" or "money back guarantee" in a title or bullet. [PROVEN] Restricted claims are a standard reason for listing suppression. **Fix:** remove the claim; do not soften it.

### Repeating title words in Amazon backend terms

**Mistake:** pasting the title words into the search-terms field. [RECOMMENDED] Words already in visible fields are indexed there, so those bytes are wasted. **Fix:** use the revised keyword field, which keeps only new terms.

### Trusting a stale limit

**Mistake:** treating a figure in the limits file as current policy. [RECOMMENDED] Limits move and vary by category. **Fix:** confirm in the current guidelines, then override with `--limits`.

### Keyword stuffing the title

**Mistake:** repeating one word five times to rank. [RECOMMENDED] It adds no ranking and reads as spam. **Fix:** each word once or twice; the revised title rebuilds it from brand and target keywords.

### Empty attributes

**Mistake:** leaving colour, size or material blank. [RECOMMENDED] Filters exclude listings missing the attribute. **Fix:** fill every attribute that applies.

## Scope & Limitations

- Offline. It does not fetch listings, rankings, search volumes or competitor data; you supply them.
- Limits and claim lists are starting points from published seller documentation, not live policy. Verify before submitting.
- "Indexed fields" per platform is a configurable model, not a guarantee of how the marketplace ranks.
- The revised title and keyword field reuse only your title, brand, target keywords and existing tags; read them before pasting.
- It does not write persuasive copy; use `marketing/product-description` style copy work separately.
- Non-English listings: words are split on letters and digits, but stemming is English-only.

## Files and Reference

- `scripts/listing_optimizer.py` entry point; `listing_common.py`, `listing_checks.py`, `listing_revise.py` are its modules (not run directly)
- `references/platform-limits.json` platform limits, source named, every figure overridable
- `references/claims.json` claim lists by category
