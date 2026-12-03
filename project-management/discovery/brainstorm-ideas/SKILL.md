---
name: brainstorm-ideas
description: >
  Generates product ideas from PM, design and engineering angles, ties each to an
  opportunity and ranks the top five. Use when brainstorming features for an outcome,
  exploring a new product, or choosing which ideas to test first.
license: MIT + Commons Clause
metadata:
  version: 1.0.1
  author: borghei
  category: project-management
  domain: product-discovery
  updated: 2026-11-08
  tech-stack: product-trio, opportunity-solution-tree, scamper, hmw
  tags:
    - ideation
    - product-trio
    - opportunity-solution-tree
    - discovery
---
# Product Ideation Expert

## Overview

Structured product ideation for both new product creation and existing product enhancement. This skill combines the Product Trio approach (PM + Designer + Engineer perspectives) with Teresa Torres' Opportunity Solution Tree framework to generate, evaluate, and prioritize product ideas systematically.

## Core Capabilities

- **Product Trio ideation** — generate ideas from PM, Designer, and Engineer perspectives (15+ per session)
- **Opportunity Solution Trees** — map desired outcomes → opportunities → solutions for existing products
- **New-product lenses** — core value, speed to validate, differentiation, market timing, scalability
- **Weighted prioritization** — score and rank the top 5 ideas across impact, alignment, feasibility, speed, differentiation
- **Idea documentation** — riskiest-assumption and validation plan per idea, ready for handoff
- **Supplementary techniques** — SCAMPER, How Might We, Crazy 8s, Worst Possible Idea

## When to Use

- **New Product Ideation** -- Exploring greenfield opportunities where the focus is on core value delivery, speed to validate, and market differentiation.
- **Existing Product Enhancement** -- Identifying opportunities within a live product using the Opportunity Solution Tree to connect desired outcomes to concrete solutions.

## Clarify First

Before ideating, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **New vs existing product:** selects the approach (new-product lenses vs Opportunity Solution Tree mapping).
- **Target outcome or problem:** the desired outcome the session is anchored to (ungrounded ideation produces random ideas, not prioritizable ones).
- **Hard constraints:** tech stack, timeline, budget limits (bound the feasibility and speed scores in prioritization).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflow

1. Settle the Clarify First inputs and write the target outcome as one measurable sentence.
2. Map opportunities first (`opportunity_tree_builder.py`), then generate ideas per opportunity from the three trio perspectives; `references/ideation-process.md` has the session plan.
3. Score the ideas (`idea_scorer.py`) with a confidence value and riskiest assumption for each.
4. Done when every top-5 idea names its opportunity, its riskiest assumption with a matching test, its confidence and an owner for the next step.

## Tools

Each tool reads your file, prints a text report ending in a verdict line (`--format json` for machine
output; `--json` still works) and has `--example` (idea_scorer, opportunity_tree_builder) to print the
input shape. Run from the repository root:

```bash
python3 project-management/discovery/brainstorm-ideas/scripts/opportunity_tree_builder.py --tree project-management/discovery/brainstorm-ideas/assets/flawed_tree.json
python3 project-management/discovery/brainstorm-ideas/scripts/idea_scorer.py --ideas project-management/discovery/brainstorm-ideas/assets/flawed_ideas.json
python3 project-management/discovery/brainstorm-ideas/scripts/scamper_generator.py --feature "team calendar"
```

Real output of the `idea_scorer.py` command above (excerpt):

```text
Read 3 ideas: 2 fully scored, 1 not ranked (missing scores).
     1 Guided Onboarding Wizard      7.50 M      differentiation
     2 Smart Defaults Engine         6.25 L      speed_to_validate
     - Interactive Demo Mode          n/a S      customer_impact
Findings:
  - Interactive Demo Mode: missing score [scores has no "differentiation"]
      Fix: add "differentiation": a 1-10 integer; the idea is not ranked until all 5 criteria are scored
FIX 3 issues
```

An idea with a missing criterion is never ranked (no default score is invented); fix the input and re-run.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean (`PASS`), or the SCAMPER checklist was generated |
| 1 | Findings to act on (`FIX n issues`): missing scores, missing/low confidence, no riskiest assumption, opportunities without evidence or with fewer than 3 solutions |
| 2 | Unusable input: missing file, invalid JSON, wrong shape, empty list, feature name under 3 letters. One-line message on stderr |

The 3-solution and confidence-below-5 thresholds are internal heuristics, not published benchmarks.

| Tool | What it does |
|------|--------------|
| `opportunity_tree_builder.py` | Renders outcome -> opportunities -> solutions; flags a non-measurable outcome, opportunities with no evidence, none or fewer than 3 solutions, duplicates and unknown statuses |
| `idea_scorer.py` | Weighted score over impact (0.30), alignment (0.25), feasibility (0.20), speed to validate (0.15), differentiation (0.10); override with `"weights"`. Classifies each riskiest assumption as value, usability, feasibility or viability risk (or takes `assumption_type`) and suggests the matching test; flags missing criteria (idea left unranked), missing or low (<5) `confidence` and a missing assumption; weights are normalised to sum to 1 |
| `scamper_generator.py` | Prints the 35 SCAMPER question prompts with the feature name filled in. It is a checklist only: the ideas themselves must come from you, specific to the product |

## Anti-Patterns

### Ideas with no opportunity behind them
**Mistake:** The session produces a feature list ("dark mode, AI assistant, calendar integration") with no link to a customer opportunity or outcome.
**Why it happens:** Features are concrete and easy to picture, so they come out first.
**Instead:** Anchor every idea to a named opportunity on the Opportunity Solution Tree, and that opportunity to the target outcome. If you can't name the opportunity an idea serves, park it.

### No confidence score
**Mistake:** Ideas get impact estimates, but nothing shows how sure the team is about those estimates.
**Why it happens:** The weighted scoring covers impact and feasibility, so confidence seems already covered.
**Instead:** Add a confidence score or evidence column for each idea before ranking the top 5. Note whether each estimate rests on customer interviews or one person's hunch, and test the low-confidence bets first.

### Ideas with no next-step owner
**Mistake:** The workshop ends, the ideas stay on the board, and a month later nothing has happened.
**Why it happens:** Generating ideas feels like the output, so nobody plans what comes after.
**Instead:** Give each surviving idea an owner and a next step before the session ends. Hand each one's riskiest assumption to `discovery/identify-assumptions`.

Nine more, each with a bad and a good example: `references/red-flags.md`.

## References

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/ideation-process.md](references/ideation-process.md)** — the full five-phase methodology (frame → trio → product-type approach → prioritize → document), output formats, supplementary techniques, troubleshooting table, success criteria, and further reading. Read when running a session end to end.
- **[references/ideation-frameworks.md](references/ideation-frameworks.md)** — deep descriptions of the Product Trio methodology and each supplementary technique (SCAMPER, HMW, Crazy 8s, Worst Possible Idea). Read when you need technique detail or facilitation mechanics.
- **[references/red-flags.md](references/red-flags.md)** — common ways ideation output goes wrong with bad/good examples. Read before publishing the idea list or moving to prioritization.

## Integration with Other Discovery Skills

- After ideation, move top ideas to `identify-assumptions/` to map and prioritize assumptions.
- Use `brainstorm-experiments/` to design validation experiments for key assumptions.
- Run `pre-mortem/` before committing to build, to surface hidden risks.

## Scope & Limitations

**In Scope:** Structured ideation facilitation using Product Trio approach, Opportunity Solution Tree mapping, idea prioritization with weighted scoring, SCAMPER and HMW supplementary techniques, idea documentation with validation plans, integration with downstream discovery skills.

**Out of Scope:** Assumption testing and experiment design (hand off to `brainstorm-experiments/` and `identify-assumptions/`), detailed product requirements (hand off to `execution/create-prd/`), market research and competitive analysis, financial modeling for ideas.

**Limitations:** Ideation quality is bounded by the diversity of perspectives in the room -- remote-only sessions may reduce creative energy. Scoring models provide structured comparison but are not objective truth; they encode the biases of the scorers. Opportunity Solution Trees require ongoing user research to populate -- they are not a substitute for customer interviews.

## Files

| File | Purpose |
|------|---------|
| `scripts/idea_scorer.py`, `scripts/opportunity_tree_builder.py`, `scripts/scamper_generator.py` | See Tools |
| `assets/sound_*.json` (exit 0), `assets/flawed_*.json` (exit 1), `assets/malformed_*.json` (exit 2), `assets/contract.json` | Runnable inputs and the contract run by `scripts/skill_contract_check.py` |
| `assets/ideation_workshop_template.md` | Session template to fill in |
| `examples/b2b-onboarding-redesign-trio-session.md` | Worked trio session |
| `references/*.md` | See References |
