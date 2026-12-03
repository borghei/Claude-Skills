---
name: ux-researcher-designer
description: >
  UX research toolkit: builds personas only from the interview and survey rows
  you supply (every attribute cites its rows, gaps are marked "no evidence"),
  plus journey mapping, usability-test planning and research synthesis methods.
  Use when turning research data into personas, checking whether a persona is
  backed by evidence, or planning journey maps and usability tests.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: product
  domain: ux-research
  updated: 2026-03-31
  tags: [ux-research, usability-testing, user-interviews, personas]
---
# UX Researcher & Designer

Generate user personas from research data, create journey maps, plan usability tests, and synthesize research findings into actionable design recommendations.

---

## Table of Contents

- [Trigger Terms](#trigger-terms)
- [Workflows](#workflows)
  - [Workflow 1: Generate User Persona](#workflow-1-generate-user-persona)
  - [Workflow 2: Create Journey Map](#workflow-2-create-journey-map)
  - [Workflow 3: Plan Usability Test](#workflow-3-plan-usability-test)
  - [Workflow 4: Synthesize Research](#workflow-4-synthesize-research)
- [Tool Reference](#tool-reference)
- [Quick Reference Tables](#quick-reference-tables)
- [Knowledge Base](#knowledge-base)

---

## Trigger Terms

Use this skill when you need to:

- "create user persona"
- "generate persona from data"
- "build customer journey map"
- "map user journey"
- "plan usability test"
- "design usability study"
- "analyze user research"
- "synthesize interview findings"
- "identify user pain points"
- "define user archetypes"
- "calculate research sample size"
- "create empathy map"
- "identify user needs"

---

## Clarify First

Before generating the research artifact, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Which deliverable:** persona, journey map, usability test plan, or research synthesis (sets which workflow and template applies).
- **Available data and volume:** analytics/interviews/surveys and how many users (drives persona confidence and proto- vs data-driven persona).
- **The user goal and scope:** the persona, the goal being mapped, and start/end (drives journey-map stages and research questions).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflows

### Workflow 1: Generate User Persona

**Situation:** You have user data (analytics, surveys, interviews) and need to create a research-backed persona.

**Steps:**

1. **Prepare research rows** (JSON or CSV, one row per interview or survey response)

   ```json
   {"participants": [
     {"id": "INT-01", "source": "interview", "segment": "bedside nurses", "age": 58,
      "occupation": "ward nurse", "primary_device": "tablet", "usage_frequency": "daily",
      "goals": ["log medication rounds"], "pain_points": ["small tap targets"],
      "quotes": ["I'm wearing gloves and the buttons are tiny."]}
   ]}
   ```
   In CSV, separate list items with `;`. See `assets/sample_research.json`.

2. **Run persona generator**
   ```bash
   python3 scripts/persona_generator.py assets/sample_research.json --segment-by segment
   python3 scripts/persona_generator.py assets/sample_research.json --segment-by segment --format json
   ```

3. **Review the evidence, not just the card**

   | Check | What to look for |
   |-------|------------------|
   | Evidence rows | Every attribute lists the row ids behind it |
   | "no evidence" | Attributes you never asked about. Ask next round; do not fill in |
   | Single-source | Attributes resting on one row are hypotheses |
   | Too broad | Age spread over 25 years or no majority value: split with `--segment-by` |
   | Design implications | Each cites the rows it rests on |

4. **Validate persona**

   - Show to 3-5 real users: "Does this sound like you?"
   - Cross-check with support tickets
   - Verify against analytics data

5. **Reference:** See `references/persona-methodology.md` for validity criteria

### Proto-Persona Canvas (Lightweight Alternative)

No research data yet? A proto-persona is an assumption tool to align the team, not validated truth. The canvas template and next steps live in `references/persona-methodology.md` (section "Proto-Persona Canvas"). Do not run `persona_generator.py` on invented rows: it will cite them as evidence.

---

### Workflow 2: Create Journey Map

**Situation:** You need to visualize the end-to-end user experience for a specific goal.

**Steps:**

1. **Define scope**

   | Element | Description |
   |---------|-------------|
   | Persona | Which user type |
   | Goal | What they're trying to achieve |
   | Start | Trigger that begins journey |
   | End | Success criteria |
   | Timeframe | Hours/days/weeks |

2. **Gather journey data**

   Sources:
   - User interviews (ask "walk me through...")
   - Session recordings
   - Analytics (funnel, drop-offs)
   - Support tickets

3. **Map the stages**

   Typical B2B SaaS stages:
   ```
   Awareness → Evaluation → Onboarding → Adoption → Advocacy
   ```

4. **Fill in layers for each stage**

   ```
   Stage: [Name]
   ├── Actions: What does user do?
   ├── Touchpoints: Where do they interact?
   ├── Emotions: How do they feel? (1-5)
   ├── Pain Points: What frustrates them?
   └── Opportunities: Where can we improve?
   ```

5. **Map three experience paths** (not just the happy path)

   | Stage | Happy Path | Fail Path | Difficult Path |
   |---|---|---|---|
   | Awareness | Finds product via search | Never discovers product | Finds competitor first |
   | Consideration | Clear value proposition | Confused by pricing | Needs manager approval |
   | Decision | Easy signup flow | Form errors, abandons | Legal review delays |
   | Delivery & Use | Smooth onboarding | Can't import data | Workaround needed |
   | Loyalty | Becomes advocate | Churns silently | Stays but complains |

   - **Happy Path:** Everything works as designed.
   - **Fail Path:** User cannot complete their goal and drops off.
   - **Difficult Path:** User completes the goal but with friction, workarounds, or frustration.

6. **Add KPIs and ownership per stage**

   | Stage | Leading KPI | Lagging KPI | Team Owner |
   |---|---|---|---|
   | Awareness | Site visits, ad impressions | Brand recall | Marketing |
   | Consideration | Demo requests, pricing page views | MQL conversion | Marketing/Sales |
   | Decision | Trial starts, contract sent | Close rate | Sales |
   | Use | Feature adoption, DAU | Retention rate | Product |
   | Loyalty | NPS, referral count | LTV, expansion revenue | Customer Success |

7. **Identify top friction points and interventions**

   For each friction point, document:

   | Friction Point | Why It Matters | Intervention | Expected Impact | Effort | Confidence |
   |---|---|---|---|---|---|
   | [Description] | [User/business impact] | [Proposed fix] | High/Med/Low | S/M/L | High/Med/Low |

   Priority Score = Frequency x Severity x Solvability

8. **Reference:** See `references/journey-mapping-guide.md` for templates

---

### Workflow 3: Plan Usability Test

**Situation:** You need to validate a design with real users.

**Steps:**

1. **Define research questions**

   Transform vague goals into testable questions:

   | Vague | Testable |
   |-------|----------|
   | "Is it easy to use?" | "Can users complete checkout in <3 min?" |
   | "Do users like it?" | "Will users choose Design A or B?" |
   | "Does it make sense?" | "Can users find settings without hints?" |

2. **Select method**

   | Method | Participants | Duration | Best For |
   |--------|--------------|----------|----------|
   | Moderated remote | 5-8 | 45-60 min | Deep insights |
   | Unmoderated remote | 10-20 | 15-20 min | Quick validation |
   | Guerrilla | 3-5 | 5-10 min | Rapid feedback |

3. **Design tasks**

   Good task format:
   ```
   SCENARIO: "Imagine you're planning a trip to Paris..."
   GOAL: "Book a hotel for 3 nights in your budget."
   SUCCESS: "You see the confirmation page."
   ```

   Task progression: Warm-up → Core → Secondary → Edge case → Free exploration

4. **Define success metrics**

   | Metric | Target |
   |--------|--------|
   | Completion rate | >80% |
   | Time on task | <2× expected |
   | Error rate | <15% |
   | Satisfaction | >4/5 |

5. **Prepare moderator guide**

   - Think-aloud instructions
   - Non-leading prompts
   - Post-task questions

6. **Reference:** See `references/usability-testing-frameworks.md` for full guide

---

### Workflow 4: Synthesize Research

**Situation:** You have raw research data (interviews, surveys, observations) and need actionable insights.

**Steps:**

1. **Code the data**

   Tag each data point:
   - `[GOAL]` - What they want to achieve
   - `[PAIN]` - What frustrates them
   - `[BEHAVIOR]` - What they actually do
   - `[CONTEXT]` - When/where they use product
   - `[QUOTE]` - Direct user words

2. **Cluster similar patterns**

   ```
   User A: Uses daily, advanced features, shortcuts
   User B: Uses daily, complex workflows, automation
   User C: Uses weekly, basic needs, occasional

   Cluster 1: A, B (Power Users)
   Cluster 2: C (Casual User)
   ```

3. **Calculate segment sizes**

   | Cluster | Users | % | Viability |
   |---------|-------|---|-----------|
   | Power Users | 18 | 36% | Primary persona |
   | Business Users | 15 | 30% | Primary persona |
   | Casual Users | 12 | 24% | Secondary persona |

4. **Extract key findings**

   For each theme:
   - Finding statement
   - Supporting evidence (quotes, data)
   - Frequency (X/Y participants)
   - Business impact
   - Recommendation

5. **Prioritize opportunities**

   | Factor | Score 1-5 |
   |--------|-----------|
   | Frequency | How often does this occur? |
   | Severity | How much does it hurt? |
   | Breadth | How many users affected? |
   | Solvability | Can we fix this? |

6. **Reference:** See `references/persona-methodology.md` for analysis framework

---

## Tool Reference

### persona_generator.py

Builds one persona per segment from your research rows. Nothing comes from templates: no archetypes,
no invented names, no default frustrations. Each attribute shows the value, how many rows support it,
and the row ids. Missing attributes print as `no evidence`.

```
python3 scripts/persona_generator.py INPUT [--segment-by FIELD] [--min-rows N] [--format text|json]
```

| Argument | Default | Description |
|----------|---------|-------------|
| `INPUT` | required | `.json` (`{"participants": [...]}` or a list) or `.csv` |
| `--segment-by` | none (one persona) | Field to split on, e.g. `segment`, `occupation` |
| `--min-rows` | 5 | Rows a persona needs before it is trusted (internal heuristic) |
| `--format` | text | `text` or `json`; `--json` is an alias |

Recognised fields: `id`, `source`, `segment`, `age`, `occupation`, `location`, `usage_frequency`,
`primary_device`, `usage_context`, `tech_proficiency` (1-10 or beginner/intermediate/advanced),
`goals`, `pain_points`, `motivations`, `features_used`, `quotes`. Other fields are reported as not used.

**Real output (excerpt):**

```
$ python3 scripts/persona_generator.py assets/sample_research.json --segment-by segment
PASS  personas: 2 from 11 research rows, segmented by segment

## Persona: segment=bedside nurses (6 rows: INT-01, INT-02, INT-03, SRV-14, SRV-22, SRV-31; sources: interview 3, survey 3)
| Attribute | Value (rows supporting) | Evidence rows |
| age | median 59 (range 55-64) [6] | INT-01, INT-02, INT-03, SRV-14, SRV-22, SRV-31 |
| location | no majority: suburban (3), urban (3) [3 of 6] | INT-01, SRV-14, SRV-31 |
| pain_points | small tap targets (5); logs out mid-round (4) | INT-01, INT-02, SRV-14, SRV-22, SRV-31, INT-03 |
Design implications (from rows above):
- Fix "small tap targets" first: raised by 5 of 6 rows (INT-01, INT-02, SRV-14, SRV-22, SRV-31).
```

A single 70-year-old nurse row produces a persona with age 70 and occupation nurse cited to that row,
eight attributes marked `no evidence`, and a small-sample finding (exit 1).

**Exit codes**

| Code | Meaning |
|------|---------|
| 0 | Every persona has evidence for every attribute, at least `--min-rows` rows, no single-source or too-broad attributes |
| 1 | Findings: small sample, `no evidence` attributes, single-source attributes, segment too broad |
| 2 | Unusable input: missing or empty file, `{}`, wrong shape, no recognised field. One line on stderr starting `BLOCKED:` |

---

## Quick Reference Tables

### Research Method Selection

| Question Type | Best Method | Sample Size |
|---------------|-------------|-------------|
| "What do users do?" | Analytics, observation | 100+ events |
| "Why do they do it?" | Interviews | 8-15 users |
| "How well can they do it?" | Usability test | 5-8 users |
| "What do they prefer?" | Survey, A/B test | 50+ users |
| "What do they feel?" | Diary study, interviews | 10-15 users |

### Persona Confidence Levels

Internal heuristic, not a published standard. The generator flags any persona under `--min-rows` (default 5).

| Rows per persona | Confidence | Use Case |
|------------------|------------|----------|
| 5-10 | Low | Exploratory |
| 11-30 | Medium | Directional |
| 31+ | High | Production |

### Usability Issue Severity

| Severity | Definition | Action |
|----------|------------|--------|
| 4 - Critical | Prevents task completion | Fix immediately |
| 3 - Major | Significant difficulty | Fix before release |
| 2 - Minor | Causes hesitation | Fix when possible |
| 1 - Cosmetic | Noticed but not problematic | Low priority |

### Interview Question Types

| Type | Example | Use For |
|------|---------|---------|
| Context | "Walk me through your typical day" | Understanding environment |
| Behavior | "Show me how you do X" | Observing actual actions |
| Goals | "What are you trying to achieve?" | Uncovering motivations |
| Pain | "What's the hardest part?" | Identifying frustrations |
| Reflection | "What would you change?" | Generating ideas |

---

## Knowledge Base

Detailed reference guides in `references/`:

| File | Content |
|------|---------|
| `persona-methodology.md` | Validity criteria, data collection, analysis framework |
| `journey-mapping-guide.md` | Mapping process, templates, opportunity identification |
| `example-personas.md` | 3 complete persona examples with data |
| `usability-testing-frameworks.md` | Test planning, task design, analysis |

---

## Validation Checklist

### Persona Quality
- [ ] Based on 20+ users (minimum)
- [ ] At least 2 data sources (quant + qual)
- [ ] Specific, actionable goals
- [ ] Frustrations include frequency counts
- [ ] Design implications are specific
- [ ] Confidence level stated

### Journey Map Quality
- [ ] Scope clearly defined (persona, goal, timeframe)
- [ ] Based on real user data, not assumptions
- [ ] All layers filled (actions, touchpoints, emotions)
- [ ] Pain points identified per stage
- [ ] Opportunities prioritized

### Usability Test Quality
- [ ] Research questions are testable
- [ ] Tasks are realistic scenarios, not instructions
- [ ] 5+ participants per design
- [ ] Success metrics defined
- [ ] Findings include severity ratings

### Research Synthesis Quality
- [ ] Data coded consistently
- [ ] Patterns based on 3+ data points
- [ ] Findings include evidence
- [ ] Recommendations are actionable
- [ ] Priorities justified

---

## Troubleshooting

| Problem | Cause | Solution |
|---------|-------|----------|
| `small_sample` finding | Fewer than `--min-rows` rows in a segment | Recruit more participants in that segment, then re-run |
| Many attributes say "no evidence" | The field was never asked or recorded | Add the question to the next interview guide or survey; do not fill it in |
| `too_broad` finding | One persona blends groups (age spread >25 years, no majority value) | Re-run with `--segment-by` on the field named in the finding |
| No design implications printed | No pain point, goal or device is shared by 2+ rows | Code pain points and goals with consistent wording across rows |
| Journey map has flat emotion curve | All stages scored similarly | Re-evaluate with actual user data; conduct contextual interviews per stage |
| Usability test sample too small | Fewer than 5 participants | Recruit at least 5 per user group (a commonly cited usability-testing heuristic, not a guarantee of coverage) |
| Research synthesis has no clear patterns | Data not coded consistently | Use consistent tagging scheme (GOAL, PAIN, BEHAVIOR, CONTEXT, QUOTE) |

---

## Success Criteria

| Criterion | Target | How to Measure |
|-----------|--------|----------------|
| Persona validity | Validated by 3+ real users ("sounds like me") | Post-creation validation interviews |
| Persona coverage | All key segments represented | Count of personas vs identified user segments |
| Persona evidence | persona_generator exits 0 (no "no evidence", single-source or small-sample findings) | `python3 scripts/persona_generator.py data.json --segment-by segment` |
| Research cadence | 5-8 interviews per segment per quarter | Count of completed research sessions |
| Insight-to-action rate | >70% of findings result in design changes | Track findings through to implementation |
| Usability issue resolution | All critical/major issues fixed before release | Issue severity tracking |
| Journey map freshness | Updated at least quarterly | Last-updated date on each journey map |

---

## Scope & Limitations

**In scope:**
- Data-driven persona generation from user research
- Evidence audit of personas (row citations, gaps, single-source attributes)
- User journey mapping frameworks
- Usability test planning and scoring
- Research synthesis and coding methodology
- Interview question frameworks
- Empathy map and opportunity identification

**Out of scope:**
- Automated user interview recording/transcription
- Real-time analytics integration (use analytics platforms)
- Quantitative survey design and distribution (use Typeform/SurveyMonkey)
- Eye tracking or biometric data analysis
- AI-powered sentiment analysis (tool uses heuristic classification)
- Persona illustration or visual asset generation
- Accessibility auditing (see product-designer or design-system-lead skills)

---

## Integration Points

| Tool / Platform | Integration Method | Use Case |
|-----------------|-------------------|----------|
| Research repository export | Export coded rows as CSV/JSON, run the generator | Personas cited to repository row ids |
| Figma / Miro | Paste persona output as design artifact | Reference personas during design work |
| Notion / Confluence | Human-readable output | Document and share personas with team |
| product-manager-toolkit | Persona pain points inform RICE scoring | Connect user needs to feature prioritization |
| agile-product-owner | Persona data informs user story personas | Write stories grounded in research |
| product-designer | Persona feeds into journey mapping and usability test recruitment | End-to-end design research workflow |
