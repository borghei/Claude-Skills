---
name: source-cited-metrics
description: >
  Cite the system, period and retrieval time behind every business number, and
  reconcile conflicts between tools. Use when reporting revenue, signups, spend,
  traffic or other business metrics from connected tools.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: data-analytics
  domain: source-cited-metrics
  updated: 2026-12-14
  tags: [metrics, data-provenance, reconciliation, reporting, citations]
---
# Source-Cited Metrics

The agent reports a business number only with the system that produced it, the period it covers,
and when it was retrieved. When two connected tools disagree, the agent reconciles the gap with
evidenced bridge items instead of averaging the two or silently picking one.

## When to Use

Quoting or reviewing a business number from a connected tool: revenue, MRR, signups, spend,
traffic, pipeline, tickets. Also when two dashboards disagree, or when a number in a report has
no traceable query behind it.

## Clarify First

The output is a citation block, and its shape is set by which system owns the metric and what
period is asked about. Settle these before auditing; when one is missing and would change the
result, ask about it, otherwise use a sensible default and say which one.

- **Metric and definition:** "MRR" can mean at list price, net of discounts, or annual plans / 12.
  The definition decides the owner and which tools will disagree.
- **System of record:** each tool owns a different question. A copied sheet or dashboard is never
  the owner.
- **Period and end date:** month-to-date, a closed calendar month and a rolling 30 days are three
  different numbers.
- **Readership:** a working note needs the citation line; an external report needs the bridge
  attached when two systems differ.

## Quick Start

Write each number you intend to quote as a JSON claim (`metric`, `value`, `unit`, `period_start`,
`period_end`, `source_system`, `source_kind`, `retrieved_at`, `query`), then audit it.

```bash
# Sound claims: PASS, exit 0
python3 data-analytics/source-cited-metrics/scripts/citation_audit.py \
  data-analytics/source-cited-metrics/assets/sample_claims.json --as-of 2026-12-14

# Flawed claims: conflict, uncited field, stale pull, sheet used as a source (exit 1)
python3 data-analytics/source-cited-metrics/scripts/citation_audit.py \
  data-analytics/source-cited-metrics/assets/flawed_claims.json --as-of 2026-12-14

# Reconcile two systems through a bridge; exit 0 when the gap is fully explained
python3 data-analytics/source-cited-metrics/scripts/reconcile_bridge.py \
  data-analytics/source-cited-metrics/assets/sample_bridge.json
```

Real output from the flawed sample and the balanced bridge (trimmed):

```
FIX 6 issue(s) (4 high, 2 medium) in 5 claim(s) from assets/flawed_claims.json
6. [high] CONFLICTING_VALUES — MRR 48,200.00 (Stripe) vs 51,200.00 (QuickBooks) — 5.86% apart (tolerance 0.5%)
   Fix: Do not average and do not pick silently. Run reconcile_bridge.py to explain the gap, then quote the owner system with the bridge attached.

PASS — Revenue reconciliation, 2026-11-01..2026-11-30 (Stripe vs QuickBooks)
Bridged: 1,850.00 of 1,850.00; residual +0.00 (tolerance 0.5% = 241.00)
Result: the gap is fully explained by the bridge
```

## Tools Overview

| Tool | What it does | Exit codes |
|------|--------------|------------|
| `scripts/citation_audit.py claims.json` | Checks citation fields, owner-system source, period validity, retrieval age (`--max-age-days`, default 30), derived-claim basis, and same-metric conflicts (`--tolerance`, default 0.5%) | `0` clean, `1` findings, `2` unusable |
| `scripts/reconcile_bridge.py bridge.json` | Subtracts evidenced bridge items from the gap between two systems and reports the unexplained residual (`--tolerance`, default 0.5%) | `0` agrees or bridged, `1` residual or missing evidence, `2` unusable |

Both tools read local JSON with the standard library only, and support `--format json`.

## The citation line

Every reported number carries one line:

```
MRR = 48,200.00 USD | 2026-11-01..2026-11-30 | Stripe (billing) | retrieved 2026-12-14T09:12:00Z | query: active subscriptions as of 2026-11-30
```

The query is a short exact filter, not a SQL dump. A derived number (rate, ratio) lists its basis
metric names so each component has its own line.

## Workflow

1. **Pin the definition.** One sentence: what is counted, what is excluded (trials, refunds, test
   accounts, tax), and the currency. Validate: the sentence names an include rule and at least
   one exclusion.
2. **Resolve the system of record.** Use the owner map (`references/metric-owner-map.md`); a
   sheet or dashboard is context, never the cited source. Validate: `source_kind` is a system
   kind (`billing`, `accounting`, `crm`, `ads`, `analytics`, `app_database`, `helpdesk`).
3. **Pull the value and record the query** plus an ISO UTC `retrieved_at`. Validate: re-running
   the saved query would return the same value.
4. **Audit the claim set** with `citation_audit.py` and fix every finding it lists. Validate:
   re-run until it exits `0`.
5. **Reconcile before quoting** when two systems differ: run `reconcile_bridge.py` with each
   difference as a signed amount and the report that proves it, walking the ladder below in
   order. Validate: the output says `Result: the gap is fully explained by the bridge`, or the
   residual is reported as an open item. [RECOMMENDED]
6. **Write each number with its citation line attached.** If a required input is missing, say so
   and stop rather than estimating. [PROVEN]
7. **Keep the claims JSON with the deliverable** so a reader can re-run the query and get the
   same value. Validate: the saved queries are reproducible.

## Owner map and reconciliation ladder

The full owner map, definition checklist and worked examples are in
`references/metric-owner-map.md`. The short version:

| Metric family | Owner system kind | Another tool that will differ |
|---|---|---|
| Subscriptions, MRR, ARR, invoices | billing | accounting shows recognised revenue; sheets are stale copies |
| Recognised revenue, expenses, margin, cash | accounting | billing shows collected cash; CRM shows bookings |
| Pipeline, deals, win rate | CRM | an exported forecast sheet |
| Ad spend, ROAS, CPC | the ad platform report | a dashboard that samples or lags |
| Sessions, traffic, CTR | analytics | the product database counts accounts, not visitors |
| Signups, churn, activation | the product database | analytics overcounts unverified signups |

Walk this ladder in order and stop at the first rung that explains the gap:

1. **Definition mismatch** — one side includes trials, refunds or annual plans differently.
2. **Period mismatch** — UTC vs local month, invoice vs cash date, 30-day vs calendar month.
   Re-pull both sides; a bridge cannot fix different periods.
3. **Scope mismatch** — test accounts, internal accounts, bulk imports, duplicates.
4. **Timing cut-off** — a payment or refund recorded after the close.
5. **Genuine gap** — report the residual with the bridge and name the definition owner; do not
   average it away. [RECOMMENDED]

## Anti-Patterns

### Averaging two systems
**Mistake:** Reporting the mean of billing (48,200) and accounting (51,200) because they are close.
**Why it happens:** It looks cautious and ends the question.
**Instead:** Quote the owner system for the question asked and attach the bridge; the bridge is
the answer, not a midpoint.

### The dashboard headline as source
**Mistake:** Citing a dashboard screenshot or copied finance sheet.
**Why it happens:** The dashboard is faster to read than the system of record.
**Instead:** Pull from the system the dashboard reads from; `citation_audit.py` flags
`source_kind` of `spreadsheet` or `dashboard` as `PRIMARY_SOURCE_REQUIRED`.

### An estimate dressed as a number
**Mistake:** Quoting a number when no connector is available and the estimate is unlabelled.
**Instead:** Say the source is not connected and stop. Never fill the gap with an estimate that
reads like a retrieval. [PROVEN]

### Bridging with an unexplained plug
**Mistake:** Adding a "timing differences" line with no evidence to zero the residual.
**Instead:** Every bridge item names the report or query that proves it;
`reconcile_bridge.py` flags `BRIDGE_ITEM_NO_EVIDENCE` and any residual above tolerance.

## Reference Documentation

- `references/metric-owner-map.md` — full owner map, definition checklist, ladder examples and
  the rule-by-rule reading of both tools' findings.
- `assets/sample_claims.json`, `assets/flawed_claims.json`, `assets/malformed_claims.json` —
  sound (exit 0), flawed (exit 1) and malformed (exit 2) inputs for the audit tool.
- `assets/sample_bridge.json`, `assets/flawed_bridge.json`, `assets/malformed_bridge.json` — the
  three cases for the bridge tool; `assets/contract.json` lists the CI runs.

**Confidence:** [PROVEN] cite the system of record with period and retrieval time, never average
two sources. [RECOMMENDED] walk the ladder in order before calling a gap genuine.
[EXPERIMENTAL] the keyword owner map in `citation_audit.py` covers common metric names only;
extend it when a metric is missing.
