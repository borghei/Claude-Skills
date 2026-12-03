---
name: interview-system-designer
description: >
  Design interview loops, competency rubrics and question banks, and check interviewer
  calibration on exported interview results. Use when designing an interview process for a
  role and level, writing scorecards or questions, or when interviewers' scores or hire rates
  seem to drift or differ between groups.
license: MIT + Commons Clause
metadata:
  version: 1.2.0
  author: borghei
  category: engineering
  domain: hiring
  updated: 2026-11-08
  tags:
    - interviews
    - hiring
    - question-bank
    - calibration
    - competencies
---
# Interview System Designer

Design a structured interview loop for a role and level, write the questions and the rubric each interviewer scores against, and check afterwards whether interviewers are calibrated. The agent writes the questions; the scripts supply loop structure, rubric scaffolds and calibration statistics.

## When to Use

- Designing an interview process or loop for a role and seniority level.
- Writing competency-based questions, scorecards and 1-4 scoring anchors.
- Reviewing interview outcomes for calibration drift or interviewer bias.

Not for sourcing, ATS setup or offers (`hr-operations/talent-acquisition`), compensation (`hr-operations/hr-business-partner`), or onboarding (`engineering/codebase-onboarding`).

## Clarify First

Before designing, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Role, level and team:** they set the rounds, time per round and what "meets the bar" means.
- **The three to five competencies that matter most** for this role, ideally from the team's leveling guide.
- **For calibration:** where the interview data comes from, how many records there are, and whether demographic fields may be used at all (legal and works-council rules differ by country).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflow

1. **Loop.** Run `loop_designer.py` for the role and level to get rounds, durations and scorecards; adjust rounds to the competencies the user named. Each competency should be assessed in at least one round, and no round should assess more than two.
2. **Questions.** Generate a first draft with `question_bank_generator.py`: it builds scenario questions from the role, competency and level (a senior engineer is asked about "the service you own", a staff engineer about "a system several teams depend on"), plus rubrics, follow-up probes and poor/good/great anchors. Then make each question specific to the team's real product and stack; a question about their actual scaling problem beats any stock scenario. Only competencies with no bundled scenarios fall back to templated questions, marked `"generic": true`; replace those.
3. **Rubric.** For each question, write what a 1, 2, 3 and 4 answer looks like at this level, in observable behaviour. Validate that two interviewers reading the anchors would score the same answer the same way.
4. **Calibrate** (after real interviews). Run `hiring_calibrator.py` on the results. Treat its group gaps as prompts for review, not findings: it warns below 50 records overall and does not report a group gap unless each group has 30 records. Never use protected characteristics to score or rank candidates; analysing them for adverse impact may itself need legal sign-off.
5. **Verify** the loop before it goes live: checklist of every competency covered, every question has anchors, interviewers are trained on the rubric, and the debrief follows [references/debrief_facilitation_guide.md](references/debrief_facilitation_guide.md).

## Quick Start

```bash
python3 scripts/loop_designer.py --role "Senior Software Engineer" --level senior --team platform
python3 scripts/question_bank_generator.py --role "Frontend Engineer" --competencies react,typescript,system-design --num-questions 9 --format json
python3 scripts/scenario_stems.py --competency k8s --level staff     # preview the scenarios for one competency
python3 scripts/hiring_calibrator.py assets/flawed_interview_results.json
```

Real output of the last command (excerpt; it exits 1 because it has findings):

```
Read: 160 records, used 160, rejected 0
Interview records: 160   Interviewers: 4
Hire rate: 55.0%   Mean average score: 2.97 (sd 0.78)

FINDINGS
1. [high] Gap in outcomes by university tier
   Evidence: university_tier: hire rate tier_1 85% (n=80) vs tier_2 25% (n=80), gap 60% > 10% (internal heuristic); mean score tier_1 3.32 vs tier_2 2.63
   Fix: Pull the debriefs for the tier_2 group and check whether the gap starts in the scores or in the score-to-decision step; have two interviewers blind re-score 10 tier_2 and 10 tier_1 write-ups against the anchors. ...
2. [medium] Recalibrate interviewer iv_d
   Evidence: iv_d: 40 interviews, mean score 3.80, hire rate 70%, hire-vs-no-hire score gap 0.67; flagged for score_inflation
...
FIX 2 issues
```

## Tools Overview

| Tool | What it produces | Key flags |
|------|------------------|-----------|
| `scripts/loop_designer.py` | Rounds, durations, interviewer requirements, scorecards, calibration notes. Role must match a known family (software, product, design, data, devops, engineering manager); an unknown role or level is rejected, not defaulted. Rounds with no predefined definition are built from the role template and flagged `"synthesized": true` | `INPUT` or `--role`, `--level`, `--team`, `--competencies`, `--input <role.json>` (a list uses its first entry) |
| `scripts/question_bank_generator.py` | Questions per competency with rubrics, probes and anchors; `--competencies` replaces the role defaults, duplicates and repeated questions are dropped; scenario questions come from `scripts/scenario_stems.py` (about 40 competencies plus aliases such as `ts`, `k8s`), and only competencies without stems get templated questions marked `"generic": true`. Output is deterministic for the same input | `--role`, `--level`, `--competencies`, `--question-types technical,behavioral,situational`, `--num-questions` |
| `scripts/hiring_calibrator.py` | What was read and rejected, interviewer outliers (score gap, hire rate beyond sampling noise, decisions that do not follow scores), agreement on shared candidates, group hire-rate/score gaps (only groups of 30+ interview records), score shares vs a reference shape, and findings with evidence and a fix. No composite score | `INPUT` or `--input <results.json>` (array), `--analysis-type comprehensive\|bias\|calibration\|interviewer\|scoring`, `--trend-analysis`, `--period` |
| `scripts/scenario_stems.py` | Lists competencies with scenario stems, or prints the filled-in questions for one | `--competency`, `--level`, `--format text\|json` |

All print to stdout by default (`--format text`, or `--format json` / `--json`) and write files only with `--output <dir-or-file>`.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success. For `hiring_calibrator.py`: no findings |
| 1 | `hiring_calibrator.py` only: findings to act on (listed with evidence and fix) |
| 2 | Unusable input: missing or unparsable file, wrong shape, unknown role/level/question type, fewer than 5 usable records, `--num-questions` below 1 |

Calibrator input: a JSON array; each record needs `candidate_id`, `interviewer_id`, `scores` (competency to 1-4), `overall_recommendation` and an ISO `date`. Rejected records are listed with the reason. It warns on stderr below 50 records. Thresholds (10-point group gap, 0.5-point interviewer gap, the 2.8 reference mean and 10/25/45/20 score shares) are internal heuristics, not industry benchmarks: set your own bar before acting on the scoring-shape finding. A gap between groups is a prompt to review the debriefs, not proof of bias.

## Anti-Patterns

**Mistake:** Shipping the generated question bank as is.
**Why it happens:** It looks complete and has rubrics attached.
**Instead:** Replace every `"generic": true` question with one grounded in the team's real work, and keep the tool's anchors only where they fit.

**Mistake:** Reading a disparity figure from 20 interviews as proof of bias.
**Why it happens:** The report prints precise-looking percentages.
**Instead:** Collect enough data first, look at the individual debriefs, and involve HR or legal before acting on group-level numbers.

**Mistake:** Different questions for each candidate in the same loop.
**Why it happens:** Interviewers improvise to "get a feel" for the person.
**Instead:** Same core questions and anchors for every candidate at a level; follow-ups can vary. Unstructured interviews are where halo and similarity bias come from.

## Files

- `scripts/loop_designer.py`, `scripts/question_bank_generator.py`, `scripts/hiring_calibrator.py` — the tools above; `scripts/scenario_stems.py` — the scenario stems and level context the question bank fills in (add a competency there to stop it falling back to templated questions).
- `assets/sample_role_definition.json` (one role, for the generators), `assets/sample_role_definitions.json` (8 roles), `assets/sample_interview_results_sound.json` (60 records, exit 0), `assets/flawed_interview_results.json` (160 records, exit 1), `assets/malformed_*` (exit 2), `assets/sample_interview_results.json` (20 records: too few for group figures), `assets/contract.json`.
- `expected_outputs/` — reference outputs; `README.md` — longer tool walkthrough.

## Reference Documentation

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/workflows-and-templates.md](references/workflows-and-templates.md)** — quick start, the 3 core workflows (design loop / generate bank / calibrate bar) with validation checkpoints, engineering loop templates, sample questions, the scoring rubric + calibration benchmarks, and the anti-pattern list. Read when designing a loop or applying the rubric.
- **[references/tool-reference.md](references/tool-reference.md)** — full flag tables, examples, and output formats for all three tools, plus a troubleshooting table and the success-criteria bar. Read when invoking the tools or debugging output.
- **[references/competency_matrix_templates.md](references/competency_matrix_templates.md)** — competency matrix templates per role family and level. Read when defining the competencies a loop must cover.
- **[references/debrief_facilitation_guide.md](references/debrief_facilitation_guide.md)** — structured debrief facilitation guide. Read when running the post-loop debrief and consolidating scores.
- **[references/bias_mitigation_checklist.md](references/bias_mitigation_checklist.md)** — interview bias mitigation checklist. Read when reviewing a loop or panel for fairness.

## Scope & Limitations

Covers interview loop design for engineering, product, design and data roles from junior to principal, question and rubric design, and calibration analysis on exported interview results. It does not integrate with an ATS, and its statistics are descriptive: they do not establish legal compliance or prove bias.
