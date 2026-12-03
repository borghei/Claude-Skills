---
name: product-research
description: >
  Continuous product discovery research operations: picks the method that fits
  the question, validates a recruiting screener, and scores insight confidence
  from evidence. Use when planning a discovery study, drafting a screener before
  recruiting opens, or deciding which synthesis claims are strong enough to act on.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: research-ops
  domain: product-discovery
  updated: 2026-07-21
  tags: [discovery, user-research, interviews, screener, synthesis, research-ops]
---

# Product Research

The operational layer of continuous product discovery: choosing a method that
actually answers the question asked, recruiting the right people without
poisoning the sample, running interviews that surface behaviour rather than
opinion, and converting a pile of session notes into insights with an honest
confidence attached.

## When to use this skill

- **A team is about to build something** and the evidence behind it is three
  sales anecdotes and a strongly held opinion
- **Choosing a method** — someone has asked for "a survey" or "some user
  interviews" before anyone has written down the question
- **Designing a screener** for a study where recruiting the wrong participants
  would be worse than not running it
- **Writing an interview guide** that has to be run consistently by several
  people across a dozen sessions
- **Synthesising evidence into insights** after a round of discovery, with a
  defensible confidence level on each claim
- **Standing up a continuous discovery cadence** — a repeatable weekly rhythm
  rather than one-off project research

## Inputs the skill expects

- The decision the research feeds, and who makes it
- The question in interrogative form — what you do not know, not what you want
  confirmed
- Decision reversibility — can this be undone in a sprint, or is it a one-way door
- Timeline and budget for the study
- Access to participants: existing customers, prospects, panel, or none
- Existing evidence already on hand (tickets, session recordings, sales calls)

## Clarify First

Before generating, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **The decision this research informs, and its reversibility:** a one-way door justifies weeks of evidence; a reversible change is often better answered by shipping an experiment.
- **The question in interrogative form:** "do users want X" and "how do users currently accomplish X" call for completely different methods.
- **Participant access:** whether you can reach real users determines whether the plan is feasible at all, and it is the constraint teams discover last.
- **Timeline:** a two-day answer and a three-week answer are different studies, not the same study rushed.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflows

### Workflow 1 — Pick the method before anyone books a session

1. Write the question in interrogative form. If it starts with "should we," it
   is a decision, not a research question — rewrite it as what you would need to
   know to decide.
2. Classify the question: generative (what is going on), evaluative (does this
   work), or descriptive (how many, how often).
3. Rate decision reversibility and state the timeline and participant access.
4. Run the recommender. It returns a primary method, a cheaper fallback, the
   minimum sample, and the methods it explicitly ruled out with reasons.
5. If the recommendation is "ship an experiment instead," take that seriously.
   For reversible decisions, an experiment usually beats a study on both speed
   and evidence quality.

```bash
python3 research-ops/product-research/scripts/method_recommender.py \
  --input research-ops/product-research/assets/sample_research_question.json \
  --format text
```

### Workflow 2 — Validate the screener before recruiting opens

1. Draft the screener: qualifying criteria, disqualifying criteria, and the
   items that test each.
2. Run the validator. It checks for transparent qualifying answers, missing
   disqualification logic, professional-respondent exposure, quota coverage,
   and criteria that no item actually tests.
3. Fix every `fail`. A screener defect costs you the whole study — you find out
   only during the sessions, by which point the incentives are spent.

```bash
python3 research-ops/product-research/scripts/screener_validator.py \
  --input research-ops/product-research/assets/flawed_screener.json
```

Real output (excerpt):

```
Verdict: NOT READY TO FIELD

Findings: 6 fail, 7 warn
  [FAIL] C2: criterion 'Handles 200+ tickets a week' is not tested by any item — it will not be enforced
         input: "Handles 200+ tickets a week"
         fix: write a screener item for C2 and list its id in tested_by, or delete the criterion
  [FAIL] Q1: item text reveals that it is a trap item — remove the hint
         input: "Do you use a helpdesk daily? This is a decoy question."
         fix: reword the question so it does not say it is a decoy or invented
...
FIX 6 fail, 7 warn
```

### Workflow 3 — Score insight confidence during synthesis

1. Draft each candidate insight as a claim, and attach the evidence items that
   support it — each with its source type, participant, and whether it is
   observed behaviour or reported opinion.
2. Run the scorer. It weights observed evidence above reported evidence, rewards
   source and participant diversity, and penalises claims resting on a single
   session or a single channel.
3. Ship only the insights scoring `moderate` or above as decision inputs.
   Everything below that is a hypothesis and must be labelled as one.

```bash
python3 research-ops/product-research/scripts/insight_confidence_scorer.py \
  --input research-ops/product-research/assets/sample_evidence.json \
  --format text
```

## Exit codes

All three scripts share one contract; every command also accepts `--format text|json`
(`--json` is a legacy alias) and `--output FILE`.

| Code | Meaning |
|------|---------|
| 0 | `method_recommender`: a method fits. `screener_validator`: no `fail` findings (warnings allowed; `--strict` makes warnings exit 1). `insight_confidence_scorer`: every insight meets `--min-band`. |
| 1 | Findings to act on: no method fits the constraints, the screener has `fail` findings, or at least one insight is still a hypothesis. |
| 2 | Unusable input: missing file, invalid JSON, wrong shape, missing required field. One-line message on stderr, no traceback. |

Evidence items must carry an explicit `kind` (observed, artefact, reported, inferred);
nothing is defaulted. Scoring weights, the 300 sessions-per-week experiment floor and the
200 incentive threshold are internal heuristics, not published benchmarks.

## Decision frameworks

### Method by question type

The mappings and sample sizes below are practitioner heuristics, not sourced benchmarks.


| Question type | Example | Primary method | Minimum sample |
|---------------|---------|----------------|----------------|
| Generative — what is going on | "How do support agents currently triage tickets?" | Contextual inquiry or semi-structured interview | 6-8 |
| Evaluative — does this work | "Can users complete onboarding unaided?" | Moderated usability test | 5-8 |
| Comparative — which is better | "Which of two flows converts?" | A/B experiment | Powered by traffic |
| Descriptive — how many, how often | "What share of accounts hit this limit?" | Instrumentation or log analysis | Full population |
| Prioritisation — which matters most | "Which of five problems is most acute?" | Survey with forced trade-offs | 100+ |
| Desirability — would people want this | "Would customers use X?" | Painted-door or pre-commitment test | Traffic-dependent |
| Diagnostic — why did this drop | "Why did activation fall 12%?" | Funnel analysis first, then targeted interviews | 5-6 after analysis |

The pattern worth internalising: **quantitative methods tell you what and how
many; qualitative methods tell you why and how.** Reaching for interviews to
answer a "how many" question, or for a survey to answer a "why" question, is the
most common and most expensive method error in product research.

### Reversibility gate

| Decision type | Evidence bar | Typical spend |
|---------------|--------------|---------------|
| **Reversible in a sprint** | Ship it behind a flag and measure | Hours. Research here is usually waste. |
| **Reversible in a quarter** | 5-6 interviews or one experiment | Days |
| **Costly to reverse** — pricing, data model, public API | Mixed methods; qual for the why, quant for the size | 1-3 weeks |
| **One-way door** — platform, contract, market entry | Triangulated across 3+ independent sources | Weeks, and worth it |

Match evidence spend to reversibility, not to how interesting the
question is. The most common research-ops failure is not too little research —
it is expensive research on reversible decisions while one-way doors get decided
on intuition.

### Saturation — when to stop interviewing

Track new themes per session. Stop when two consecutive sessions produce no new
theme.

| Sessions run | Typical state |
|--------------|---------------|
| 1-3 | Every session is new. Do not synthesise yet — you are pattern-matching on noise. |
| 4-6 | Themes start repeating. First real patterns appear. |
| 7-9 | Saturation for a homogeneous segment. Diminishing returns set in hard. |
| 10-12 | Needed only when covering 2+ distinct segments — treat each segment as its own count. |
| 15+ | Almost always over-research, unless the segments are genuinely many |

The count that matters is **per segment**, not in total. Eight sessions spread
across four segments is two per segment, which is anecdote.

## Anti-Patterns

### The Confirmation Study
**Mistake:** Running research after the decision is made, with a question phrased
to validate it — "we want to check users like the new dashboard."
**Why it happens:** The team needs air cover for a choice already funded, and
nobody wants to be the person whose study kills the roadmap item.
**Instead:** Write down, before recruiting, what result would cause you to change
course. If no such result exists, cancel the study and save the money — you are
buying decoration, not evidence. Getting that sentence written is also the
fastest way to discover the decision was never really open.

### Asking Users to Design
**Mistake:** "What features would you like to see?" and treating the answers as a
roadmap.
**Why it happens:** It feels maximally user-centred, and it produces concrete
output quickly.
**Instead:** Ask about the last time they hit the problem — what they were doing,
what they tried, what it cost them. People are reliable reporters of their own
experience and unreliable designers of solutions. Extract the problem from the
story; the solution is your job.

### Sample of Convenience
**Mistake:** Interviewing whoever answers the recruiting email — usually your
most engaged power users — and generalising to the whole base.
**Why it happens:** They respond fastest, they are pleasant to talk to, and the
sessions feel productive.
**Instead:** Recruit against a quota that includes the segments you most need to
hear from — churned users, low-engagement accounts, people who evaluated you and
chose a competitor. Those are harder to reach and worth several times more per
session. If you can only get power users, say so explicitly in the writeup and
scope the conclusion to them.

### Synthesis by Highlight Reel
**Mistake:** Building the findings deck from the most quotable moments across
sessions.
**Why it happens:** Vivid quotes are persuasive and memorable, and a striking
quote from one participant carries more weight in a readout than a pattern
across six.
**Instead:** Count first, quote second. Establish how many participants exhibited
each theme, then select a quote to illustrate a theme you have already
quantified. A quote is an illustration of evidence, never the evidence itself.

### Research Theatre on a Reversible Decision
**Mistake:** A three-week study to decide something that could be shipped behind
a flag on Tuesday and measured by Friday.
**Why it happens:** A research process exists, so it gets applied uniformly
regardless of what is at stake.
**Instead:** Run the reversibility gate first. If the decision is reversible in a
sprint, ship the experiment — it produces better evidence (observed behaviour at
real scale) faster and cheaper than any study. Reserve the research capacity for
the one-way doors that are currently being decided on nothing at all.

## Files

| File | Purpose |
|------|---------|
| `scripts/method_recommender.py` | Recommends a research method from question type, reversibility, timeline, and access |
| `scripts/screener_validator.py` | Checks a screener for transparency, missing disqualification logic, and quota coverage |
| `scripts/insight_confidence_scorer.py` | Scores insight confidence from evidence count, type, and source diversity |
| `references/method-selection-guide.md` | Every method with cost, sample, output, and the questions it cannot answer |
| `references/interview-craft.md` | Guide construction, probing technique, moderator failure modes, synthesis mechanics |
| `assets/interview-guide-template.md` | The structure a semi-structured discovery guide ships in |
| `assets/sample_*.json` | Sound inputs for each tool (exit 0) |
| `assets/flawed_*.json` | Deliberately flawed inputs (exit 1) |
| `assets/malformed_*.json` | Unusable inputs (exit 2) |
| `assets/contract.json` | Contract runs checked by `scripts/skill_contract_check.py` |

## Scope & Limitations

**In Scope:**
- Method selection with `method_recommender.py` from question type, decision reversibility, timeline and participant access, returning a primary method, a cheaper fallback, a minimum sample and ruled-out methods
- Screener checks with `screener_validator.py` for transparent qualifying answers, missing disqualification logic, professional-respondent exposure, quota coverage and untested criteria
- Insight confidence scoring with `insight_confidence_scorer.py`, weighting observed behaviour above reported opinion and rewarding source and participant diversity
- The reversibility gate, saturation guidance, interview craft reference and an interview guide template

**Out of Scope:**
- Writing the findings brief or readout (see `product-team/research-summarizer/`)
- Designing and analyzing A/B experiments (see `product-team/ab-test-setup/`)
- Market sizing and market surveys (see `research-ops/market-research/`)
- Recruiting operations such as panel sourcing, scheduling and incentive payments

**Important Caveats:**
- The method recommender is rule-based and returns a starting point. It does not know the team's skills, tools or budget beyond what is entered.
- The screener validator checks the screener's structure. It cannot tell whether a real respondent answered honestly.
- Confidence scores depend on how the user labels each evidence item, for example observed versus reported. The tools do not read session recordings, tickets or notes.
