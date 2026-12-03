---
name: reflect
description: >
  Scores a prediction log for calibration (Brier score, per-bucket and per-domain
  gaps with corrected confidences) and turns a commitment log into cadence-specific
  reflection prompts with chronic-carry decisions. Use when running a weekly or
  quarterly review, checking whether your confidence can be trusted, or when
  reflection keeps producing notes instead of change.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: personal-productivity
  domain: personal-effectiveness
  updated: 2026-07-21
  tags: [reflection, calibration, brier-score, forecasting, commitments]
---

# Reflect

Structured reflection at daily, weekly, and quarterly cadence that ends in a
changed behaviour rather than a paragraph of feelings. The mechanism is testing
recorded beliefs against outcomes: written predictions scored for calibration,
and commitments tracked for whether they actually held.

**Boundary with `weekly-review`:** that skill runs the weekly operating cadence —
what happened, what is next, priorities and blockers. This one is the learning
layer on top: was my judgement any good across weeks and quarters, and what
should change as a result. Run them back to back, operating review first, using
its output as this skill's raw material. Do not duplicate the wins/blockers
synthesis here.

## When to use this skill

- Your reviews produce pleasant notes but nothing ever changes as a result
- You want to know whether to trust your own confidence when making a call
- Delivery dates keep slipping and you suspect the estimates, not the execution
- The same commitment has been carried for months without progress or a decision
- It is quarter end and you need to score judgement, not just report outcomes
- You are starting a prediction log and want a scoring method rather than a journal

## Inputs the skill expects

- A prediction log — `statement`, `confidence`, and `outcome` once resolved
- A commitment log — `text`, `status` (kept/missed/partial/open), optional `due` and `carried_cycles`
- The cadence you are running: daily, weekly, or quarterly
- A reference date for overdue calculations (passed explicitly — the tools never read the clock)
- Optionally a `domain` per prediction, which is where the most actionable signal appears

## Clarify First

Before generating, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Which cadence is being run:** daily, weekly, and quarterly ask genuinely different questions; the wrong set produces either triviality or an hour-long session that gets skipped.
- **Whether resolved predictions exist:** below 20 resolved, calibration is too noisy to act on and the honest output is "keep logging," not a score.
- **Whether a weekly operating review already runs:** determines whether this layers on top or has to carry the operating cadence too.
- **Carry-count history on open commitments:** the three-cycle rule is the sharpest mechanic here and needs the count to fire.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflows

### Workflow 1 — Score prediction calibration

Quarterly. The step that converts reflection from storytelling into measurement.

1. Resolve every prediction past its date — true or false, no revising the
   original confidence.
2. Run the scorer with 5 buckets (10 buckets need roughly 50+ predictions to be
   readable).
3. Read the calibration table first: gaps above 10 points in buckets holding 5+
   predictions are real bias, not noise.
4. Read the domain breakdown — bias is rarely uniform, and the worst domain is
   usually your own delivery dates.
5. Pick exactly one correction and re-measure over a full quarter.

```bash
python3 personal-productivity/reflect/scripts/calibration_scorer.py \
  --input personal-productivity/reflect/assets/flawed_predictions.json \
  --buckets 5
```

The decomposition is computed over distinct confidence values, so `--buckets`
changes only the displayed table and never the statistics. Verify the identity
`BS = REL - RES + UNC` and the other scoring invariants at any time:

```bash
python3 personal-productivity/reflect/scripts/calibration_scorer.py --selftest
```

Isolate a single domain once you know where the bias lives:

```bash
python3 personal-productivity/reflect/scripts/calibration_scorer.py \
  --input personal-productivity/reflect/assets/flawed_predictions.json \
  --domain delivery --buckets 5 --format json
```

### Workflow 2 — Generate a cadence-appropriate prompt set

Weekly, or at whichever cadence you are running.

1. Update commitment statuses from the past cycle — kept, missed, partial, open.
2. Increment `carried_cycles` on anything that rolled over again.
3. Run the generator for the cadence, with today's date for overdue detection.
4. Work the core prompts, then the accountability prompts — each of those needs
   a decision, not a note.
5. Satisfy the closing requirement. If nothing changed, the session was
   journaling.

```bash
python3 personal-productivity/reflect/scripts/reflection_prompt_generator.py \
  --input personal-productivity/reflect/assets/flawed_commitments.json \
  --cadence weekly --as-of 2026-07-21
```

Quarterly, where structural change is allowed — note the quarterly log carries
`carried_cycles`, which is what fires the three-cycle rule:

```bash
python3 personal-productivity/reflect/scripts/reflection_prompt_generator.py \
  --input personal-productivity/reflect/assets/flawed_commitments_quarterly.json \
  --cadence quarterly --as-of 2026-07-21 --format json
```

### Workflow 3 — Run the quarterly reflection end to end

90 minutes, once a quarter. The only cadence where role, commitments, and method
are on the table.

1. Score the prediction log (20 min) — Workflow 1.
2. Read the quarter's weekly reflections in one sitting (15 min). Individually
   unremarkable; in a batch they expose patterns invisible at weekly resolution.
3. Work the quarterly prompts from `assets/quarterly-reflection-template.md` (20 min).
4. Decide (20 min): kill one commitment, change one method, and give every
   chronic commitment an explicit date/delegate/kill decision.
5. Write next quarter's predictions with confidence numbers (15 min).

```bash
python3 personal-productivity/reflect/scripts/reflection_prompt_generator.py \
  --input personal-productivity/reflect/assets/flawed_commitments_quarterly.json \
  --cadence quarterly --as-of 2026-07-21
```

## Exit codes

Both scripts: `0` no findings, `1` findings to act on, `2` unusable input (missing file, invalid
JSON, empty log, unknown status, non-numeric confidence, outcome that is not true/false/pending (so no "yes"/"no"), confidence between 1 and 2, bad
date). Errors are one line on stderr, never a traceback. `--format text|json` (`--json` is an alias).

- Scorer findings: fewer than 20 resolved, a bucket or domain off by more than 10 points with 5+
  predictions, skill score at or below zero. Each quotes the log and gives the corrected confidence.
  These cut-offs are this skill's heuristics.
- Generator findings: any missed, partial, overdue or chronic commitment, or keep rate under 60%.
  Pending predictions and open commitments are reported as such, never scored.
- `assets/` holds a sound, a flawed and a malformed log for each tool (`sample_*`, `flawed_*`,
  `malformed_*`), exercised by `assets/contract.json`.

Real output, excerpt (`python3 scripts/calibration_scorer.py --input assets/flawed_predictions.json --buckets 5`, exit 1; `...` marks omitted lines):

```
Read 30 predictions: 27 resolved, 3 pending (pending are not scored)
Brier 0.294 (lower is better; 0.25 = always saying 50%) | skill vs base rate -0.19
stated         n    said   actual     gap  verdict
40%-60%        4     55%      25%    +30%  too-few
60%-80%       14     67%      71%     -4%  calibrated
80%-100%       9     87%      44%    +42%  overconfident

...
Findings:
  1. [bucket-overconfident] stated 80%-100% (mean 87%, n=9) but 44% came true (gap +42%, threshold +/-10% with n>=5)
     Fix: Next time you would write 87% in this range, write 44%.
  2. [domain-overconfident] domain 'delivery': n=9, Brier 0.450, gap +32%
     Fix: Shift every 'delivery' confidence by -32% (toward the observed hit rate) for one quarter, then re-score.
  3. [no-skill] skill score -0.19 (at or below the always-say-the-base-rate baseline); worst call [P1] 90% -> no: 'The migration ships before end of Q2'
     Fix: Log predictions you could be wrong about, with a concrete date; if it stays at or below zero next quarter, drop the confidence numbers toward the base rate.
...
FIX 3 issues
```

## Decision frameworks

### Cadence selection

| Cadence | Time | Question it answers | Skip it when |
|---|---|---|---|
| Daily | 5 min | What did today prove me wrong about? | Time is short — this is the optional layer |
| **Weekly** | 20 min | Did my commitments hold, and what pattern explains the misses? | **Never — this is the load-bearing cadence** |
| Quarterly | 90 min | Is my judgement calibrated, and what structural thing must change? | Never; it is the only place structural change happens |

**Start with weekly only (heuristic).** The most common failure is starting daily
because it looks smallest, missing three days, and abandoning everything. Weekly
carries most of the value and survives a missed week without collapsing.

### Reading a Brier score

The bands below are this skill's rules of thumb, not published standards. Only the 0.25 line is exact: it is the score of always saying 50%.

| Brier | Reading |
|---|---|
| < 0.10 | Excellent — or the predictions were too easy; check the skill score |
| 0.10-0.15 | Strong |
| 0.15-0.20 | Good (heuristic) |
| 0.20-0.25 | Weak — approaching a coin flip |
| > 0.25 | Worse than always saying 50%. Your confidence is actively misleading you |

The score decomposes into **reliability** (miscalibration — lower better) and
**resolution** (discrimination — higher better). The common pattern is decent
reliability with near-zero resolution: you have learned to hedge everything to
the base rate, which is safe and useless. The reverse — sharp judgement, wrong
numbers — is more valuable, because numeric calibration is easy to correct and
directional judgement is not.

### Commitment keep rate

The 60% and 85% bands are heuristics, not benchmarks.

| Keep rate | Reading | Action |
|---|---|---|
| > 85% | Under-committing; commitments are safe rather than execution strong | Commit to something that might fail |
| 60-85% | Healthy | Continue |
| < 60% | Committing to more than you deliver | **Cut the number of commitments before trying to improve execution** |

The instinct at a low keep rate is to try harder, which reliably fails — the
cause is volume, not effort. Halve the commitments and the rate usually recovers
on its own.

### The three-cycle rule (heuristic)

A commitment carried three cycles without progress is not waiting for time; it
is waiting for a decision you keep declining to make. Carrying it a fourth time
*is* the decision — to never do it — so make it explicitly: commit to a date,
delegate it, or kill it.

### Where overconfidence concentrates

General patterns reported in the forecasting literature, not measured here and not tied to one source; your own log decides.

| Domain | Typical bias |
|---|---|
| **Your own delivery dates** | **Commonly overconfident (planning fallacy)** |
| Sales / deal closing | Overconfident; role-required optimism leaks in |
| Competitor timing | Overconfident on when, decent on what |
| Other teams' delivery | Better calibrated — no inside view to be optimistic with |
| Metrics and trends | Reasonably calibrated; anchored to observable history |
| Hiring outcomes | Often underconfident; rejection memories are salient |

If you log only one category, log your own delivery dates: largest bias, fastest
resolution cycle, most immediate payoff in planning.

## Anti-Patterns

### Reflection as Journaling
**Mistake:** Writing a thoughtful account of how the period went, feeling clarified, and changing nothing.
**Why it happens:** Writing is pleasant and feels productive; deciding is uncomfortable and can be wrong. Given a prompt with no wrong answer — "how did the week go?" — the session drifts to narration.
**Instead:** Require every session to close with a named change, phrased as a rule rather than an intention. "No meetings before 11:00 on Tuesdays and Thursdays" is testable next week; "be better about deep work" can survive years unkept. If a session produces no rule, mark it as journaling in the log — after three consecutive entries, the prompts are wrong and need replacing.

### Reflecting Against Memory Instead of Records
**Mistake:** Asking "was I right about that?" and consulting recollection for the answer.
**Why it happens:** It does not feel like a failure mode. Memory reconstructs rather than replays, and it edits the prior belief toward the known outcome — so you sincerely remember having been less surprised, and having assigned more probability to what happened, than you did.
**Instead:** Write predictions with explicit confidence numbers before outcomes are known, and treat the log as append-only. The number written in advance is the only thing later reflection cannot quietly rewrite. This is precisely why calibration scoring is the core of the practice rather than an optional extra.

### Only Predicting Safe Things
**Mistake:** Filling the prediction log with claims you are already confident about, then reading the excellent Brier score as evidence of good judgement.
**Why it happens:** A bad score feels like a grade, so the log drifts toward things that will score well. Predicting "the sun rises tomorrow" at 99% produces a superb Brier and teaches nothing.
**Instead:** Watch the skill score, which compares you against always predicting the base rate. At or below zero, your forecasts carry no information beyond knowing how often things generally go your way. Deliberately log predictions you might be wrong about — finding your errors is the log's only job, and a log with no errors in it has failed at it.

### Scoring Too Often
**Mistake:** Reviewing calibration monthly or after every significant miss, then adjusting the approach each time.
**Why it happens:** A bad outcome creates an urge to fix something immediately, and the log is right there.
**Instead:** Score quarterly. With 15-30 predictions per quarter, a month yields too few resolved items to distinguish bias from luck, and reacting to that noise produces exactly the thrashing the practice exists to eliminate. Apply one correction per quarter and hold it for a full cycle — changing several things at once means you learn nothing about which of them worked.

## Files

| File | Purpose |
|---|---|
| `scripts/calibration_scorer.py` | CLI entry point: assembles the report (Brier, Murphy decomposition, calibration table, per-domain breakdown, skill score vs base rate, worst-calls list), renders text/JSON, and runs `--selftest` asserting 12 scoring invariants (against `assets/flawed_predictions.json`) |
| `scripts/calibration_core.py` | Scoring internals imported by `calibration_scorer.py`: log loading, record normalisation, Murphy decomposition (exact — grouped on distinct forecast values, independent of `--buckets`), bucketing, per-domain stats, and the significance thresholds |
| `scripts/reflection_prompt_generator.py` | Cadence-specific prompt sets with per-commitment accountability prompts, keep-rate interpretation, and a closing requirement |
| `references/calibration-and-forecasting.md` | Writing scoreable predictions, Brier and skill-score interpretation, Murphy decomposition, domain-specific bias table, correction protocols |
| `references/reflection-cadences.md` | Daily/weekly/quarterly prompt sets, the boundary with the weekly operating review, three-cycle rule, keep-rate bands, what makes reflection fail |
| `assets/prediction-log-template.md` | Prediction-log format, confidence conventions, weekly resolution ritual, quarterly scoring table |
| `assets/quarterly-reflection-template.md` | Timed 90-minute quarterly agenda with the kill list, chronic-commitment decisions, and next-quarter predictions |
| `assets/sample_predictions.json` | Sound log: 40 resolved, 1 pending, calibrated (exit 0) |
| `assets/flawed_predictions.json` | 30 predictions (27 resolved, 3 pending) with delivery-date overconfidence (exit 1) |
| `assets/malformed_predictions.json` | Non-numeric confidence (exit 2) |
| `assets/sample_commitments.json` | Sound week: 3 kept, 2 open and not yet due (exit 0) |
| `assets/flawed_commitments.json` | One week, 10 items with two chronic carries (exit 1) |
| `assets/malformed_commitments.json` | Unknown status (exit 2) |
| `assets/flawed_commitments_quarterly.json` | One quarter, 18 items, four chronic carries, three overdue (exit 1) |

## Scope & Limitations

**In Scope:**
- Calibration scoring of a prediction log: Brier score, Murphy decomposition, calibration table, per-domain breakdown, skill score against the base rate, and worst calls (`calibration_scorer.py`, with `--selftest` for the scoring invariants).
- Cadence-specific prompt sets for daily, weekly and quarterly reflection, with per-commitment accountability prompts, keep-rate reading and a closing requirement (`reflection_prompt_generator.py`).
- The three-cycle rule, keep-rate bands and a table of where overconfidence concentrates.
- A prediction-log template and a timed 90-minute quarterly reflection agenda.

**Out of Scope:**
- The weekly operating review of wins, blockers and next-week priorities (see `personal-productivity/weekly-review/`).
- Team retrospectives (see `project-management/sprint-retrospective/`).
- Leadership coaching for executives (see `c-level-advisor/executive-mentor/`).
- Mental health or therapeutic support.

**Important Caveats:**
- The tools read JSON logs the user keeps. They do not read calendars, task managers or journals, and they never read the clock; dates are passed in.
- Below about 20 resolved predictions, the calibration score is too noisy to act on.
- The score covers only the predictions logged. A log of easy predictions produces a good score that says little about judgement.
- Outcomes are resolved by the user. The tools cannot check whether a prediction came true.
