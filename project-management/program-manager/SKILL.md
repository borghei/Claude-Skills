---
name: program-manager
description: >
  Runs multi-project programs: charters, governance, cross-project dependencies,
  benefits tracking and steering-committee reporting. Use when standing up a
  program, or when you have milestone, allocation or portfolio JSON and need
  overdue work, over-allocated people and RAG status with a fix for each.
license: MIT + Commons Clause
metadata:
  version: 1.0.1
  author: borghei
  category: project-ops
  domain: program-management
  updated: 2026-11-08
  tags: [program, portfolio, governance, strategic, coordination]
  python-tools: milestone_tracker.py, resource_allocator.py, portfolio_dashboard.py
---
# Program Manager

The agent acts as an expert program manager coordinating complex multi-project initiatives. It structures governance, manages cross-project dependencies, tracks benefits realization, and communicates status to steering committees with appropriate escalation.

## Core Capabilities

- **Program structure & governance** — portfolio→program→project→workstream hierarchy, governance bodies, decision rights, escalation matrix.
- **Charter creation** — business case, scope, structure, governance, and benefit-linked success criteria with required sponsor sign-off.
- **Dependency & critical-path mapping** — cross-project dependency matrix, integration tracking, mitigation for high-risk links.
- **Resource & benefits planning** — FTE/budget forecasting with over-allocation flags; benefits baselined at program start and tracked to target.
- **Status reporting & stakeholder management** — RAG dashboards per governance body, Mendelow power-interest segmentation, risk register scoring.

## When to Use

- Standing up a new program (structure, governance, charter, sponsor).
- Managing cross-project dependencies and a shared critical path.
- Tracking benefits realization against the original business case.
- Reporting program status to steering committees and managing escalations.

## Clarify First

Before generating the program artifact, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Which artifact:** program charter, dependency/critical-path map, benefits tracker, or steering status report (each has a distinct structure).
- **Audience / governance body:** steering committee, sponsor, or working team (sets the RAG altitude and escalation framing).
- **Project and dependency data:** the projects, cross-project links, and milestones in scope (the critical path and matrix are only as good as this).
- **Benefits baseline:** the original business-case targets, when tracking benefits (realization is meaningless without the baseline).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

Each tool reads one JSON file, prints text or `--format json` (`--json` is the same), and `--example` prints an input template. Run from the repo root; `assets/` holds a sound, a flawed and a malformed file per tool.

```bash
# Milestones: overdue, due within 7 days, late finishes, broken dependency links
python3 project-management/program-manager/scripts/milestone_tracker.py \
  --milestones project-management/program-manager/assets/flawed_milestones.json
# People: over 100%, under 50%, split across 3+ projects, FTE per project
python3 project-management/program-manager/scripts/resource_allocator.py \
  --resources project-management/program-manager/assets/flawed_resources.json
# Programs: RAG from schedule variance, budget burn and high risks; benefits to date
python3 project-management/program-manager/scripts/portfolio_dashboard.py \
  --portfolio project-management/program-manager/assets/flawed_portfolio.json --format json
```

Real output of the first command (excerpt):

```text
Milestone Tracker: Digital Transformation
As of 2026-03-25 (given). Read 6 milestones.
Findings:
  1. [overdue] 'Data Schema Finalized' is 5 day(s) overdue.
     Input: Data Schema Finalized: planned 2026-03-20, status In Progress, as of 2026-03-25 (5d late)
     Fix: Set a new planned_date for 'Data Schema Finalized' (the earliest realistic one is 2026-03-25 plus the remaining effort), or cut scope ...
FIX 3 issue(s)
```

- Every finding quotes the input line and gives a fix; `next_actions` lists the top three. Missing data is reported, never filled in.
- `milestone_tracker.py --as-of YYYY-MM-DD` sets the status date; it defaults to the file's `as_of`, then the latest `actual_date`. Statuses are `Complete`, `In Progress`, `Not Started`; every milestone needs `name`, `planned_date`, `status`.
- `resource_allocator.py` caps utilisation at 100% per person and reports raw demand separately. Under 50% total and the 10/20/40-point context-switching haircut (2, 3, 4+ projects) are internal heuristics, not benchmarks.
- `portfolio_dashboard.py` needs `budget`, `spent`, `schedule_variance_days` (positive = days late) and `high_risks` per program. RAG thresholds are internal heuristics: red when schedule is more than 15 days late, budget passes 110% or three or more high risks are open; amber at 5 days, 100% or one high risk.

## Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Nothing to act on (`PASS`) |
| `1` | Findings: overdue or due-soon milestones, over/under-allocated people, an AMBER or RED program (`FIX n issue(s)`) |
| `2` | Unusable input: missing or unreadable file, invalid JSON, empty list, missing required field, bad date or number. One line on stderr, no traceback |

Run the six-step workflow (structure → charter → dependencies → resources → benefits → status); the full procedure, tables, validation checkpoints and dashboard format are in the operating guide.

## Anti-Patterns

### Finding dependencies mid-program
**Mistake:** In week 12 of 16, Team A learns that Team B was meant to deliver an API that Team B never planned.
**Why it happens:** Each team plans its own scope, and nobody checks the cross-team asks against the other teams' plans at the start.
**Instead:** Reconcile every cross-team dependency with both teams in week 0 (see `execution/dependency-map/`). Then re-run the critical path at least every 2 weeks, so a slip on it shows up while there is still slack.

### Steering decks with no decisions
**Mistake:** The steering committee gets 40 slides of status that end with "any questions?" and no decision asked of leadership.
**Why it happens:** Reporting everything feels thorough and safe, and asking for a decision feels like exposing a problem.
**Instead:** Keep the deck under 15 slides and end with an Asks section naming each decision you need. A steering committee exists to decide. If nothing is asked, decisions slip because nobody surfaced them.

### Risks with no tripwire
**Mistake:** Every risk in the RAID log has a description but no tripwire, the specific signal that says the risk is now firing.
**Why it happens:** Describing a risk is quick. Choosing a measurable trigger means thinking through how it would show up.
**Instead:** Add a tripwire column to the RAID log and fill it for every risk. If you can't name a tripwire for a risk, check whether it is already an issue and move it there.

Seven more, each with a bad and a good example: `references/red-flags.md`.

## Reference Documentation

- `references/program-operating-guide.md` — read this when running the program: six-step workflow, governance/escalation tables, dependency matrix, dashboard example, stakeholder & risk management, tool commands, troubleshooting, and success criteria.
- `references/red-flags.md` — read this before publishing any program artifact (dependency map, RAID log, steering deck, status report): common failure modes with bad/good examples and fixes.

## Scope & Limitations

**In Scope:** Program charter creation, governance structure design, cross-project dependency management, benefits realization tracking, resource allocation planning, stakeholder communication, risk management, milestone tracking, steering committee facilitation, escalation management.

**Out of Scope:** Individual project execution (hand off to project managers), sprint-level delivery (hand off to `scrum-master/`), tool configuration (hand off to `jira-expert/`), production deployments (hand off to `delivery-manager/`), budget approval authority (retained by Steering Committee).

**Limitations:** Benefits realization accuracy depends on finance team providing baseline and actual financial data. Resource forecasting assumes stable team composition -- high attrition invalidates projections. Governance effectiveness requires consistent executive participation; sponsor turnover can reset program momentum. SAFe/LeSS scaling recommendations assume teams have achieved at least agile maturity Level 2.

## Integration Points

| Integration | Direction | What Flows |
|-------------|-----------|------------|
| `senior-pm/` | Bidirectional | Portfolio priorities inform program scope; program status feeds portfolio dashboard |
| `delivery-manager/` | PgM -> DM | Program milestones and release windows; cross-project deployment coordination |
| `agile-coach/` | Coach -> PgM | Scaling framework recommendations (SAFe, LeSS) inform program governance design |
| `scrum-master/` | SM -> PgM | Team velocity and capacity data for resource forecasting |
| `jira-expert/` | PgM -> Jira | Cross-project epic tracking, program-level dashboards, dependency issue types |
| `confluence-expert/` | PgM -> Confluence | Program charter, governance docs, stakeholder communication archives |

## Files

| File | Purpose |
|------|---------|
| `scripts/milestone_tracker.py` | Milestone status, variance, critical path |
| `scripts/resource_allocator.py` | Allocation and conflicts across projects |
| `scripts/portfolio_dashboard.py` | Program RAG and benefits dashboard |
| `assets/{sample,flawed,malformed}_{milestones,resources,portfolio}.json` | Sound (exit 0), flawed (exit 1) and malformed (exit 2) inputs; `assets/contract.json` runs them |
| `examples/northwind-ga-launch-portfolio.md` | Worked program for a GA launch |
