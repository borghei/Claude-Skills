---
name: investor-update-generator
description: >
  Check a draft monthly investor update for missing sections, thin metrics, no
  runway figure, empty lowlights, vague asks and unfilled placeholders, quoting
  each problem with a fix. Use when you have a draft update to review before
  sending, or when setting up an investor update cadence.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: personal-productivity
  domain: investor-relations
  updated: 2026-05-04
  python-tools: investor_update_validator.py
  tech-stack: investor-relations, fundraising
  tags:
    - investor-update
    - fundraising
    - founders
    - reporting
---

# Investor Update Generator

Write a monthly investor update and check it against a rubric of what makes updates work. The assistant writes the draft, starting from `assets/investor_update_template.md` and your metrics, asks and news. The one tool, `investor_update_validator.py`, does not generate text: it only scores a finished draft against the rubric.

---

## Keywords

investor update, monthly update, founder update, investor communication, fundraise, lead investor, board, KPIs, asks

---

## Clarify First

Before generating the update, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Stage & cadence:** early-stage monthly vs later-stage quarterly changes which sections the rubric expects.
- **This period's metrics:** the same defined set every month; re-defining metrics signals dishonest reporting.
- **Specific asks:** what you need from investors (intros, hires, advice); the highest-leverage section.
- **Bad news / risks:** strong updates lead with these, so they must be surfaced, not buried.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

---

## Quick Start

1. Draft your update as `update.md` (start from `assets/investor_update_template.md`)
2. Run: `python3 scripts/investor_update_validator.py update.md`
3. Fix each finding, re-run until it prints `PASS`

---

## Core Workflows

### Workflow 1: Monthly Update Production
1. First of month: pull metrics dashboard, last update, current asks
2. Draft against `assets/investor_update_template.md`
3. Validate: `python scripts/investor_update_validator.py update.md`
4. Send within 5 business days of month-end

**Time Estimate:** 1-2 hours/month.

### Workflow 2: Update Cadence Establishment
1. Read `references/what_makes_good_updates.md`
2. Decide cadence: monthly is standard for early-stage; quarterly for later-stage
3. Pick distribution: investors only, or extended (advisors, helpful operators)
4. Commit publicly — once you start, don't skip months

**Time Estimate:** 1 week to set up; recurring monthly thereafter.

---

## Tools

### investor_update_validator.py

Finds sections by heading and checks their content: at least 3 numeric metrics with a prior-period comparison, runway in months, a lowlights section with substance, asks that name a person profile, no unfilled `[placeholders]`. No score: each finding quotes the draft and gives a fix. Length over 800 words is flagged as advice (internal heuristic).

```bash
python3 scripts/investor_update_validator.py update.md
python3 scripts/investor_update_validator.py update.md --format json   # --json also works
cat update.md | python3 scripts/investor_update_validator.py -
```

Real output on `assets/flawed_update.md` (excerpt):

```
Read: 68 words; sections found: highlights, metrics, product, asks
Not found: lowlights, sales, team

4. [unfilled-placeholder] (line 1)
   Found: "[Company]"
   Fix: Replace the template placeholder with your real value or delete the line.
...
FIX 8 issue(s)
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | `PASS`, no structural issues |
| 1 | `FIX n issue(s)`, findings to act on |
| 2 | `BLOCKED`: file unreadable, under 40 words, or no markdown headings |

Samples: `assets/sample_update.md` (0), `assets/flawed_update.md` (1), `assets/malformed_update.md` (2); runs declared in `assets/contract.json`.

---

## Scope & Limitations

**In Scope:**
- Structural validation of a markdown draft with `investor_update_validator.py`: sections found, missing or weak sections, and quoted findings with fixes.
- A monthly update template in `assets/investor_update_template.md`.
- Guidance on what good updates contain: highlights and lowlights, hard numbers, context behind the numbers, and specific asks.
- Setting a monthly or quarterly update cadence and distribution list.

**Out of Scope:**
- Writing the update from company data. Despite the name, the tool validates a draft; it does not generate one.
- Calculating SaaS metrics such as MRR, churn, LTV or CAC (see `finance/saas-metrics-coach/`).
- Board decks and quarterly board materials (see `c-level-advisor/board-deck-builder/`).
- Pitch decks for a fundraise (see `personal-productivity/pitch-deck-reviewer/`).

**Important Caveats:**
- The validator checks for sections by pattern matching. A PASS means the structure is present, not that the numbers are right or the update is persuasive.
- No metrics, accounting or cap-table system is read. All figures come from the user.
- The output is not legal or securities advice on what can be disclosed to investors.

---

## Reference Guides

- **`references/what_makes_good_updates.md`** — What separates good investor updates from bad

---

## Templates

- **`assets/investor_update_template.md`** — Monthly update template

---

## Best Practices

- **Send the bad news first.** Investors notice when they only hear the good.
- **Asks specific.** "Help with sales" is too vague; "Intros to VPs of Engineering at SaaS companies 100-1000 employees in NA" is actionable.
- **Cadence > perfection.** A consistent OK update beats a perfect annual one.
- **Same metrics every month.** Defining and re-defining metrics signals dishonest reporting.
- **One page (or one screen).** Past two screens, attention drops.
