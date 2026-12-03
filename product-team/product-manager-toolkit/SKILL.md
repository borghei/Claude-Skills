---
name: product-manager-toolkit
description: >
  Product manager toolkit: RICE-scores a feature CSV and flags inputs that make
  the ranking untrustworthy (100% confidence with no evidence, effort 0, impact
  inflation), packs a capacity roadmap, analyses interview transcripts and
  rewrites leading or hypothetical questions, plus PRD templates and discovery
  frameworks. Use when prioritizing a backlog, checking RICE inputs, analysing a
  customer interview, or drafting a PRD.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: product
  domain: product-management
  updated: 2026-03-31
  tags: [product-management, rice, okr, roadmap, prioritization]
---
# Product Manager Toolkit

Essential tools and frameworks for modern product management, from discovery to delivery.

---

## Table of Contents

- [Quick Start](#quick-start)
- [Core Workflows](#core-workflows)
  - [Feature Prioritization](#feature-prioritization-process)
  - [Customer Discovery](#customer-discovery-process)
  - [PRD Development](#prd-development-process)
- [Tools Reference](#tools-reference)
- [Reference Documents](#reference-documents)
- [Troubleshooting](#troubleshooting)

---

## Clarify First

Before generating, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Which deliverable:** RICE prioritization, interview synthesis, PRD, or positioning statement (sets which workflow, template, and inputs apply).
- **The core problem and who has it:** one sentence in the user's words (drives the PRD problem statement and JTBD).
- **Success metric:** the measurable outcome that defines "it worked" (drives PRD success metrics and RICE impact).
- **Scope boundary:** what is explicitly out (drives RICE effort estimates and PRD out-of-scope).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

### For Feature Prioritization
```bash
# Print a sample CSV, or write it where you choose
python3 scripts/rice_prioritizer.py sample --output features.csv

# Score, check the inputs, and pack a roadmap for 15 person-months per quarter
python3 scripts/rice_prioritizer.py assets/sample_features.csv --capacity 15   # or the features.csv you just wrote
```

### For Interview Analysis
```bash
python3 scripts/customer_interview_analyzer.py assets/sample_interview.txt
```

### For PRD Creation
1. Choose template from `references/prd_templates.md`
2. Fill sections based on discovery work
3. Review with engineering for feasibility
4. Version control in project management tool

---

## Core Workflows

### Feature Prioritization Process

```
Gather → Score → Analyze → Plan → Validate → Execute
```

#### Step 1: Gather Feature Requests
- Customer feedback (support tickets, interviews)
- Sales requests (CRM pipeline blockers)
- Technical debt (engineering input)
- Strategic initiatives (leadership goals)

#### Step 2: Score with RICE
```bash
# Input: CSV with features
python3 scripts/rice_prioritizer.py assets/sample_features.csv --capacity 20   # your CSV in its place
```

See `references/frameworks.md` for RICE formula and scoring guidelines.

#### Step 3: Fix the Inputs, Then Analyze
Resolve every finding first (exit 1): untested 100% confidence, effort 0, duplicates, impact inflation,
features larger than a quarter. Then review:
- Quick wins vs big bets distribution
- Effort concentration (avoid all XL projects)
- Strategic alignment gaps

#### Step 4: Generate Roadmap
- Quarterly capacity allocation
- Dependency identification
- Stakeholder communication plan

#### Step 5: Validate Results
**Before finalizing the roadmap:**
- [ ] Compare top priorities against strategic goals
- [ ] Run sensitivity analysis (what if estimates are wrong by 2x?)
- [ ] Review with key stakeholders for blind spots
- [ ] Check for missing dependencies between features
- [ ] Validate effort estimates with engineering

#### Step 6: Execute and Iterate
- Share roadmap with team
- Track actual vs estimated effort
- Revisit priorities quarterly
- Update RICE inputs based on learnings

---

### Customer Discovery Process

```
Plan → Recruit → Interview → Analyze → Synthesize → Validate
```

#### Step 1: Plan Research
- Define research questions
- Identify target segments
- Create interview script (see `references/frameworks.md`)

#### Step 2: Recruit Participants
- 5-8 interviews per segment
- Mix of power users and churned users
- Incentivize appropriately

#### Step 3: Conduct Interviews
- Use semi-structured format
- Focus on problems, not solutions
- Record with permission
- Take minimal notes during interview

#### Step 4: Analyze Insights
```bash
python3 scripts/customer_interview_analyzer.py assets/sample_interview.txt   # your transcript in its place
```

Extracts pain points, requests, jobs to be done and numbers from the participant's lines only, and flags
leading or hypothetical questions with a rewritten question for the next session.

#### Step 5: Synthesize Findings
- Group similar pain points across interviews
- Identify patterns (3+ mentions = pattern)
- Map to opportunity areas using Opportunity Solution Tree
- Prioritize opportunities by frequency and severity

#### Step 6: Validate Solutions
**Before building:**
- [ ] Create solution hypotheses (see `references/frameworks.md`)
- [ ] Test with low-fidelity prototypes
- [ ] Measure actual behavior vs stated preference
- [ ] Iterate based on feedback
- [ ] Document learnings for future research

---

### PRD Development Process

```
Scope → Draft → Review → Refine → Approve → Track
```

#### Step 1: Choose Template
Select from `references/prd_templates.md`:

| Template | Use Case | Timeline |
|----------|----------|----------|
| Standard PRD | Complex features, cross-team | 6-8 weeks |
| One-Page PRD | Simple features, single team | 2-4 weeks |
| Feature Brief | Exploration phase | 1 week |
| Agile Epic | Sprint-based delivery | Ongoing |

#### Step 2: Draft Content
- Lead with problem statement
- Define success metrics upfront
- Explicitly state out-of-scope items
- Include wireframes or mockups

#### Step 3: Review Cycle
- Engineering: feasibility and effort
- Design: user experience gaps
- Sales: market validation
- Support: operational impact

#### Step 4: Refine Based on Feedback
- Address technical constraints
- Adjust scope to fit timeline
- Document trade-off decisions

#### Step 5: Approval and Kickoff
- Stakeholder sign-off
- Sprint planning integration
- Communication to broader team

#### Step 6: Track Execution
**After launch:**
- [ ] Compare actual metrics vs targets
- [ ] Conduct user feedback sessions
- [ ] Document what worked and what didn't
- [ ] Update estimation accuracy data
- [ ] Share learnings with team

---

### Positioning and Recommendation Canvas

For a positioning statement (template, one-sentence value proposition, differentiation proof points) or a
one-page recommendation canvas for leadership, use `references/positioning-and-recommendation-canvas.md`.

---

## Tools Reference

Both tools print a verdict line (`PASS` or `FIX n issues`), quote the input behind every finding with a
concrete fix, and take `--format text|json` (`--json` is an alias). Samples: `assets/sample_*` (sound),
`assets/flawed_*`, `assets/malformed_*`.

### RICE Prioritizer (`scripts/rice_prioritizer.py`)

```
python3 scripts/rice_prioritizer.py INPUT [--capacity N] [--format text|json|csv] [--output PATH]
python3 scripts/rice_prioritizer.py sample [--output PATH]
```

| Argument | Default | Description |
|----------|---------|-------------|
| `INPUT` | required | `.csv` or `.json` with `name` (or `feature`), `reach`, `impact`, `confidence`, `effort`; optional `evidence`, `description` |
| `sample` | | Prints a sample CSV to stdout; writes a file only with `--output` |
| `--capacity` | 10 | Person-months per quarter for the roadmap |
| `--format` | text | `text`, `json` or `csv` (ranked table) |
| `--output` | stdout | Write the result to this path. Legacy `--output json/csv/text` still works as a format alias |

Scales: impact `massive 3, high 2, medium 1, low 0.5, minimal 0.25` (label or number); confidence
`high 100, medium 80, low 50` (label, `80`, `80%` or `0.8`); effort in person-months or `xs 1, s 3, m 5,
l 8, xl 13`. Unknown labels, non-numbers and negatives are rejected (exit 2), not silently defaulted.

Findings: `confidence_untested` (100% with no evidence; shows the score at 50%), `effort_zero` (left
unscored), `reach_zero`, `over_capacity`, `duplicate`, `impact_inflation` (more than 60% rated high or
massive, internal heuristic), `confidence_flat` (same confidence on every row).

```bash
python3 scripts/rice_prioritizer.py assets/sample_features.csv --capacity 10
python3 scripts/rice_prioritizer.py assets/flawed_features.csv --format json
python3 scripts/rice_prioritizer.py assets/sample_features.csv --format csv --output ranked.csv
```

Real output (excerpt):

```
$ python3 scripts/rice_prioritizer.py assets/flawed_features.csv
FIX 11 issues  RICE: 5 features from assets/flawed_features.csv, capacity 10 person-months/quarter
| 1 | AI assistant | 11538.5 | 50000 | 3 | 100% | 13 | none |
| - | Dark mode | unscored | 8000 | 2 | 100% | 0 | none |
Findings:
1. [confidence_untested] 'AI assistant': confidence 100%, evidence empty. 100% confidence with no evidence
   recorded: the score assumes certainty nobody has. Fix: Set confidence to 50 (low) until it is tested, or
   fill evidence with what proves it. Score at 50%: 5769.2.
5. [effort_zero] 'Dark mode': effort 0. Effort 0 makes RICE infinite; the feature is left unscored. Fix: Set
   effort to the real person-months; anything shippable takes at least 0.25 (one person-week).
```

### Customer Interview Analyzer (`scripts/customer_interview_analyzer.py`)

```
python3 scripts/customer_interview_analyzer.py TRANSCRIPT [--format text|json]
```

Label speakers (`Interviewer:` / `Q:` / `Moderator:` for the interviewer, `Name:` for the participant).
Extraction reads only the participant's lines; question checks read only the interviewer's. A trailing
`json` argument still works (legacy).

Findings: `leading` (negative framing, loaded adjectives, opinion questions), `hypothetical` ("would you
use/pay"), `talk_share` (interviewer above 40% of words, internal heuristic), `no_labels`, `no_pain`.
Each comes with a rewritten question. Sentiment is a keyword count and is labelled as a heuristic.

```bash
python3 scripts/customer_interview_analyzer.py assets/sample_interview.txt
python3 scripts/customer_interview_analyzer.py assets/flawed_interview.txt --format json
```

Real output (excerpt):

```
$ python3 scripts/customer_interview_analyzer.py assets/flawed_interview.txt
FIX 6 issues  interview analysis: 120 words, 4 participant sentences, 4 questions
3. [hypothetical] "Would you use a dashboard that did all of this for you automatically?" Question asks about
   future behaviour, which people predict poorly. Fix: Ask instead: "When did you last need a dashboard that
   did all of this for you automatically? What did you use, and what did it cost you?"
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: ranked (or analysed) with no findings; `sample` printed or written |
| 1 | Findings to act on; the ranking or analysis is still printed |
| 2 | Unusable input: missing or empty file, header with no rows, missing column, unknown label, non-number, negative value, transcript under 50 words. One line on stderr starting `BLOCKED:` |

---

## Reference Documents

- `references/frameworks.md` - RICE, MoSCoW, Kano, JTBD and other frameworks in depth
- `references/prd_templates.md` - PRD templates for different contexts
- `references/positioning-and-recommendation-canvas.md` - positioning statement and recommendation canvas
- `references/pm-practices.md` - common pitfalls, best practices, compatible platforms

---

## Troubleshooting

| Problem | Cause | Solution |
|---------|-------|----------|
| RICE scores cluster together | Impact/confidence not differentiated enough | Fix `impact_inflation` and `confidence_flat` findings; anchor 'massive' on one item |
| `BLOCKED: ... impact 'huge' is not on the scale` | Label outside the RICE scale | Use massive/high/medium/low/minimal or 3/2/1/0.5/0.25 |
| Roadmap overcommits capacity | Effort estimates too optimistic | Add 20% buffer; validate estimates with engineering before finalizing |
| Interview analysis misses key insights | Transcript is too short or uses unexpected phrasing | Supplement with manual review; ensure transcripts capture full context |
| Stakeholders disagree with priorities | Different value perceptions | Share raw RICE inputs transparently; allow stakeholders to adjust weights |
| Quick wins dominate roadmap | Bias toward low-effort items | Reserve 30-40% of capacity for strategic big bets |
| PRD scope creeps after approval | Insufficient out-of-scope definition | Explicitly list excluded items; require change request for additions |
| Feature factory behavior | Shipping without measuring impact | Define success metrics in PRD before development starts |

---

## Success Criteria

| Criterion | Target | How to Measure |
|-----------|--------|----------------|
| Prioritization velocity | <2 hours from data to ranked backlog | Time from CSV input to roadmap output |
| Interview question quality | Analyzer exits 0 (no leading or hypothetical questions) | `customer_interview_analyzer.py` on each transcript |
| Estimation accuracy | Actual effort within 1.5x of RICE estimate | Track actual vs estimated effort post-delivery |
| Roadmap confidence | >70% of Q1 roadmap items shipped in quarter | Shipped items / Planned items |
| Discovery cadence | 5-8 interviews per segment per quarter | Count completed interviews |
| PRD quality | 0 scope change requests after approval | Track change requests per PRD |
| Feature impact rate | >60% of shipped features hit success metrics | Post-launch metric comparison |

---

## Scope & Limitations

**In scope:**
- RICE prioritization with portfolio analysis
- Quarterly roadmap generation with capacity planning
- Customer interview transcript analysis
- Pain point, feature request, and JTBD extraction
- Sentiment analysis using keyword heuristics
- PRD development process and templates
- CSV/JSON import and export

**Out of scope:**
- Real-time analytics integration (use Amplitude/Mixpanel APIs)
- NLP model-based analysis (tool uses keyword heuristics, not ML)
- Multi-language transcript analysis (English only)
- Visual wireframe or prototype generation
- Competitive intelligence gathering (see business-growth skills)
- Revenue impact modeling (see finance skills)

---

## Integration Points

| Tool / Platform | Integration Method | Use Case |
|-----------------|-------------------|----------|
| Jira / Linear | `--format json` from rice_prioritizer | Import prioritized features as tickets |
| Google Sheets | `--format csv --output ranked.csv` from rice_prioritizer | Share roadmap with stakeholders |
| Research repository / Notion | `--format json` from the interview analyzer | Aggregate interview insights in research repo |
| agile-product-owner | RICE priorities feed sprint backlog | Connect strategy to execution |
| product-strategist | OKR cascade informs RICE reach/impact | Align features with strategic objectives |
| Slack / Email | Human-readable output from both tools | Async stakeholder communication |
