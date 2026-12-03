---
name: domain-name-brainstormer
description: >
  Generate and score candidate brand, product, and domain names for
  memorability and pronounceability from seed words, and filter out names that
  are too long, hard to say or contain digits. Use when naming a new product,
  company or feature, brainstorming brand names, or building a shortlist to
  check at a registrar. It does not check availability.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: personal-productivity
  domain: branding
  updated: 2026-05-04
  python-tools: name_generator.py
  tech-stack: branding, naming
  tags:
    - naming
    - domain-names
    - branding
    - brainstorming
---

# Domain Name Brainstormer

Generate and score candidate brand / domain names from seed words using common naming patterns. The script does not check live registration — it produces candidates fast so you can spend your time evaluating the best ones.

---

## Table of Contents

- [Keywords](#keywords)
- [Quick Start](#quick-start)
- [Core Workflows](#core-workflows)
- [Tools](#tools)
- [Reference Guides](#reference-guides)
- [Best Practices](#best-practices)
- [Scope & Limitations](#scope--limitations)

---

## Keywords

domain, domain name, naming, brand naming, product name, company name, .com, brainstorm, naming brainstorm, brand identity, naming strategy

---

## Clarify First

Before generating names, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Seed words:** 3-7 words describing the product, value, or feeling; every candidate is built from these.
- **Brand tone:** serious/technical vs playful/coined steers which patterns (blend, vowel-drop, prefix-suffix) to favor.
- **TLD preference:** .com vs .ai/.io/.co changes the shortlist and whether the `tld_suffix` pattern applies.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

---

## Quick Start

### Generate 200 Candidates in 30 Seconds

```bash
python3 scripts/name_generator.py "data,insight,signal" --count 200
```

Then:
1. Eliminate anything > 12 characters
2. Eliminate anything that's hard to spell after hearing it once
3. Eliminate anything that sounds like a competitor
4. Take the top 10-15 to a registrar (manually) to check availability across .com / .ai / .io / .co

---

## Core Workflows

### Workflow 1: Seed-Word Brainstorm

**Goal:** Convert a few keywords describing the product into 100+ ranked candidates.

**Steps:**
1. List 3-7 seed words that describe the product, value, or feeling
2. Run: `python3 scripts/name_generator.py "seed1,seed2,seed3" --count 200`
3. Sort the output by score (highest first)
4. Apply the elimination filter from `references/naming_framework.md`
5. Pick a shortlist of 10-15 to manually check for trademark and domain availability

**Expected Output:** Ranked list of candidates with scores, classified by pattern (vowel-drop, blend, prefix-suffix, TLD-as-suffix).

**Time Estimate:** 5-10 minutes.

### Workflow 2: Pattern-Specific Generation

**Goal:** Get more of one specific pattern (e.g., only blends, or only TLD-as-suffix names).

**Steps:**
1. Run with pattern filter: `python3 scripts/name_generator.py "fast,ship" --pattern blend --count 100`
2. Available patterns: `vowel_drop`, `prefix_suffix`, `blend`, `tld_suffix`, `repeat`, `all`
3. Iterate seeds until you have 20+ candidates worth taking to availability checks

**Expected Output:** Pattern-specific list.

**Time Estimate:** 5 minutes per pattern variation.

### Workflow 3: Trademark / Availability Pre-Check

**Goal:** Avoid wasting energy on names that are obviously taken.

**Steps:**
1. Take the shortlist from Workflow 1 or 2
2. **Manually** check each on:
   - A domain registrar (Namecheap, Cloudflare, Porkbun) for .com / .ai / .io / .co
   - The USPTO TESS database (or your jurisdiction's trademark office) for live trademarks in the relevant class
   - A regular Google search for existing usage
3. Drop anything with a live trademark in the same product class, an active product on a similar domain, or a trademarked .com that you do not own

> The script does **not** automate registrar lookups — those need real network calls and rate-limited APIs. Doing this step manually for a 10-name shortlist takes 10-15 minutes.

---

## Tools

### name_generator.py

Generates candidate names by applying naming patterns to seed words and scores each on length fit and consonant/vowel rhythm (no uniqueness or availability check).

```bash
# Default: 100 candidates, all patterns
python3 scripts/name_generator.py "data,signal,insight"

# More results
python3 scripts/name_generator.py "data,signal" --count 300

# One pattern only
python3 scripts/name_generator.py "data,signal" --pattern vowel_drop

# Seeds from a file, JSON output
python3 scripts/name_generator.py --input assets/sample_seeds.txt --format json
```

**Patterns implemented:**
- `vowel_drop` — Keeps the first two letters, drops later vowels: "data" → "dat", "signal" → "signl", "insight" → "insght"
- `prefix_suffix` — Add common naming prefixes/suffixes: "ly", "ify", "io", "lab", "labs", "hq", "co", "stack", "kit", "app"
- `blend` — Combine two seeds: "data" + "signal" → "dasignal", "datignal"
- `tld_suffix` — Treat TLD as part of the name: "send.fast" reads as "sendfast"
- `repeat` — Doubling pattern: "data" → "datadata", "dadata"

**Score (0-99) is an internal heuristic**, not a benchmark: half length fit (5-10 letters peak), half consonant/vowel alternation, minus penalties for hyphens/digits, common words and names under 3 letters.

**Elimination filter** (`passes_filter`, shown as `ok`/`FAIL`): a name fails if it has more than 12 letters, a hyphen or digit, fewer than 3 letters, a run of 4+ consonants, or is a common word. Each failure prints its fix. Passing names are listed first.

**Seeds** must be letters only, 2+ letters; others are reported as skipped.

### Example

```bash
python3 scripts/name_generator.py --input assets/sample_seeds.txt --count 3
```

```
Read 3 seed word(s): data, signal, insight
Generated 162 candidates; 128 pass the elimination filter; showing 3

Score  Pattern         Filter  Name
------------------------------------------------------------
99     repeat          ok      dadata
99     prefix_suffix   ok      database
...
PASS 128 of 162 candidates survive the filter
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | At least one candidate passes the filter |
| 1 | Candidates generated but none pass (e.g. seeds over 12 letters); try shorter seeds |
| 2 | Unusable input: no valid seed words, unreadable `--input`, bad `--count` |

---

## Reference Guides

- **`references/naming_framework.md`** — Why names matter, the elimination filter, naming-pattern playbook, common pitfalls

---

## Best Practices

- **Don't pre-commit to .com.** A `.io` or `.ai` is fine for most B2B products in 2026; `.com` matters less than it did a decade ago.
- **Say it out loud.** If you can't tell someone the domain in a noisy bar and have them spell it correctly, drop it.
- **Avoid naming-collisions.** A "DataLoop" in your space and a "DataLoop" in adjacent SaaS will cause confusion forever.
- **Don't pick the first one.** Generate 200, filter to 30, shortlist 10, sit on the shortlist for 24 hours. The one that still feels right after sleeping is the one.
- **Trademark before launching.** A great name with a trademark conflict will cost you a rebrand later.

---

## Scope & Limitations

**In Scope:**
- Candidate names generated from seed words with five patterns: `vowel_drop`, `prefix_suffix`, `blend`, `tld_suffix` and `repeat` (`name_generator.py`).
- A 0-99 score per name based on length, consonant-vowel pronounceability, common-word collisions, and hyphens or numbers.
- The elimination filter and naming-pattern playbook in `references/naming_framework.md`.
- A manual pre-check workflow for registrars, trademark databases and web search.

**Out of Scope:**
- Live domain availability or pricing lookups. The script makes no network calls.
- Trademark searches or clearance opinions.
- Brand positioning and narrative (see `marketing/brand-strategist/`).
- Messaging and landing pages once a name is chosen (see `marketing/landing-page-generator/`).

**Important Caveats:**
- A high score does not mean a domain is available or a name is free of trademark conflict. Both checks are manual.
- The score is a heuristic on spelling and length. It does not test meaning in other languages, sound-alike competitors or search noise.
- Availability changes quickly. A name that was free during the check can be registered by someone else before purchase.
- The output is not legal advice. Trademark clearance in the relevant class and jurisdiction needs a qualified professional.

---

## Integration Points

- Pairs with `marketing/brand-strategist/` for brand-narrative work
- Pairs with `marketing/landing-page-generator/` for messaging once a name is chosen
- Used by `c-level-advisor/` workflows during company / product launches
