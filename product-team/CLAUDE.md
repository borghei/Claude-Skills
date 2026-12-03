# Product Team Skills - Claude Code Guidance

This guide covers the 15 production-ready product management skills and their Python automation tools.

## Product Skills Overview

**Core Skills (8):**
1. **product-manager-toolkit/** - RICE prioritization, customer interview analysis (2 tools)
2. **agile-product-owner/** - User story generation, sprint planning (1 tool)
3. **product-strategist/** - OKR cascade, strategic planning (1 tool)
4. **ux-researcher-designer/** - Persona generation, user research (1 tool)
5. **ui-design-system/** - Design tokens and component specs from a chosen brand colour and style, plus a WCAG contrast check of every text pair (2 tools)
6. **ab-test-setup/** - Sample size calculation, experiment analysis, experiment planning (3 tools)
7. **design-system-lead/** - Token generation, component scaffolding, adoption analysis (3 tools)
8. **product-designer/** - Design critique, journey mapping, usability scoring, wireframe flow critique (4 tools)

**Tier 2 additions (May 2026, 5 skills):**
9. **product-analytics/** - Metric tree design, event taxonomy audit, retention cohort analysis (3 tools)
10. **apple-hig-expert/** - HIG compliance check, component pattern lookup, accessibility audit (3 tools)
11. **research-summarizer/** - Research synthesis organizer, insight quality scorer, findings brief generator (3 tools)
12. **spec-to-repo/** - PRD-to-tickets decomposer, branch-naming validator, PR scope analyzer (3 tools)
13. **roadmap-communicator/** - Audience translator, confidence band generator, roadmap diff reporter (3 tools)
14. **design-direction/** - Brief to design-system spec: product-type matching, style direction, palette with computed WCAG contrast, type pairing, motion map, page patterns, token audit of real CSS themes (5 tools)
15. **ux-writing/** - Interface microcopy audit of HTML, JSX/TSX, Vue and strings files (vague labels, blaming errors, empty states, glossary terms, case, translation overflow) and a voice sheet built from your glossary (2 tools)

**Total Tools:** 36 Python automation tools (stdlib only)

All commands below run as written from the repository root. Samples live in each skill's `assets/`;
replace them with your own files.

## Agents

Three agents ship in `product-team/agents/` and install with the plugin. Each locates your files
first and stops with a list of what is missing.

| Agent | Job | Skills it preloads |
|-------|-----|--------------------|
| `cs-product-manager` | Prioritise, write PRDs, audit and translate roadmaps, mine interviews | product-manager-toolkit, roadmap-communicator |
| `cs-ux-researcher` | Evidence-cited personas, themes, journey maps, SUS and task findings | ux-researcher-designer, research-summarizer, product-designer |
| `cs-design-lead` | Critique, flow structure, design direction, tokens and contrast, UI microcopy, accessibility | product-designer, design-direction, ui-design-system, ux-writing |

Metrics and experiment questions go to `cs-data-analyst` in the data-analytics plugin. Check an
agent with `python3 scripts/agent_check.py product-team/agents/<file>`.

`product-strategist` (OKR cascade) and `agile-product-owner` (story generator) print template text
from built-in defaults rather than analysing your input, so no agent uses them. The
roadmap-communicator, product-analytics and research-summarizer tools exit 0 on an empty `{}` and
crash on a JSON list; check their item counts against your file.

## Python Automation Tools

### 1. RICE prioritizer (`product-manager-toolkit/scripts/rice_prioritizer.py`)

Scores `name, reach, impact, confidence, effort` rows, flags untested confidence, zero reach,
duplicates and over-capacity work, and packs a roadmap. Exit 0 clean, 1 findings, 2 bad input.

```bash
python3 product-team/product-manager-toolkit/scripts/rice_prioritizer.py product-team/product-manager-toolkit/assets/sample_features.csv
python3 product-team/product-manager-toolkit/scripts/rice_prioritizer.py product-team/product-manager-toolkit/assets/sample_features.csv --capacity 20 --format json
python3 product-team/product-manager-toolkit/scripts/rice_prioritizer.py product-team/product-manager-toolkit/assets/flawed_features.csv   # exit 1
```

### 2. Customer interview analyzer (`product-manager-toolkit/scripts/customer_interview_analyzer.py`)

Extracts pain points, requests and quotes from a labelled transcript and flags leading or
hypothetical questions.

```bash
python3 product-team/product-manager-toolkit/scripts/customer_interview_analyzer.py product-team/product-manager-toolkit/assets/sample_interview.txt
python3 product-team/product-manager-toolkit/scripts/customer_interview_analyzer.py product-team/product-manager-toolkit/assets/flawed_interview.txt --format json   # exit 1
```

### 3. Persona generator (`ux-researcher-designer/scripts/persona_generator.py`)

Builds personas only from rows you supply; every attribute cites its rows.

```bash
python3 product-team/ux-researcher-designer/scripts/persona_generator.py product-team/ux-researcher-designer/assets/sample_research.json --segment-by segment
python3 product-team/ux-researcher-designer/scripts/persona_generator.py product-team/ux-researcher-designer/assets/flawed_research.json --format json   # exit 1
```

### 4. Product designer (`product-designer/scripts/`)

Journey map, SUS and task scoring, heuristic critique and flow critique. Every finding quotes the input and
carries a fix. Exit 0 clean, 1 findings, 2 bad input.

```bash
python3 product-team/product-designer/scripts/journey_mapper.py --stages product-team/product-designer/assets/sample_journey.json
python3 product-team/product-designer/scripts/usability_scorer.py --sus-responses product-team/product-designer/assets/sample_sus.csv --task-data product-team/product-designer/assets/sample_tasks.csv
python3 product-team/product-designer/scripts/design_critique.py --answers product-team/product-designer/assets/sample_critique_answers_flawed.json   # exit 1
python3 product-team/product-designer/scripts/flow_critique.py product-team/product-designer/assets/sample_flow_flawed.json --max-steps 5 --max-fields 6   # exit 1
```

### 5. Design tokens and contrast (`ui-design-system/scripts/`)

```bash
python3 product-team/ui-design-system/scripts/design_token_generator.py "#0066CC" modern json > tokens.json
python3 product-team/ui-design-system/scripts/token_contrast_checker.py --tokens tokens.json
python3 product-team/ui-design-system/scripts/token_contrast_checker.py --tokens product-team/ui-design-system/assets/sample_tokens_flawed.json   # exit 1
```

### 6. Design direction (`design-direction/scripts/`)

```bash
python3 product-team/design-direction/scripts/design_recommender.py --brief product-team/design-direction/assets/sample_brief.json --format json > spec.json
python3 product-team/design-direction/scripts/spec_renderer.py --spec spec.json --format markdown
python3 product-team/design-direction/scripts/css_token_extractor.py --css product-team/design-direction/assets/sample_theme_flawed.css --format json > theme-tokens.json
python3 product-team/design-direction/scripts/design_spec_checker.py --tokens theme-tokens.json --target AA   # exit 1
```

### 7. UX writing (`ux-writing/scripts/`)

`copy_audit.py` audits interface microcopy in HTML, JSX/TSX, Vue and strings JSON/YAML files; each
finding quotes the string with `file:line` and a rewrite. `voice_sheet.py` builds a terminology and
voice sheet from a glossary and lists contradictions. Exit 0 clean, 1 findings, 2 bad input.

```bash
python3 product-team/ux-writing/scripts/copy_audit.py product-team/ux-writing/assets/flawed_checkout.html --glossary product-team/ux-writing/assets/sample_glossary.json   # exit 1
python3 product-team/ux-writing/scripts/copy_audit.py product-team/ux-writing/assets/flawed_strings.yml --budget button=24 --format json   # exit 1
python3 product-team/ux-writing/scripts/voice_sheet.py product-team/ux-writing/assets/sample_glossary.json
```

## Product Workflows

### Feature prioritisation

```bash
python3 product-team/product-manager-toolkit/scripts/rice_prioritizer.py product-team/product-manager-toolkit/assets/sample_features.csv --capacity 20
python3 product-team/product-manager-toolkit/scripts/rice_prioritizer.py product-team/product-manager-toolkit/assets/sample_features.csv --format json > priorities.json
```

### User research to design

```bash
python3 product-team/product-manager-toolkit/scripts/customer_interview_analyzer.py product-team/product-manager-toolkit/assets/sample_interview.txt
python3 product-team/ux-researcher-designer/scripts/persona_generator.py product-team/ux-researcher-designer/assets/sample_research.json --segment-by segment
python3 product-team/product-designer/scripts/journey_mapper.py --stages product-team/product-designer/assets/sample_journey.json
```

### Ship or hold a release

```bash
python3 product-team/product-designer/scripts/usability_scorer.py --sus-responses product-team/product-designer/assets/sample_sus_flawed.csv --task-data product-team/product-designer/assets/sample_tasks_flawed.csv   # exit 1
python3 product-team/product-designer/scripts/design_critique.py --checklist --format json > checklist.json
```

## Quality Standards

All product tools follow `standards/output-standard.md`: a verdict and exit code (0 clean, 1
findings, 2 unusable input), input read from files, findings that quote the input with a fix, and
`--format text|json`. Standard library only. Skills with scripts ship sound, flawed and malformed
samples and an `assets/contract.json`; check one with
`python3 scripts/skill_contract_check.py --skill product-team/product-designer`.

## Additional Resources

- **Main documentation:** `../CLAUDE.md`
- **Agent guide:** `../agents/CLAUDE.md`

---

**Last Updated:** December 2026
