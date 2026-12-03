---
name: patent
description: >
  Patent research aid: builds prior-art search plans with gap checks, maps a
  supplied patent list by owner, class and year, and checks an invention against
  patentability criteria with quoted findings and fixes. Use when planning a
  prior-art search, mapping an IP landscape, evaluating patentability, or
  preparing for an FTO review with counsel.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: research
  domain: research
  updated: 2026-05-27
  tags: [patent, ip, prior-art, freedom-to-operate, patentability, claims, landscape]
---

# Patent Research

A research-focused patent skill (not legal filing). Covers prior-art
search, IP landscape mapping, claim analysis, freedom-to-operate, and
patentability. For formal patent prosecution, work with a licensed
patent attorney.

## When to use this skill

- Conducting a **prior-art search** before filing a provisional patent
- Mapping the **IP landscape** in a technology area
- Evaluating the **patentability** of an invention
- Assessing **freedom-to-operate** before launching a product
- Tracking **competitive patent activity** in a market
- Preparing a **patent strategy** for a startup or R&D group

## Inputs the advisor expects

- Invention description (problem, solution, novelty)
- Technology area + relevant CPC/IPC classifications
- Target jurisdictions (US, EU, JP, CN — IP is jurisdictional)
- Existing prior art known (key references)
- Competitor list
- Timeline pressure (filing deadline, product launch)

## Clarify First

Before running the analysis, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Analysis type (prior-art search, patentability, FTO, or landscape):** these are different deliverables with different methods and outputs.
- **Invention description (problem, solution, novelty):** drives the claims and search classifications.
- **Target jurisdictions (US, EU, JP, CN):** IP is jurisdictional; changes FTO scope and filing strategy.
- **Technology area + CPC/IPC classifications:** drives a search beyond keywords (which misses synonyms/translations).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflows

All three tools read a JSON file (or `-` for stdin), take `--format text|json`
(`markdown` is an alias for text), and need no network. Samples to copy live in
`assets/` (`sample_*.json` clean, `flawed_*.json` with findings, `malformed_*.json` unusable).

### Workflow 1: Plan a prior-art search

1. List the novel claim elements, keyword synonym groups, CPC/IPC classes, jurisdictions, planned filing date.
2. Run the planner. It builds the query string per database and flags gaps (element with no keyword group, bad CPC format, no non-patent sources, single jurisdiction, bad date).
3. Fix the gaps, then execute the queries yourself on Patent Public Search, Espacenet, Google Patents, PATENTSCOPE.

```bash
python3 scripts/prior_art_search_planner.py assets/flawed_invention.json
```

Real output (excerpt):

```
Gaps:
  1. novel element: "self-healing lattice"
     rule: every novel element needs a keyword group
     fix: add a synonym group for it to "keywords", e.g. ["healing", "<synonym>", "<foreign-term>"]
  ...
  7. filing_deadline: "next spring"
     rule: filing_deadline must be YYYY-MM-DD
     fix: rewrite as e.g. 2026-08-15

FIX 7 gaps
```

### Workflow 2: Map the IP landscape

1. Export the patents you found (yours, competitors', adjacent) into the JSON shape in the script docstring.
2. Run the mapper. It clusters by owner, class, year and claim type, and flags unusable records (duplicates, bad dates, unknown status, "active" past the 20-year term).
3. "Crowded" and "thin" are counts inside your list only (`--crowded-threshold`, default 5). They show how the list was collected, not proof of white space.

```bash
python3 scripts/claim_landscape_mapper.py assets/sample_patents.json --crowded-threshold 3
```

### Workflow 3: Check patentability of an invention

1. Capture the novel elements and, for each closest reference, which elements it discloses.
2. Run the checker. Novelty and combination risk are computed from the element lists; obviousness, utility, enablement and category are your declared judgments, echoed with a rule and a fix. There is no numeric score by design.

```bash
python3 scripts/patentability_scorer.py assets/flawed_patentability.json
```

Real output (excerpt):

```
[FAIL] novelty: Park 2015 discloses all 2 declared elements
    rule: one reference disclosing every claimed element anticipates the claim (35 USC 102 / Art. 54 EPC)
    fix: narrow the claim with an element that reference lacks, or drop the filing
...
FIX 4 issues
```

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: plan has no gaps / data clean / every criterion OK |
| 1 | Findings to act on (printed with the quoted input, the rule and a fix) |
| 2 | Unusable input: missing file, bad JSON, empty list, nothing to search or assess (one-line message on stderr) |

## Decision frameworks

### The three patentability criteria (US baseline)
1. **Novelty** (35 USC §102): not previously disclosed
2. **Non-obviousness** (35 USC §103): not obvious to person skilled in the art
3. **Utility** (35 USC §101): useful, with practical application

Plus:
- **Subject matter eligibility** (§101): not abstract idea, not law of nature
- **Enablement** (§112): described well enough to be made by skilled artisan
- **Definiteness** (§112): claims clearly distinguish

### Prior-art categories
- **Patents** (issued + published applications)
- **Non-patent literature** (papers, conference, dissertations, technical reports)
- **Commercial products** (sold publicly before filing)
- **Public disclosures** (talks, demos, blog posts — yes, including your own > 1 year prior)
- **Sales activity** (offers for sale, even pre-launch)

Inventors often miss non-patent prior art; this is where searches break.

### Freedom-to-operate (FTO)
Different from patentability. FTO asks: can I commercialize without
infringing someone else's patent?

- Patentability ≠ FTO (your patent could still infringe another)
- FTO is jurisdiction-specific
- Active patents only (not expired); typically 20 years from filing
- Patent attorney involvement essential for formal opinion

### IP strategy by stage
- **Pre-seed:** capture inventions; consider provisional filings; don't over-file
- **Seed/Series A:** strategic provisionals; key utility filings
- **Series B+:** PCT international; continuations to maintain pendency
- **Mature:** portfolio management; licensing; enforcement

## Common engagements

### "We have a new algorithm. Should we patent?"
1. Subject matter eligibility check (§101 — algorithms are tricky)
2. Prior art search (someone has probably published)
3. Strategic value (does patent enable / defend a business position?)
4. Cost-benefit (get current quotes from counsel; costs vary widely)
5. Often answer: keep as trade secret, not patent

### "Run an FTO before our launch"
1. Identify candidate blocking patents (search + competitor review)
2. For each: review claims; assess infringement risk
3. Identify mitigations: design-around, license, abandon, challenge
4. Get formal opinion from patent counsel (insurance against willful infringement)

### "Map the patent landscape in our space"
1. Identify key players (companies + universities)
2. Search by classification + keyword
3. Cluster: by company, by sub-technology, by year
4. Surface white space (uncovered areas) + crowded zones
5. Strategy implications (where to play, where to design-around)

## Anti-patterns to avoid

- **Searching only keywords (no classification).** Misses translations + synonyms.
- **Searching only USPTO.** EPO + WIPO + JP have unique art.
- **Searching only patents.** Non-patent prior art is huge.
- **Public disclosure before filing.** Loses patentability outside US (1-year grace in US only).
- **Filing without prior-art search.** Reviewer finds it; patent invalid.
- **No FTO before product launch.** Surprise injunctions.
- **Patenting everything.** Prosecution cost per patent adds up; portfolio bloat distracts.
- **Filing without commercial strategy.** Patents are means, not ends.

## Scope & Limitations

**In Scope:**
- Prior-art search plans from claim elements, keywords, CPC/IPC classifications and jurisdictions with `prior_art_search_planner.py`: database list, query strings, gap checks and search log columns
- IP landscape maps with `claim_landscape_mapper.py`, clustering patents by owner, technology subarea, recency and claim type to show white space and crowded areas
- Patentability checks (per-criterion status, no numeric score) on novelty, non-obviousness, utility, subject matter eligibility and enablement with `patentability_scorer.py`
- Background on patentability criteria, prior-art categories, freedom-to-operate concepts and IP strategy by company stage

**Out of Scope:**
- Drafting, filing or prosecuting patent applications
- Formal freedom-to-operate, infringement or validity opinions. These need a licensed patent attorney.
- IP licensing agreements (see `legal/contract-review/`)
- Strategic IP counsel at company level (see `c-level-advisor/general-counsel-advisor/`)
- Trademarks and copyright

**Important Caveats:**
- The tools do not query USPTO, EPO, WIPO or any patent database. Patents, prior art and the inventor's judgments, such as whether the invention would be obvious, are entered by the user.
- The patentability criteria use a US baseline. Other jurisdictions differ, for example on grace periods for public disclosure.
- No output is a patentability or freedom-to-operate opinion. Patent status, ownership and legal status change, so a landscape is only current on the day it is built.

## References

- `references/prior-art-search-strategy.md` — search databases, classifications, query patterns
- `references/claim-mapping-and-landscape.md` — claim analysis, landscape visualization
- `references/freedom-to-operate-and-patentability.md` — FTO process, patentability criteria

## Related skills

- `legal/contract-review` — IP licensing contracts
- `c-level-advisor/general-counsel-advisor` — strategic IP counsel
- `research/litreview` — non-patent literature search overlap
