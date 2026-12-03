---
name: legal-meeting-briefing
description: >
  Builds a legal meeting briefing from a meeting file, lists every unfilled section as a preparation gap with the fix, and tracks action items with overdue and stale follow-up checks. Use when preparing for a deal review, board, regulatory, litigation, vendor, client, team or cross-functional meeting, or when auditing post-meeting action items.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: The Glass Room
  category: legal
  domain: legal-operations
  updated: 2026-04-10
  tags: [meeting-briefing, legal-ops, action-items, preparation, meetings]
---
> **⚠️ EXPERIMENTAL** — This skill is provided for educational and informational purposes only. It does NOT constitute legal advice. All responsibility for usage rests with the user. Consult qualified legal professionals before acting on any output.

# Legal Meeting Briefing Skill

## Overview

Production-ready toolkit for preparing structured briefings for meetings with legal relevance and tracking resulting action items. Supports 8 meeting types with type-specific preparation guidance, a 17-section briefing template, and action item management with priority levels and follow-up cadence. Designed for legal teams preparing counsel, in-house attorneys, and legal operations professionals for productive meetings.

## Table of Contents

- [Tools](#tools)
- [Reference Guides](#reference-guides)
- [Workflows](#workflows)
- [Meeting Types](#meeting-types)
- [Troubleshooting](#troubleshooting)
- [Success Criteria](#success-criteria)
- [Scope & Limitations](#scope--limitations)
- [Anti-Patterns](#anti-patterns)
- [Tool Reference](#tool-reference)

## Clarify First

Before generating the briefing, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Meeting type:** deal-review, board, regulatory, litigation, etc. — selects which type-specific sections appear (e.g. privilege considerations only for regulatory/litigation).
- **Participants with orgs and roles:** populate the counterparty-dynamics and interests sections; without them the brief is generic.
- **Objective / agenda:** sets the depth and which sections matter; drives the preparation-gap list.
- **Privilege sensitivity:** for regulatory/government or litigation meetings, determines what goes in the privilege section vs what can be shared.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Tools

### 1. Meeting Brief Generator (`scripts/meeting_brief_generator.py`)

Reads a meeting JSON file (or `--type/--title/--date` flags), fills 12 common sections plus 3-5 type-specific ones from your data, and turns every section you did not fill into a preparation gap with the exact JSON key to add. Nothing is invented: unfilled sections print `MISSING`. An explicit `[]` for `documents`, `open_issues` or `prior_actions` means "none" and is accepted.

Meeting file keys: `type`, `title`, `date` (YYYY-MM-DD), `time`, `location`, `participants` [{name, org, role, interests}], `agenda` [str], `background`, `legal_considerations`, `documents`, `open_issues`, `talking_points` [{topic, context}], `questions` [{question, why}], `decisions` [{decision, options, recommendation, deadline}], `prior_actions`, and `sections` {title: text} for the type-specific sections (deal-review: Deal Summary, Contract Status, Approval Requirements, Counterparty Dynamics, Red Lines; regulatory: Regulatory Body Context, Enforcement Patterns, Matter History, Privilege Considerations, Compliance Posture; the other types are listed in `references/meeting_type_guides.md`).

```bash
python3 scripts/meeting_brief_generator.py assets/sound_meeting.json
python3 scripts/meeting_brief_generator.py assets/flawed_meeting.json --format json
python3 scripts/meeting_brief_generator.py --type board --title "Q1 Board" --date 2026-04-20 \
  --agenda "Legal update,Risk report" --output q1_board_brief.md
```

Real output (`python3 scripts/meeting_brief_generator.py assets/flawed_meeting.json --today 2026-04-02`, excerpt):

```
Findings:
  [recommended field absent] Meeting Details: "time" not given
    why: attendees cannot confirm logistics
    fix: add "time": "14:00 CET"
  ...
  [required field absent] Privilege Considerations: no content for "sections.Privilege Considerations"
    why: privileged material may be shared by mistake without it
    fix: add "sections": {"Privilege Considerations": "..."}

FIX 15 preparation gap(s)
```

### 2. Action Item Tracker (`scripts/action_item_tracker.py`)

Stores items in a JSON file (`--storage`, default `./action_items.json`). `list` and `dashboard` report findings: `overdue`, `deadline-unparseable`, and `stale-follow-up` (no update within the follow-up cadence below, a heuristic from this skill's policy). A corrupt storage file is refused, never overwritten. `--today YYYY-MM-DD` fixes the clock for repeatable runs.

```bash
python3 scripts/action_item_tracker.py add --storage items.json --title "Draft NDA for Vendor X" \
  --owner "Jane Smith" --priority high --deadline 2026-04-20 --meeting "Series B Review"
python3 scripts/action_item_tracker.py list --storage items.json --filter-status open --filter-priority high
# ids are assigned by `add` (1, 2, ...); run `list` to see them. Use ids that exist.
python3 scripts/action_item_tracker.py update --storage items.json --id 1 --status in-progress --notes "Waiting for counterparty"
python3 scripts/action_item_tracker.py complete --storage items.json --id 1
python3 scripts/action_item_tracker.py dashboard --storage items.json --format json
```

Real output (`dashboard --storage assets/flawed_items.json --today 2026-04-02`, excerpt):

```
  [overdue] #1 "Draft NDA for Vendor X" (owner Jane Smith, high)
    input: deadline 2026-03-20 is 13 day(s) past  rule: deadline before today
    fix: Escalate to the meeting owner, then run: complete --id 1 or update --id 1 --deadline <new date> --notes "<why>"
...
FIX 4 issue(s)
```

## Exit Codes

| Code | Meaning | Examples |
|------|---------|----------|
| 0 | Clean / done | Briefing has no gaps; dashboard has no overdue or stale items; add/update/complete succeeded |
| 1 | Findings to act on | Briefing written with preparation gaps; overdue, stale or unreadable-deadline items |
| 2 | Unusable input (one-line message, no traceback) | Missing/empty/invalid JSON, unknown meeting type, bad date, unknown item id, missing storage file for `list`/`dashboard` |

Both tools take `--format text|json` (`--json` is an alias). Text output ends with a verdict line (`PASS` or `FIX n ...`).

## Reference Guides

| Reference | Purpose |
|-----------|---------|
| `references/meeting_type_guides.md` | Preparation guidance for all 8 meeting types |
| `references/briefing_templates.md` | Complete briefing template and action item tracking |

## Workflows

### 5-Step Briefing Methodology

| Step | Action | Output |
|------|--------|--------|
| 1. Identify Meeting | Determine meeting type, participants, objectives | Meeting classification |
| 2. Assess Preparation Needs | Select type-specific sections and depth | Section checklist |
| 3. Gather Context | Collect documents, prior notes, open issues | Background materials |
| 4. Synthesize into Briefing | Run generator; populate sections with gathered context | Draft briefing |
| 5. Identify Preparation Gaps | Review for missing info; flag items needing follow-up | Gap list |

### Meeting Type Selection

| Meeting Type | Key Indicator |
|-------------|---------------|
| Deal Review | Transaction under consideration or in progress |
| Board/Committee | Board of directors, audit committee, compensation committee |
| Vendor Call | Meeting with supplier, contractor, or service provider |
| Team Sync | Internal legal team meeting |
| Client/Customer | External client or customer-facing meeting |
| Regulatory/Government | Meeting with regulator, agency, or government body |
| Litigation/Dispute | Meeting about active or potential legal dispute |
| Cross-Functional | Meeting with stakeholders from multiple departments |

### Action Item Workflow

1. **Capture** -- Record action items during or immediately after meeting
2. **Assign** -- Set owner, priority, and deadline for each item
3. **Track** -- Monitor progress via dashboard; update status as work progresses
4. **Follow-Up** -- Follow cadence based on priority level
5. **Close** -- Mark complete when done; archive for audit trail

### Follow-Up Cadence

| Priority | Follow-Up Frequency | Escalation |
|----------|-------------------|------------|
| High | Daily check-in | Escalate after 2 missed days |
| Medium | Weekly check-in | Escalate after 1 missed week |
| Low | Monthly check-in | Escalate after 1 missed month |
| Overdue | Immediate escalation | Notify supervisor and meeting owner |

## Meeting Types

### Deal Review

Focus: Transaction analysis, contract review, approval requirements.

| Section | Content |
|---------|---------|
| Deal Summary | Parties, structure, value, timeline |
| Contract Status | Draft version, open issues, redline items |
| Approval Requirements | Who must approve; delegated authority limits |
| Counterparty Dynamics | Negotiation position, prior dealings, leverage |
| Red Lines | Non-negotiable terms and rationale |

### Board/Committee

Focus: Legal department update, risk highlights, governance.

| Section | Content |
|---------|---------|
| Legal Department Update | Headcount, budget, key accomplishments |
| Risk Highlights | Top legal risks with likelihood and impact |
| Regulatory Update | Recent regulatory changes affecting the organization |
| Pending Approvals | Items requiring board or committee action |
| Litigation Summary | Active matters, reserves, settlement status |

### Regulatory/Government

Focus: Compliance posture, enforcement patterns, privilege considerations.

| Section | Content |
|---------|---------|
| Regulatory Body Context | Agency structure, jurisdiction, enforcement priorities |
| Enforcement Patterns | Recent enforcement actions in the sector |
| Matter History | Prior interactions, submissions, correspondence |
| Privilege Considerations | What is privileged; what can be shared |
| Compliance Posture | Current compliance status; remediation progress |

## Troubleshooting

| Problem | Cause | Solution |
|---------|-------|----------|
| Brief missing type-specific sections | Wrong meeting type selected | Review meeting type descriptions; select the most specific type |
| Participants not formatted | Not a JSON array | Use valid JSON array: `'[{"name":"X","org":"Y","role":"Z"}]'` |
| Action items not persisting | Tracker uses file-based storage | Pass the same `--storage` path every time; check write permission |
| Exit 2 "not valid JSON" | Storage or meeting file is corrupt | Fix the file; the tracker never overwrites a file it cannot parse |
| Overdue items not flagged | Clock/timezone mismatch | Verify system date; deadlines use YYYY-MM-DD format |
| Agenda items not populating | Comma-separated format expected | Use `--agenda "Item 1,Item 2,Item 3"` format |
| Brief full of MISSING | Fields absent from the meeting file | Add the keys named in each finding's `fix` line |
| Action item ID not found (exit 2) | Wrong id | Run `list` to see the ids present |

## Success Criteria

- **Preparation Coverage**: Every legal meeting has a briefing covering all relevant sections for its type
- **Action Item Capture** (suggested target, not measured by the tools): capture every action item with owner, deadline, and priority within 24 hours
- **On-Time Completion** (suggested target, not measured by the tools): complete action items by their deadline; `dashboard` shows your actual overdue count
- **Meeting Effectiveness**: Participants report improved preparation and productivity (measured by survey)
- **Follow-Up Compliance**: High-priority items followed up daily; medium weekly; low monthly

## Scope & Limitations

**This skill covers:**
- Meeting briefing generation with type-specific sections for 8 meeting types
- Action item tracking with CRUD operations, filtering, and status dashboard
- Follow-up cadence management based on priority levels
- Preparation gap identification for pre-meeting readiness

**This skill does NOT cover:**
- Calendar integration or meeting scheduling
- Real-time meeting notes or transcription
- Email drafting or distribution of briefings
- Document management or version control for meeting materials
- Video conferencing or collaboration tool integration

## Anti-Patterns

| Anti-Pattern | Why It Fails | Better Approach |
|--------------|-------------|-----------------|
| Generic briefing for all meeting types | Misses type-specific concerns; wastes prep time on irrelevant sections | Select correct meeting type; use type-specific guidance |
| Capturing action items days after meeting | Details forgotten; ownership unclear; deadlines slip | Capture during meeting or within 2 hours; use tracker immediately |
| Single owner for all items | Creates bottleneck; no accountability for individual tasks | Assign specific owner per item; each item has exactly one owner |
| No follow-up on action items | Items go stale; commitments missed; trust erodes | Follow cadence: high=daily, medium=weekly, low=monthly |
| Skipping privilege considerations for regulatory meetings | Inadvertent privilege waiver; disclosed protected communications | Always complete privilege section for regulatory/government meetings |

## Tool Reference

Run `python3 scripts/meeting_brief_generator.py --help` and `python3 scripts/action_item_tracker.py --help` for the full option lists. Briefing sections are listed in `references/briefing_templates.md`.
