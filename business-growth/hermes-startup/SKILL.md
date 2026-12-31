---
name: hermes-startup
description: >
  Run a private ten-question intake and match one person to three concrete
  first-dollar business directions, each with a first proof and one bounded
  demand test. Use when someone asks how to earn their first dollar online with
  AI, cannot choose between ideas, or wants a demand test before building.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: 33hodl
  category: business-growth
  domain: hermes-startup
  updated: 2026-12-31
  tags: [first-dollar, idea-validation, intake, demand-test, solopreneur, hermes-agent]
---

# Hermes Startup

Most people who ask for help earning a first dollar online do not need more
ideas. They need three directions that fit their actual assets, hours and
boundaries, plus one small test that costs almost nothing and can fail
honestly. This skill runs that path: ten questions, a matcher, three matched
directions from a ten-direction library, and one demand test.

The workflow is portable and self-contained. It mirrors the free guided path
at [hermesstartup.com](https://hermesstartup.com), whose open-source skill
(MIT) is at
[github.com/33hodl/hermes-startup](https://github.com/33hodl/hermes-startup);
this skill does not require that site or any account, and the agent must not
send the answers anywhere.

No income is promised. Every direction returned is a hypothesis: demand stays
unverified until a real buyer takes an action that costs them something.

## When to use this skill

- **"Help me make my first dollar"** with an AI assistant, no product yet
- **Too many ideas** and no way to choose between them
- **A previous attempt stalled** and the person wants one bounded test next
- **A skill or asset exists** but the buyer and the offer are unclear
- **Before building anything**, to price the smallest proof of demand

For offer construction after a direction is chosen, use `offer-design`; for
price point and tiers, use `pricing-strategy`; for funnel fixes, use
`page-cro` or `signup-flow-cro`.

## Inputs the skill expects

- Answers to the ten intake questions (below), one per turn
- Honest weekly hours and any budget for this month
- The skills, access and assets the person already has today
- Whom they can already reach without employer or private data
- Hard boundaries: no calls, no cold outreach, regulated topics, employer rules
- Any past attempt and why it stopped

## Clarify First

The intake is the input. Do not shorten it to three questions and guess the
rest: `assets`, `constraints` and `boundaries` change the match more than
anything else. Ask one question per turn, in plain words, and record the
answer without editing its meaning.

- **Skip is allowed.** If the person declines a question, record an empty
  answer and say the match is thinner; never push back or imply it
  disqualifies them.
- **Constraints must be concrete.** "I have 2 hours a week and no budget" is
  usable; "not much time" is not. Ask one focused follow-up for hours and
  budget.
- **Boundaries are hard filters**, not preferences. A direction that needs
  cold outreach is dropped, not down-weighted, when the person says no.
- **Never ask for employer data, account credentials or anything private.**
  The intake stays local.

## Quick Start

```bash
python3 business-growth/hermes-startup/scripts/intake_matcher.py \
  --input business-growth/hermes-startup/assets/sample_intake.json

python3 business-growth/hermes-startup/scripts/intake_matcher.py \
  --input intake.json --format json
```

Real output of the fictional sample (excerpt):

```text
Intake match — 3 of 10 potential directions (sample, not a ranking). Demand is unverified.
Signals: 5 h/week, budget $40, calls ok: False, cold outreach ok: False

1. Done-for-you document cleanup — match 52/100
   Why this person: assets and preferences mention: cv, editing, proofread, report, writing
   First proof: One paid cleanup delivered and accepted without rework.
   Demand test: Offer the cleanup to five people who already have the document in progress; pass if one pays before you build anything.

Filtered out by stated boundaries:
  - Paid one-to-one walkthrough on a skill you already teach: boundary rules out calls or meetings
```

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Three directions returned |
| 1 | Fewer than three directions had real overlap with the answers, or the boundary filters removed them; ask one more question about assets, buyers or preferences before matching again |
| 2 | Unusable input: unreadable file, invalid JSON, missing answers; one-line message on stderr |

## Tools Overview

| Tool | Input | Output | Exit codes |
|------|-------|--------|------------|
| `intake_matcher.py` | Intake JSON with the ten question ids, optional `signals` block | Three matched directions with score, the answers each matched, first proof, one demand test, and the directions filtered out by boundaries | 0 three matches, 1 fewer than three, 2 unusable input |

Stdlib only, deterministic, no network calls. `--format human|json`
(`--json` is an alias). The score is keyword and constraint overlap with the
ten-direction library in `assets/idea_library.json`; it orders which three to
show, it is not a probability of success.

## Workflows

### Workflow 1 — Run the ten-question intake

1. Explain what happens: ten private questions, a sample of three directions,
   then one small test. Say plainly that no income is promised and answers
   stay on this machine.
2. Ask the ten questions (ids and wording in
   `references/intake-guide.md`), one per turn, in the person's own register.
   Confirm the recorded answer in one line before moving on.
3. Extract hours and budget from `constraints`; confirm both numbers instead
   of assuming them.
4. Convert `boundaries` into explicit permissions (`calls_ok`,
   `cold_outreach_ok`) and state which directions those rules remove.
5. Save the ten answers plus the `signals` block as JSON. Validate before
   matching: all ten ids present, constraints numeric, no credentials or
   employer secrets in the answers.

### Workflow 2 — Match and present three of ten

1. Run the matcher:

```bash
python3 business-growth/hermes-startup/scripts/intake_matcher.py --input intake.json --format human
```

2. Present exactly three directions as a **sample of ten, not the top three**.
   For each: what it is in plain language, why it fits this person tied to a
   specific answer, the first proof to look for, one demand test, and the
   realistic time to first result.
3. Say what the score does and does not mean; never rank the three by
   expected income.
4. If the matcher exits 1, show how many survived and name the filter that
   removed the rest. Ask whether that boundary is a preference or a hard rule
   rather than quietly relaxing it.
5. End with one next action: the demand test for the direction the person
   picks. Do not return a menu of unrelated tasks.

### Workflow 3 — One demand test before any build

1. Pick the single cheapest action that a real buyer could take (prepay,
   book, send the document, ask the price).
2. Set the pass threshold before running it ("one stranger prepays", "two of
   five ask the price") and write it down.
3. Pick the route the person is allowed to use: warm outreach, one post in a
   group they already belong to, one useful free sample. No purchased lists,
   no scraped contacts, no spam.
4. Run the test, record every reply verbatim, and pass or fail on the stated
   threshold rather than on encouragement.
5. On a pass, hand off to `offer-design` with the proof attached; on a fail,
   change the buyer or the promised result once and re-test, not the whole
   idea list.

### Validation checkpoint before presenting

Each item must pass before any direction is shown:

- [ ] All ten questions were asked or explicitly skipped
- [ ] Hours and budget were confirmed by the person, not inferred silently
- [ ] Boundaries were applied as hard filters and the removed directions named
- [ ] Matcher exits 0 with three directions, or the gap is explained
- [ ] No income claim, guarantee, testimonial or scarcity appears in the output
- [ ] Output is labelled a sample of ten, demand unverified, one next action

## Decision frameworks

### Which direction to test first

| Signal in the answers | Choose | Why |
|-----------------------|--------|-----|
| Named buyers plus a skill they already pay for | The direction with the highest buyer overlap | Cheapest test: the buyer already exists |
| Assets are strong, buyers are unclear | The direction tied to `reachable_buyers` even at a lower score | A weak audience test beats a strong idea with no one to ask |
| Hours under 3 per week | Asynchronous, single-document or template directions | Fixed-scope work that fits small windows |
| Budget at zero | Tests that cost nothing but time | Never recommend paid ads or tools to someone with no budget |
| Market tolerance answer signals discomfort with rejection | A test with a low-stakes audience first | One small public post, not a week of outreach |

### When to stop the intake

| Situation | Action |
|-----------|--------|
| Fewer than five questions answered | Stop and say the match would be guesswork |
| Regulated domain named in boundaries (legal, medical, finance advice) | Keep the direction but exclude regulated advice from the offer |
| Employer conflict possible | Exclude that employer's market and its customers entirely |
| Person asks for revenue predictions | Decline to predict; offer the demand test instead |

## Anti-Patterns

### The Confident Ranker
**Mistake:** Presenting three directions as "the best three" or attaching income ranges.
**Why it happens:** Ranking feels decisive and the matcher already prints scores.
**Instead:** Say sample of ten, not a ranking; the score orders the display only. Demand is unverified until a buyer acts.

### The Skipped Interview
**Mistake:** Filling in the answers from the person's first message to save turns.
**Why it happens:** Ten questions feels slow, and the first message looks complete.
**Instead:** Ask them; guessed constraints silently remove valid directions and can recommend something a stated boundary forbids.

### The Built Thing
**Mistake:** Building a site, brand or product before any buyer has responded.
**Why it happens:** Building feels productive and is more comfortable than asking.
**Instead:** One demand test with a written pass threshold; building starts only after a pass.

### The Quiet Boundary Stretch
**Mistake:** Recommending outreach or calls after the person said no cold outreach or no calls.
**Why it happens:** Those routes score well in the library.
**Instead:** Treat boundaries as filters, name the directions they removed, and ask before changing a rule.

### The Income Promise
**Mistake:** "This usually makes $500 in the first month" to encourage action.
**Why it happens:** Enthusiasm and pattern-matching from other people's results.
**Instead:** State time to first useful result and first proof only. Another person's outcome is not evidence about this person.

## Reference Documentation

- [references/intake-guide.md](references/intake-guide.md) — the ten questions, follow-ups for vague answers, and how to record skips
- [references/demand-test-patterns.md](references/demand-test-patterns.md) — test designs by route, thresholds, and how to read a fail
- [assets/idea_library.json](assets/idea_library.json) — the ten directions, their tags, first proofs and tests
- [assets/sample_intake.json](assets/sample_intake.json) — fictional example used in the Quick Start above

Run the tools and the quality gates before submitting changes:

```bash
python3 scripts/skill_quality_scorer.py business-growth/hermes-startup
python3 business-growth/hermes-startup/scripts/intake_matcher.py --help
```

## Cross-References

- `offer-design` — build the offer once a direction survives its demand test
- `pricing-strategy` — set the first price from delivery cost and value
- `competitor-alternatives` — find what buyers use today instead
