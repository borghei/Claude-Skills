---
name: team-communications
description: >
  Audit a team's recurring meetings (cost, KEEP/TRIM/ASYNC/KILL verdicts), route
  pending messages to sync, async or a written decision, and check a status
  update for progress, risk, decision and ask. Use when the calendar is full,
  updates go unread, blockers surface late, or a team goes distributed.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: project-management
  domain: pm-execution
  updated: 2026-11-08
  tags: [async, meeting-load, status-updates, escalation, timezones, team-operations]
---

# Team Communications

The operating system a delivery team runs its information on: which channel a
given message belongs in, how much the recurring calendar actually costs, how a
status update survives a 20-second executive skim, and what happens when
someone is blocked. Most teams never design this — it accretes, one
well-intentioned meeting at a time, until 30% of the week is gone and blockers
still surface three days late.

## When to use this skill

- **The calendar is full and nobody can say why** — you need the meeting load
  measured in person-hours and dollars before you can argue about it
- **Status updates go unread** — stakeholders keep asking questions the update
  already answered, which means it is not skimmable
- **Blockers surface late** — a problem that existed Monday first appears in
  Thursday's status, because there is no escalation path with an SLA
- **A team goes distributed or adds a third timezone** — the sync-heavy rhythm
  that worked co-located silently taxes one region
- **Recurring "should this be a meeting?" arguments** — you need a routing rule
  the team agreed to in advance, not a per-case negotiation
- **New team formation** — write the charter on day one, before the calendar
  fills with rituals nobody will later feel able to cancel

## Inputs the skill expects

- A calendar export of recurring meetings: title, duration, cadence, attendees,
  day and start time (UTC)
- The people involved with roles, timezones, and fully-loaded hourly cost
- Recent decision counts per recurring meeting (last month), plus whether each
  has an agenda and written notes
- A draft status update, or a recent one that failed to land
- The team's core-hours overlap and current escalation path, if either exists
- What is currently going wrong: unread updates, late blockers, or calendar load

## Clarify First

Before generating, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Which failure you are fixing — load, unread updates, or late blockers:** the three have opposite remedies; cutting meetings without installing written status makes late blockers worse.
- **Core-hours overlap across the team:** under 3 hours the recommendation inverts from "meet on disagreement" to "sync is an escalation".
- **Whether cancelling meetings is actually in scope:** an audit you cannot act on is a grievance document; if the calendar is fixed, the leverage moves entirely to written quality.
- **Fully-loaded hourly cost, or permission to estimate it:** the dollar figure is what moves stakeholders; base salary alone understates it (loaded cost is commonly assumed to be well above salary; the multiplier is a heuristic, use your finance team's figure).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflows

### Workflow 1 — Audit and cut the meeting load

1. Export recurring meetings into the calendar JSON shape (see
   `assets/sample_calendar.json`): people with hourly cost and timezone,
   meetings with duration, cadence, attendees, day, start time.
2. Record **decisions produced in the last month** per meeting series, and
   whether each has an agenda and written notes. This is the input the audit
   turns on — estimate it with the meeting owner rather than skipping it.
3. Run the auditor. Read three outputs: total annual cost, per-meeting
   verdicts, and per-person maker hours.
4. Publish the numbers **before proposing any cut**. Agreement that the total
   is too high has to precede the argument about any specific meeting.
5. Cancel every `KILL` outright, convert every `ASYNC` to a written update with
   a comment window, then merge the 60%+ audience overlaps.
6. Re-audit in six weeks. Expect some regrowth (heuristic, not a measured rate) — that is normal, cut it again.

```bash
python3 scripts/meeting_load_auditor.py \
  --input assets/sample_calendar.json \
  --maker-hours-target 24 --format text
```

### Workflow 2 — Route the week's communications

1. List the decisions, announcements and questions currently pending, one entry
   each in `assets/sample_messages.json` shape.
2. For each, record the four routing variables: reversibility (`one_way` /
   `two_way`), stakeholder count, shared context (`low` / `medium` / `high`),
   and hours until it is needed.
3. Run the router. Every message gets a channel, an urgency band, an SLA, and
   the reason — which is what makes the routing defensible when someone
   disagrees.
4. Check the sync share. Above 34% the team is buying calendar time to
   compensate for thin written context; fix the writing, not the calendar.
5. Freeze the resulting rules into the charter template so the next routing
   argument resolves by reference instead of by seniority.

```bash
python3 scripts/channel_router.py \
  --input assets/sample_messages.json \
  --core-overlap-hours 3 --format text
```

### Workflow 3 — Score a status update before sending it

1. Draft the update against `assets/status_update_template.md`.
2. Check it. The tool looks for the four load-bearing elements (progress, risk,
   decision needed, ask), a verdict in the lede, quantified claims, hedges,
   jargon and structure. Each finding quotes your draft and gives a rewrite or a
   line to paste in. There is no 0-100 score: it could not separate a weak update
   from a strong one reliably.
3. Fix in the order the tool lists, completeness gaps first, because a missing
   ask costs more than a long sentence.
4. Send only at exit 0 (`PASS`). Otherwise rewrite and re-run.
5. Track how many updates pass first time. A team that rarely passes has a
   reporting problem, not a bad week.

```bash
python3 scripts/status_update_scorer.py \
  --input assets/sample_status_update.json \
  --format text
```

### Real output

```bash
python3 scripts/channel_router.py assets/flawed_messages.json
```

```
COMMUNICATION CHANNEL ROUTING
FIX 4 issues
Read: 5 messages, 4 routed; core-hours overlap: 1h; sync share 75.0%
...
[f5] Decide whether to adopt the new linter
     -> UNROUTED
        why: missing: reversibility, stakeholders, needs_decision, urgency_hours, context_shared
...
2. sync-heavy mix: [f1] Split ownership of the billing service between two teams
   rule: sync share 75.0% > 34% (heuristic)
   fix:  Write a one-page context doc for f1 and set context_shared to 'medium'; re-route ...
```

## Decision frameworks

Tags on the headings below: **[HEURISTIC]** means the rule is well established in practice and the tool enforces it; **[RECOMMENDED]** means a sensible default threshold to tune to your team.

### Channel routing — first rule that fires wins [HEURISTIC]

| Rank | Condition | Channel |
|------|-----------|---------|
| 1 | Emotional load: performance, pay, conflict, standing | Live 1:1 |
| 2 | Irreversible (one-way door) + a decision needed | Written decision record with a named approver |
| 3 | 8+ people and no decision to make | Broadcast |
| 4 | Low shared context + a decision needed | Live meeting with agenda and pre-read |
| 5 | Decision needed within 8 hours | Live meeting — faster than one async round trip |
| 6 | Everything else | Async thread |

Seniority of the requester never appears in this table. A VP wanting a meeting
is not a reason; a VP lacking context is (rank 4).

### Meeting verdicts — decisions per month is the test [HEURISTIC]

| Verdict | Trigger | Action |
|---------|---------|--------|
| **KEEP** | Produces decisions, has agenda and notes | Leave it alone |
| **TRIM** | Produces decisions but leaks structure | Fix the agenda or notes, or cut duration 25% |
| **ASYNC** | Under 1 decision/month, or 8+ people in a "working session" | Written update + comment window |
| **KILL** | Under 1 decision/month **and** no agenda | Cancel; announce the replacement channel |

Decisions per month is the best available proxy for value: countable, hard to
game without actually deciding things, and it correctly kills status meetings,
which produce zero decisions by design.

### Load and readability thresholds [RECOMMENDED]

| Metric | Healthy | Danger |
|--------|---------|--------|
| IC meeting hours per week | under 6h (15%) | over 10h (25%) |
| Uninterrupted maker hours per week | 24h+ | under 20h |
| Sync share of routed traffic | under 34% | over 50% |
| Status update length | under 400 words | over 600 words |
| Average sentence length | 18-22 words | over 28 words |
| Quantified claims per update | 3+ | 0 |

### Escalation

Acknowledgement is not resolution — "seen it, answer Thursday" fully satisfies
an acknowledge SLA and stops the requester re-pinging. Escalation is a **process
failure signal, not an interpersonal act**; say so in the charter, or the team
develops silent blockers, which cost far more than the discomfort they avoid.

The full SLA ladder by urgency band and the three-strike escalation rule are in
`references/channel-selection-and-meeting-load.md`; the charter template ships
them ready to fill in.

## Anti-Patterns

### Watermelon Status
**Mistake:** Reporting green week after week, then going red two weeks before the deadline.
**Why it happens:** Each individual week genuinely feels recoverable, and a yellow invites questions the author does not yet have answers to. Optimism compounds silently.
**Instead:** Go yellow the week a risk becomes plausible, not the week it becomes certain, and attach an owner and a mitigation date. One defensible red buys more credibility than a quarter of unearned greens — and the scorer's risk element exists precisely to force the disclosure.

### Cutting Meetings Without Installing the Written Channel
**Mistake:** Cancelling the status meeting and the alignment sync in the same week the audit lands, with nothing replacing them.
**Why it happens:** The audit makes the waste vivid and the cuts feel like the whole intervention. The written replacement is unglamorous and gets deferred.
**Instead:** Install the weekly written status **first**, run both for one cycle, then cancel. The meetings were carrying real information badly; removing the carrier before building a new one converts a load problem into a late-blocker problem, which is more expensive.

### Escalation Treated as Aggression
**Mistake:** A team where going to a manager about a blocker is read as tattling, so people wait and hint instead.
**Why it happens:** Nobody wrote down what escalation is for, so everyone infers it from the one time it went badly.
**Instead:** Write in the charter that escalation is a process failure signal, not an interpersonal act, and specify the three strikes by role. Making the ladder public converts strike 3 into a paperwork step rather than a confrontation, because the record already exists.

### Async Adopted Without Teaching Writing
**Mistake:** Declaring the team async-first, then watching decisions take two weeks and quietly reinstating the meetings.
**Why it happens:** Async is treated as a channel choice rather than a skill. High Slack volume is mistaken for async maturity, when it is often level-1 verbal culture conducted in writing.
**Instead:** Standardise the decision record shape — decision, approver, options with costs, consequences, comment deadline — before removing sync time. Escalate to a 20-minute call after two unresolved comment rounds, and post the outcome back into the doc.

### The Immortal Recurring Meeting
**Mistake:** A meeting created for a launch three years ago that still runs weekly with six attendees.
**Why it happens:** Nobody has standing to cancel someone else's meeting, and the original owner has left, so it has no one to defend or kill it.
**Instead:** Give every recurring meeting an expiry date 3-6 months out at creation, plus a named owner. At expiry it is re-justified or it dies by default. Where one already exists with no owner, trial-cancel it for four weeks and ask what broke — roughly two-thirds never come back.

## Exit codes (all three tools)

| Code | Meaning |
|------|---------|
| `0` | No findings: every meeting KEEP, mix healthy and every message routed, or the update passes every check |
| `1` | Findings to act on (each quotes the input and gives a fix) |
| `2` | Unusable input: missing or unreadable file, invalid JSON, wrong shape, bad enum or number, update under 15 words. One-line message, no traceback |

All three take the file positionally or via `--input`, `--format text|json` (`--json` is an alias).
Facts the tools need are never defaulted: an unrouted message or an UNKNOWN meeting verdict is reported
as missing input. Cost totals say which person lacks an `hourly_cost` instead of counting them as zero.

## Files

| File | Purpose |
|------|---------|
| `scripts/meeting_load_auditor.py` | Person-hours, annual cost, KEEP/TRIM/ASYNC/KILL verdicts, double bookings, consolidation proposal |
| `scripts/channel_router.py` | Routes each message to sync / async / written decision / 1:1 / broadcast with reasons and an SLA |
| `scripts/status_update_scorer.py` | Checks a draft for progress/risk/decision/ask, lede, numbers, hedges, jargon and structure; quoted findings with rewrites |
| `references/channel-selection-and-meeting-load.md` | Routing model, cost arithmetic, verdict rubric, consolidation, timezone regimes, escalation ladder, status thresholds, instrumentation |
| `references/operating-rhythm-and-charter.md` | Six-ritual minimum rhythm, ritual design rules, async writing standards, channel taxonomy, maturity model, rollout sequence, failure modes |
| `assets/communication_charter_template.md` | One-page charter: core hours, channel and meeting rules, SLAs, escalation, decision protocol, timezone norms |
| `assets/status_update_template.md` | Update skeleton built for a 20-second executive skim |
| `assets/sample_calendar.json` | Runnable 8-person, 8-meeting calendar export |
| `assets/sample_messages.json` | Runnable set of 7 pending communications |
| `assets/sample_status_update.json` | Runnable mid-quality draft (exit 1) |
| `assets/sound_*`, `assets/flawed_*`, `assets/malformed_*` | Exit 0 / 1 / 2 samples for each tool (calendar, messages, status update) |
| `assets/contract.json` | Runs verified by `scripts/skill_contract_check.py` |

## Scope & Limitations

**In Scope:**
- Meeting-load audit: person-hours, annual cost, KEEP/TRIM/ASYNC/KILL verdicts, double bookings, maker hours per person and a consolidation proposal (`meeting_load_auditor.py`)
- Channel routing of pending messages to live 1:1, written decision record, broadcast, live meeting or async thread, with an urgency band, SLA and reason (`channel_router.py`)
- Status update checking for the four required elements, lede, quantification, hedges, jargon and structure (`status_update_scorer.py`)
- A one-page communication charter covering core hours, channel and meeting rules, SLAs, escalation and timezone norms

**Out of Scope:**
- Writing the status update content from project data (see `project-management/execution/status-update-generator/`)
- Summarizing or analyzing individual meetings and transcripts (see `project-management/meeting-analyzer/` and `project-management/execution/summarize-meeting/`)
- Mapping stakeholders by power and interest (see `project-management/execution/stakeholder-map/`)
- Changing calendars, posting messages or editing chat tools; the tools only read JSON or text files and print results

**Important Caveats:**
- Inputs are manual. The calendar export, hourly costs and decisions per month have to be prepared by hand, and decisions per month is an estimate made with the meeting owner.
- Meeting verdicts use decisions per month as a proxy for value. A meeting that produces trust or context but few decisions can be marked ASYNC or KILL wrongly.
- The status checker tests structure and readability, not whether the reported facts are true.
- Thresholds such as the 34% sync share, the 24 maker hours, the 40-hour week, 46 meeting weeks per year, the 1.25-1.4x loaded-cost multiplier and the expected meeting regrowth after a cut (override with `--work-week-hours`, `--weeks-per-year`) are this skill's heuristics, not sourced benchmarks. The team decides whether they fit.
