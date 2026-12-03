---
name: roadmap-communicator
description: >
  Translate one internal roadmap into audience-appropriate formats with
  confidence-band discipline. Use when preparing a roadmap readout, tailoring it
  for an exec, customer, eng, sales or partner audience, checking whether a
  promised band is supported by readiness evidence, or writing a what-changed
  memo between two roadmap snapshots.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: product-team
  domain: roadmap
  updated: 2026-05-27
  tags: [roadmap, communication, prd, now-next-later, themes, board, customer]
---

# Roadmap Communicator

A skill focused on **communicating the roadmap** — different audiences
need different formats and confidence levels. Distinct from `product-strategist`
(which builds the strategy) and `agile-product-owner` (which manages sprint
execution).

## When to use this skill

- Preparing a **roadmap readout** for execs, board, customers, or sales
- Translating a single internal roadmap to multiple audience formats
- Auditing **roadmap commitments** for over-promise risk
- Building a **now-next-later** view of priorities
- Communicating **roadmap changes** to stakeholders
- Preparing a **what-changed/what's-next** memo

## Inputs the advisor expects

- The internal roadmap (themes, initiatives, target dates, confidence)
- Target audience(s) for the communication
- Recent roadmap changes (added, removed, slipped)
- Cross-functional commitments (engineering, sales, marketing)

## Clarify First

Before generating the roadmap communication, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Target audience:** board/exec, customer, sales, or engineering (selects the audience-format matrix row and granularity).
- **Confidence band per item:** commit, plan, aspire, or strategic intent (drives the language and over-promise guardrails).
- **Recent changes:** what was added, removed, or slipped since the last readout (drives the what-changed diff memo).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Commands

All three read JSON you prepare (samples in `assets/`), print a verdict line first (`PASS` or `FIX n ...`), then findings that quote the input and give a fix, then the paste-ready artifact. `--format text|json` (`--json` is an alias), `--output FILE`.

```bash
# 1. Audience view + over-promise / leak audit (board, customer, sales, engineering, partner, internal)
python3 scripts/roadmap_audience_translator.py assets/flawed_roadmap.json --audience customer

# 2. Recommended band per item; flags items declared firmer than the evidence
python3 scripts/confidence_band_generator.py assets/flawed_items.json

# 3. What-changed memo between two snapshots; flags slips, removals, downgrades
python3 scripts/roadmap_diff_reporter.py assets/sample_roadmap.json assets/flawed_roadmap_current.json
```

Real output of command 1 (excerpt):

```text
FIX 5 issues - customer view: read 2 themes, 4 initiatives, 3 included

1. [Better collaboration / Real-time editing] ticket_id 'PROJ-1234' appears in outcome text
   rule: Internal identifiers must not reach this audience
   fix: Rewrite the outcome of "Real-time editing" as what the user can now do, without "PROJ-1234".
...
4. [Faster onboarding / Guided setup] commit + Later
   rule: A commit this far out is not credible (Later = 2-4 quarters)
   fix: Downgrade "Guided setup" to plan, or move it to Next.
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: no findings (diff: no slip, removal of a commit/plan item, downgrade or later window) |
| 1 | Findings to act on before sending |
| 2 | Unusable input: missing, empty, invalid JSON, no themes/initiatives, empty items (one-line message) |

### Rules the tools apply

- External views (`customer`, `sales`) include only initiatives with `"customer_visible": true`; `partner` only `api_change` / `partner_relevant`. Missing flags exclude the item and are reported.
- The band generator needs `spec_complete`, `design_complete`, `dependency_risk` per item; optional fields that are absent are listed as "not provided", never defaulted. Points and cut-offs (80 commit, 55 plan, 30 aspire) are an internal heuristic, not a benchmark. Add `declared_confidence` to test what you plan to say.
- The diff matches items on `id` when present, else theme + name.

## Decision frameworks

### Audience-format matrix

| Audience | Right format | Wrong format |
|----------|--------------|--------------|
| Board / exec | Themes + bets + KPIs (1 page) | Feature list |
| Customers / public | What's new + what's next (themes; no dates) | Internal commit list |
| Sales | Themes + competitive positioning + customer-ask coverage | Engineering jargon |
| Engineering | Themes + quarter commitments + scoped detail | Vague aspirations |
| Internal company | Themes + progress + asks | Confidential strategy |
| Partner / integrator | API-relevant changes + breaking-change calendar | All-up roadmap |

Same roadmap; different formats. Don't send the engineering commit list to customers.

### Confidence bands

Apply per item:

| Band | Language | Audience expectation |
|------|----------|----------------------|
| **Commit** | "Will ship" with target date | Hold us to this |
| **Plan** | "Plan to ship" with target window | Confident but conditional |
| **Aspire** | "Investigating" / "Exploring" | Don't depend on this |
| **Strategic intent** | "We believe X matters" | Direction, not deliverable |

Common errors:
- Treating "plan" as "commit" — sets up disappointment
- Communicating "commit" as "plan" — under-delivers excitement
- No confidence band — every line read as commit

### Now-next-later structure

A useful skeleton across audiences:

- **Now** (in progress, < 1 quarter): commit-level items
- **Next** (1-2 quarters out): plan-level items
- **Later** (2-4 quarters): aspire-level items
- **Strategic intent** (>4 quarters): direction only

This protects confidence: the closer in time, the firmer the commitment.

### Themes vs features

Communicate at the right granularity:

- **External / strategic:** themes ("better collaboration")
- **Customer-specific:** outcomes ("you'll be able to X")
- **Internal:** features + tickets

Telling a customer "we're adding X in Q3" makes a commitment that may
not be precise enough. Telling the team "we're going to improve
collaboration somehow" is too vague.

## Common engagements

### "Help me write the customer roadmap section"
1. Start with what they care about (outcomes, not features).
2. Use themes + outcomes; avoid specific dates beyond the current quarter.
3. Group: launching soon, in development, exploring.
4. Avoid: features that depend on uncertain technical bets.
5. Always include a "we'd love your input" hook.

### "Help me prep the board roadmap section"
1. Start with strategic themes (3-5).
2. For each theme: what's shipped, what's coming, what's the bet.
3. Tie to business outcomes (NRR impact, new revenue, cost saving).
4. Surface 1-2 strategic risks transparently.
5. End with 2-3 specific asks.

### "Our customer is asking 'when will X ship?'"
1. First check: is X actually committed? (Probably plan or aspire.)
2. If commit: give a target window with caveats.
3. If plan: "We're planning to ship in [window]; we'll know more by [date]."
4. If aspire: "We're exploring; not in our committed roadmap."
5. Document the customer asks; feed them back into prioritization.

## Anti-patterns to avoid

- **One-size-fits-all roadmap.** Different audiences get over- or under-served.
- **Date-only roadmap.** Dates without confidence bands set up over-promise.
- **Public commitments engineering didn't sign off on.** Trust breaks.
- **Roadmap that never changes.** Reality changes; roadmap must.
- **Roadmap silence between updates.** Customers / sales speculate.
- **Hiding strategic risks.** Boards prefer honest risks over surprise misses.
- **Big bang annual roadmap with no quarterly delta.** Misses change cycles.
- **Feature names instead of outcomes.** "Notifications v2" tells the customer nothing.

## Scope & Limitations

**In Scope:**
- Translating a master roadmap into a format for one audience (for example board or customer) with `roadmap_audience_translator.py`
- Recommending a confidence band (commit, plan, aspire, strategic intent) per item with `confidence_band_generator.py`, from readiness, dependency risk and velocity history
- What-changed memos from two roadmap snapshots with `roadmap_diff_reporter.py`: added, removed, slipped, re-prioritized and confidence-changed items
- The audience-format matrix, now-next-later structure, and themes versus features guidance

**Out of Scope:**
- Setting product strategy and deciding what goes on the roadmap (see `product-team/product-strategist/` and `project-management/execution/prioritization-frameworks/`)
- Sprint planning and backlog execution (see `product-team/agile-product-owner/`)
- Syncing with roadmap tools such as Productboard (see `project-management/productboard-expert/`)
- The PM-domain variant that writes executive, customer and internal roadmap versions (see `project-management/execution/roadmap-communication/`)

**Important Caveats:**
- The tools read roadmap JSON prepared by the user. They do not pull from Jira, Productboard or any other planning tool, so the output is only as current as the snapshot.
- Confidence bands are a heuristic recommendation from the attributes entered. Engineering still has to agree to any item communicated as a commitment.
- Generated audience text is a draft. Wording for customers, sales and the board needs review before it is sent.

## References

- `references/roadmap-communication-patterns.md` — format catalog + when to use
- `references/audience-specific-formats.md` — per-audience templates
- `references/now-next-later-and-themes.md` — structural patterns

## Related skills

- `product-team/product-strategist` — strategy upstream of roadmap
- `product-team/agile-product-owner` — sprint-level execution
- `product-team/product-manager-toolkit` — broader PM tooling
- `c-level-advisor/cpo-advisor` — CPO partnership
- `c-level-advisor/ceo-advisor` — CEO / board alignment
- `business-growth/customer-success-manager` — customer comms
- `marketing/` skills — external messaging alignment
