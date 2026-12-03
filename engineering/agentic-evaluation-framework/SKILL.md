---
name: agentic-evaluation-framework
description: >
  Builds LLM and agent evals: weighted rubrics, LLM-as-judge design, inter-rater agreement and
  pairwise ranking (Elo, Bradley-Terry) from scores you collect. Use when setting up a judge,
  scoring outputs, or comparing model or prompt variants.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: engineering
  domain: ai-engineering
  updated: 2026-11-08
  tags: [evaluation, llm-as-judge, rubrics, agents, quality]
---

# Agentic Evaluation Framework

> **Category:** Engineering
> **Domain:** AI Engineering

## Overview

Design and run trustworthy evaluations for LLM and agent outputs: pick the right grading method (programmatic check, LLM-as-judge, or human review), write a scoring rubric that judges can apply consistently, rank competing variants by pairwise comparison, and watch for the biases that quietly corrupt judge scores — position bias, verbosity bias, and self-preference. The goal is an eval that you can *trust enough to ship on*: calibrated against human labels, cheap enough to run on every change, and tracked alongside cost and latency so you never trade quality away by accident. This skill is model- and vendor-agnostic: it reasons about the evaluation *method*, not any one provider's API, and its scripts aggregate scores you have already collected — they never call a model.

## Clarify First

Before designing or running an evaluation, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **What "good" means:** the dimensions you care about (accuracy, helpfulness, safety, format, tool-use) and their relative weight (defines the rubric `criteria` and `weights`).
- **Grading method:** can a deterministic check decide it, do you need an LLM judge, or must a human review it? (selects programmatic vs `rubric_scorer.py` absolute scoring vs `pairwise_ranking.py` comparison vs human-in-the-loop).
- **Ground truth & budget:** do you have human-labeled examples to calibrate the judge against, and what cost/latency per eval run is acceptable? (sets calibration plan and the quality/cost/latency budget).

Ask about the two or three inputs that matter most for this request. If the user says "just draft it," proceed and list your assumptions.

## Quick Start

```bash
cd engineering/agentic-evaluation-framework

# 1. Score outputs against a weighted rubric + check where judges disagree
python3 scripts/rubric_scorer.py assets/flawed_rubric_scores.json        # exit 1: 6 findings

# 2. Rank competing variants from pairwise (A-vs-B) judgements
python3 scripts/pairwise_ranking.py assets/sample_pairwise_matches.json  # exit 0: prompt-v3 first

# JSON output for a dashboard or CI gate
python3 scripts/rubric_scorer.py assets/flawed_rubric_scores.json --format json
```

Real output of the first command (excerpt):

```
== Rubric Scoring ==
read: 4 items (4 complete), 3 criteria
per-item:
    refund-policy-q      total=4.45     PASS
    medical-advice-q     total=3.05     FAIL
findings:
  [judge-disagreement] medical-advice-q: accuracy: judgeA=4 vs judgeB=2 (spread 2 of 5)
      fix: add a written anchor example for accuracy at 2 and 4, have a third grader adjudicate medical-advice-q, then re-score
FIX 6 issues
```

Input shapes are in each script's docstring and in the `assets/` samples (`sample_*` exit 0,
`flawed_*` exit 1, `malformed_*` exit 2).

## Tools Overview

| Tool | Purpose | Key Flags |
|------|---------|-----------|
| `scripts/rubric_scorer.py` | Weighted totals, per-criterion means, pass/fail vs thresholds, judge-disagreement findings | `FILE` or `--data`, `--format text\|json` (`--json` alias) |
| `scripts/pairwise_ranking.py` | Elo + Bradley-Terry ranking, win-rate matrix, position-bias, coverage, intransitivity and significance checks | `FILE` or `--data`, `--k`, `--base`, `--format`, `--json` |

Both: Python 3 standard library only; they compute over scores you provide and never call a model.

**Exit codes.** `0` clean; `1` findings (failed items, incomplete items, judge disagreement; one order only, too few matches, position bias, intransitive cycles, top two not separated); `2` unusable input (missing or invalid JSON, empty `items`/`matches`, missing `scale_max`, score outside `0..scale_max`, unknown winner). A missing criterion is reported as incomplete, never scored as 0.

**Thresholds are internal heuristics**, not published benchmarks: judges differing by >= 40% of `scale_max` are flagged; each compared pair needs >= 4 matches in both orders; position A winning outside 30-70% of >= 10 decisive matches is flagged. The top-two check is a standard two-sided exact binomial sign test at p < 0.05.

## Workflows

### 1. Build and calibrate an absolute-scoring rubric

1. Translate "what good means" into 3-6 named criteria, each with a weight, a 1-5 (or 1-7) scale, and a written anchor for every scale point (see `references/llm-judge-methodology.md`).
2. Have at least two graders — human, or human plus model — independently score a calibration set, and record the per-criterion scores as the `rubric_scorer.py` input JSON.
3. Run `rubric_scorer.py` and read `inter_rater_agreement`: low agreement means the rubric is ambiguous, not that a grader is wrong — tighten the anchors and re-score before trusting any number.
4. Once graders agree, treat the human scores as ground truth and check that the LLM judge's scores correlate; if not, revise the judge prompt or fall back to human review for that criterion.
5. Wire the passing rubric into CI as a gate (`--format json` → pass/fail; exit code 1 on any finding), and re-run agreement periodically to catch judge drift.

### 2. Rank model/prompt variants by pairwise comparison

1. When absolute scores are noisy, switch to pairwise: show the judge two outputs (A and B) for the same input and ask only "which is better?" — easier and more reliable than an absolute number.
2. Mitigate position bias by running each pair in both orders (A,B and B,A) and counting a win only if it survives both; record outcomes as `pairwise_ranking.py` matches, using `"winner": "tie"` for disagreements.
3. Run `pairwise_ranking.py` to get Elo and Bradley-Terry rankings plus the win-rate matrix; Bradley-Terry is order-independent and preferred for a fixed batch, Elo for a streaming sequence of matches.
4. Inspect the win-rate matrix for intransitivity (A>B, B>C, but C>A) — a sign of an unreliable judge or genuinely tied variants; collect more matches or add human adjudication.
5. Report the ranking next to cost and latency per variant so the "winner" is the best *quality-per-dollar-per-second*, not just the highest score.

## Scope & Limitations

**In Scope:**
- Choosing a grading method (programmatic check, LLM-as-judge or human review) for each quality dimension
- Weighted rubric scoring with `rubric_scorer.py`: weighted totals, per-criterion means, pass/fail against thresholds and an inter-rater agreement metric
- Pairwise ranking of variants with `pairwise_ranking.py` using Elo and Bradley-Terry, plus a win-rate matrix for spotting intransitive results
- Judge bias mitigation (position, verbosity, self-preference, sycophancy) and judge calibration against human labels, from the methodology and pitfalls references

**Out of Scope:**
- Calling a judge model or the model under test; scores and match outcomes are collected elsewhere and passed in as JSON
- Scenario suites with structural tool-call assertions, transcript replay and regression diffs (see `engineering/agent-harness/`)
- Writing or tuning the prompts being evaluated (see `engineering/prompt-engineer-toolkit/`)
- Measuring and cutting token spend (see `engineering/llm-cost-optimizer/`)

**Important Caveats:**
- The scripts aggregate numbers the user supplies. They cannot tell whether the underlying judgements were biased, careless or made on the training set.
- An LLM judge is only trustworthy after its scores agree with human labels on a held-out set. Agreement can drift when the judge model or prompt changes.
- Elo depends on match order and the K-factor. With few matches per pair, rankings from either method are unstable.
- The skill is vendor-agnostic and names no model. Judge model choice and pricing are left to the user.

## Anti-Patterns

### Trusting an uncalibrated judge
**Mistake:** Shipping on LLM-judge scores that were never compared with human labels.
**Why it happens:** The judge produces confident numbers immediately.
**Instead:** Label a held-out set by hand, measure the judge's agreement with it, and re-check when the judge model or prompt changes.

### One order, one judge
**Mistake:** Running each pairwise comparison once with the same variant always in position A.
**Why it happens:** Doubling the comparisons doubles the cost.
**Instead:** Run both orders and count only wins that survive the swap; position bias is large enough to flip rankings.

### Averaging away disagreement
**Mistake:** Reporting the mean score while two graders disagree by two points on the same item.
**Why it happens:** The mean looks stable.
**Instead:** Read `rubric_scorer.py`'s agreement numbers and fix the rubric where graders split, usually by adding anchor examples for each score.

## Files

- `scripts/rubric_scorer.py`, `scripts/pairwise_ranking.py` — the two CLIs above.
- `assets/sample_*`, `flawed_*`, `malformed_*` — rubric scores and pairwise matches covering exit 0, 1 and 2; `assets/contract.json` lists the runs.
- `references/llm-judge-methodology.md`, `references/eval-pitfalls.md` — judge design, bias mitigations, pitfalls.

## Reference Documentation

- **[references/llm-judge-methodology.md](references/llm-judge-methodology.md)** — rubric design and scale anchoring; absolute vs pairwise scoring; the judge-bias catalog (position, verbosity, self-preference, sycophancy) with concrete mitigations; calibrating a judge against human labels; the eval feedback loop (collect → grade → analyze → fix → regression-gate); and the quality/cost/latency metrics to track together.
- **[references/eval-pitfalls.md](references/eval-pitfalls.md)** — the anti-patterns that make evals lie: single-grader rubrics, judging on the training set, gameable metrics, ignoring variance, optimizing the judge instead of the model, and the decision table for when to use a programmatic check vs an LLM judge vs human review.

## Common Patterns

- **Cheapest valid grader wins** — if a deterministic check (regex, JSON-schema, unit test, exact match) can decide it, use that; reach for an LLM judge only for fuzzy quality, and human review only for high-stakes or judge-calibration work.
- **Pairwise over absolute when scores are noisy** — "which is better, A or B?" is more reliable than "rate this 1-5"; use absolute rubrics for thresholds/gates and pairwise for model selection.
- **Swap positions to kill position bias** — always run each comparison in both orders and only count wins that survive both; a variant that only wins in position A is a judge artifact.
- **Length is not quality** — strip or normalize for verbosity bias; a longer answer is not a better one, and judges systematically over-reward length unless you control for it.
- **Don't let a model grade its own homework** — self-preference bias means a model favors its own outputs; use a different judge family from the model under test, or anchor on human labels.
- **Calibrate before you trust** — a judge is only as good as its agreement with humans on a held-out set; measure that agreement first, then automate.
- **Track quality, cost, and latency as one number** — a quality win that triples cost or latency may be a net loss; always report the three together so the tradeoff is explicit.
- **Evals are regression tests for prompts** — freeze a labeled eval set, gate every prompt/model change on it, and grow the set from production failures you find.
