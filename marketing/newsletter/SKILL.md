---
name: newsletter
description: >
  Audit a newsletter issue before sending and its performance after: subject,
  links, unsubscribe, one call to action, then clicks, churn and complaints
  against your own median. Use when reviewing an issue draft or ESP export.
license: MIT
metadata:
  version: 1.0.0
  author: borghei
  category: marketing
  domain: email-marketing
  updated: 2026-12-03
  tags:
    - newsletter
    - email-marketing
    - deliverability
    - list-growth
    - click-rate
---
# Newsletter

## What you get

Give it one issue (HTML or markdown) and an email platform export (CSV). It quotes what is wrong in the issue, says which of your own recent issues the numbers fell behind, and ends with a verdict.

Real output (excerpt) of `python3 scripts/issue_checker.py assets/flawed_issue.html`, exit 1:

```
FIX 11 issues
Read assets/flawed_issue.html (HTML): 43 words, 8 links (5 unique), 2 images, 2 primary call(s) to action.

  1. [hard] placeholder-link at links: 1 link(s): "Join the club" -> href="#"
     rule: every link needs a real destination (internal heuristic)
     fix:  Replace each placeholder with the final URL before sending; a dead link is a click you paid for.
  2. [hard] no-unsubscribe-link at footer: no link or text matching unsubscribe / opt out / manage preferences
     rule: every commercial email needs a working opt-out (CAN-SPAM Act, 15 U.S.C. 7704(a)(3)-(5); Gmail and Yahoo bulk-sender requirements, 2024)
```

Real output (excerpt) of `python3 scripts/performance_analyzer.py assets/flawed_export.csv`, exit 1:

```
  6. [fix] clicks-below-own-median, "Big spring sale: everything must go" (2026-02-24): click rate 1.52% vs your median 3.45% over the 6 prior issues (-56%)
     rule: click rate no more than 30% below your own trailing median (internal heuristic)
     fix:  Open your best earlier issue "Five knots worth learning" (3.60% clicks) next to this one: reuse its call-to-action position and link count.
```

## When to Use

Use it for a draft issue you are about to send, or an export you want read. This skill is for the recurring editorial newsletter: one issue at a time, sent to a list that grows and shrinks.

- Lifecycle automation (welcome, onboarding, trial, re-engagement) belongs to **email-sequence**.
- Outbound prospecting to people who did not sign up belongs to **cold-email**.
- HTML template building belongs to **email-template-builder**.

## Clarify First

Ask only what would change the result; otherwise state the default you used. If the user wants a result straight away, produce it and state your assumptions at the top.

- **Which file?** The issue as HTML or markdown, and the platform export (one row per issue; unique clicks, not total).
- **Subject and preheader.** They are often not in the file: pass `--subject` and `--preheader`, or the tools report them as not provided.
- **Is it a curated digest?** Digests legitimately carry many links and several buttons: raise `--max-links` and `--max-ctas`.
- **Which ESP?** Its own bounce limit replaces the default in `--bounce-max`.

## Workflow 1: check an issue before sending

1. `python3 scripts/issue_checker.py issue.html --subject "..." --preheader "..."`
2. Fix the `[hard]` findings first (dead links, no unsubscribe), then re-run until the verdict is `PASS`.
3. Send a test to a Gmail and an Apple Mail inbox with images off, and read the plain-text part.

## Workflow 2: read performance after sending

1. Export every issue from your ESP with issue, send date, delivered, unique opens, unique clicks, unsubscribes, bounces, complaints and (best) list size.
2. `python3 scripts/performance_analyzer.py export.csv`
3. For a click-rate drop, run Workflow 1 on that issue's file and compare it with the best issue the finding names.
4. Rerun monthly; `--recent 8` widens the judged span.

## Python tools

Both print the verdict first (`PASS`, `FIX n issues`, or a one-line `BLOCKED:` on stderr), quote your input in every finding, name the rule and its source, and give the fix. No score is shown. Standard library only, no network.

| Exit | Meaning |
|------|---------|
| 0 | No findings |
| 1 | Findings to act on |
| 2 | Unusable input (missing, empty, JSON, unreadable, wrong columns, impossible counts) |

### `scripts/issue_checker.py`

Checks: subject and preheader length, empty preheader or one that repeats the subject; link count, duplicate and placeholder (`#`) links; plain-text cues (missing alt text, "click here" link text, thin text around images); image-only and image-linked sections; unsubscribe link and postal address; one clear primary call to action. Subject and preheader come from the flags, markdown front matter, `<meta name="subject">` / `<meta name="preheader">`, or an HTML preheader element.

```bash
python3 scripts/issue_checker.py assets/sample_issue.md
python3 scripts/issue_checker.py assets/flawed_issue.md --format json
python3 scripts/issue_checker.py issue.html --max-links 25 --max-ctas 3
```

### `scripts/performance_analyzer.py`

Reads the CSV (header names matched loosely) and shows a per-issue table. The latest `--recent` issues (default 4) are judged: click rate against the median of up to `--window` prior issues (needs 3), unsubscribe rate, complaint rate (Google and Yahoo 2024 limits), bounce rate, and list growth and churn when a list size column exists. Opens are shown as directional only and never judged: Apple Mail Privacy Protection (2021) inflates them, so clicks are the primary signal. Blank cells are reported as missing, never as zero.

```bash
python3 scripts/performance_analyzer.py assets/sample_export.csv
python3 scripts/performance_analyzer.py assets/flawed_export.csv --recent 3 --format json
python3 scripts/performance_analyzer.py export.csv --bounce-max 3
```

Limits and their sources are in `references/thresholds.json`. Check the current guidelines before relying on a figure.

## Anti-Patterns

### Sending without a working unsubscribe

**Mistake:** shipping an issue with no opt-out, or one that is text and not a link. It is a legal requirement and the shortest path to spam complaints: Google asks bulk senders to stay below 0.10% and never reach 0.30%. [PROVEN]

### Judging by opens

**Mistake:** reading open rate as engagement. Mail Privacy Protection inflates it; judge by clicks against your own trailing median of the last six issues, not a generic benchmark. [PROVEN]

### Many buttons, no lead

**Mistake:** several equal calls to action. They split clicks and make the issue impossible to learn from; keep one primary button and demote the rest to text links. [RECOMMENDED]

### Image-only sections and ignored churn

**Mistake:** putting headline or button text inside an image (blocked images leave a hole, and the plain-text part is empty), or celebrating clicks on a shrinking list; check the net list change. [RECOMMENDED]

## Scope & Limitations

- Checks the issue file you give it. It cannot see the plain-text part, headers (List-Unsubscribe, SPF, DKIM, DMARC) or rendering in real inboxes.
- Postal-address detection is a pattern match; non-listed address formats may be missed. CAN-SPAM is US law: GDPR and other regimes are out of scope, and this is not legal advice.
- The complaint figures are spam rates from Gmail Postmaster Tools and Yahoo; your ESP's complaint count is a proxy.
- The bounce limit, subject and preheader lengths, link counts and the 30% click drop are internal heuristics, configurable. Edit `references/thresholds.json` or use the flags.
- Implied new subscribers is an estimate (net change plus unsubscribes and complaints).
- Judges your own history; fewer than 3 prior issues means no click-rate judgement.

## Files

| Path | Contents |
|------|----------|
| `scripts/issue_checker.py` | Issue audit (HTML or markdown) |
| `scripts/performance_analyzer.py` | CSV export analysis |
| `references/thresholds.json` | Limits with sources |
| `assets/` | `sample_*` (exit 0), `flawed_*` (exit 1), `malformed_*` (exit 2) inputs and `contract.json` |
