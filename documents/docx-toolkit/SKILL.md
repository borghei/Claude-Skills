---
name: docx-toolkit
description: >
  Audit Microsoft Word (.docx) documents for heading hierarchy, comments,
  tracked changes, and style consistency. Use when
  reviewing a contract draft, preparing a document for handoff, or enforcing a
  style guide.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: documents
  domain: document-automation
  updated: 2026-05-04
  python-tools: docx_auditor.py
  tech-stack: docx, OOXML
  tags:
    - docx
    - word
    - document-audit
    - tracked-changes
    - ooxml
---

# Docx Toolkit

Audit `.docx` files using the standard library only — no `python-docx` required. Reads OOXML directly with `zipfile` + `xml.etree`.

---

## Table of Contents

- [Keywords](#keywords)
- [Quick Start](#quick-start)
- [Core Workflows](#core-workflows)
- [Tools](#tools)
- [Reference Guides](#reference-guides)
- [Templates](#templates)
- [Best Practices](#best-practices)
- [Scope & Limitations](#scope--limitations)

---

## Keywords

docx, Word, Microsoft Word, document, document review, comments, tracked changes, redline, headings, style guide, word count, document audit

---

## Clarify First

Before running the audit, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Audit purpose (pre-handoff cleanup, contract-review triage, or style-guide enforcement):** selects the workflow and the thresholds you apply.
- **Recipient (external customer, opposing counsel, internal):** sets the tolerance for leftover comments and tracked changes.
- **Allowed style set (for style-guide enforcement):** defines what counts as a non-conforming style.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

```bash
python3 scripts/docx_auditor.py contract.docx
```

Real run on the bundled flawed sample (`python3 scripts/docx_auditor.py assets/flawed_redline.docx`, exit 1):

```
Read: 14 words, 6 paragraphs, 0 tables, 0 hyperlinks, 0 images, 1 comments, 2 tracked-change marks
...
1. open comment: Dana: "Check this cap with counsel"
   Fix: Resolve or delete this comment in Word (Review > Delete) before sending.
2. tracked changes present: 2 mark(s) in 1 paragraph(s), first near: "Payment due in 3060 days."
   Fix: Review > Accept All Changes (or Reject All), then turn Track Changes off.
3. heading level skipped: H1 -> H3 at "Termination"
   Fix: Restyle "Termination" as Heading 2 or add the missing Heading 2.

FIX 3 issue(s) before handoff
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | `PASS`, no pre-handoff issues |
| 1 | `FIX n issue(s)`: comments, tracked changes, heading gaps, empty heading, first heading not H1, style sprawl or a style outside `--allowed-styles` |
| 2 | `BLOCKED`: file missing, not a ZIP/.docx, no `word/document.xml`, or no text to audit (message on stderr) |

Samples: `assets/sample_clean.docx` (0), `assets/flawed_redline.docx` (1), `assets/malformed.docx` and `assets/empty.docx` (2).

---

## Core Workflows

### Workflow 1: Pre-Handoff Document Audit

**Goal:** Catch the issues that embarrass a sender — leftover comments, unresolved track changes, broken heading hierarchy — before the document leaves.

**Steps:**
1. Run: `python3 scripts/docx_auditor.py document.docx`
2. Review the audit output:
   - Comment count > 0 → resolve or remove before sending
   - Tracked changes detected → accept or reject before sending
   - Heading-hierarchy gaps (H1 → H3 with no H2) → restructure
   - Style sprawl (more than 8 paragraph styles, an internal heuristic; change with `--max-styles`) → consolidate
3. Re-run until clean

**Time Estimate:** 5-15 minutes per document.

### Workflow 2: Contract Review Triage

**Goal:** Quantify how much rework a returned contract needs before reading it line-by-line.

**Steps:**
1. Run audit on the returned `.docx`
2. Comment count > 20 or tracked-change paragraphs > 30% (rules of thumb, not standards; the audit JSON gives `audit.comment_count` and `audit.tracked_change_paragraphs`, nested under the top-level `audit` key next to `verdict` and `findings`) → expect a heavy review pass; schedule time
3. Comment count < 5 → likely cosmetic; quick turnaround possible
4. Use `references/docx_review_checklist.md` for the actual content review

**Time Estimate:** 1 minute per document for triage.

### Workflow 3: Style-Guide Enforcement

**Goal:** Detect documents drifting from your style guide before they ship to a customer.

**Steps:**
1. Define allowed styles in your style guide (see `assets/style_compliance_template.md`)
2. Run `python3 scripts/docx_auditor.py candidate.docx --allowed-styles Normal,Heading1,Heading2` (style ids as Word stores them, e.g. `Heading1`)
3. Every style outside the set is reported with its paragraph count (exit 1)
4. Map non-conforming paragraphs back to standard styles

**Time Estimate:** 2-5 minutes per document.

---

## Tools

### docx_auditor.py

Reads a `.docx` file as a ZIP archive and parses OOXML directly. No external dependencies.

```bash
# Human-readable
python3 scripts/docx_auditor.py document.docx

# JSON
python3 scripts/docx_auditor.py document.docx --format json
```

**Reports:**
- Word and paragraph counts
- Heading hierarchy (with gap detection)
- Number of comments
- Tracked changes (count, paragraphs affected, sample text)
- Comment authors and text
- Findings, each with the quoted evidence and a fix
- Unique paragraph styles used
- Hyperlink count
- Image count
- Table count

**Limits:** This tool reads existing docx files. For *generating* docx, use the templates in `assets/` and edit in Word, or install `python-docx` separately.

---

## Reference Guides

- **`references/docx_review_checklist.md`** — Pre-handoff checklist; common rework triggers; mistakes that survive automated audits

---

## Templates

- **`assets/style_compliance_template.md`** — Format for declaring allowed paragraph styles
- **`assets/handoff_checklist_template.md`** — Pre-send checklist with sign-off boxes

---

## Best Practices

- **Audit before every external send.** A 30-second audit is cheap insurance (opinion, not a measured figure).
- **Resolve comments before "Final v3.docx".** Files named "final" with active comments are how lawyers get tickled.
- **Lock heading hierarchy.** H1 → H3 with no H2 breaks navigation, accessibility, and table-of-contents generation.
- **Prefer styles over inline formatting.** A style change in one place beats hundreds of inline overrides.

---

## Scope & Limitations

**In Scope:**
- Read-only audit of `.docx` files with `scripts/docx_auditor.py`, which parses OOXML with `zipfile` and `xml.etree` and needs no third-party package
- Word and paragraph counts, heading hierarchy with gap detection, comment count, tracked-changes detection, paragraph styles in use, and hyperlink, image and table counts
- Three workflows: pre-handoff audit, contract review triage, and style-guide enforcement
- A review checklist and templates for allowed styles and pre-send sign-off

**Out of Scope:**
- Creating or editing `.docx` files, including accepting tracked changes or deleting comments; the tool only reads
- Reviewing what a contract says (see `legal/contract-review/`)
- Writing or editing the document's prose (see `marketing/copy-editing/`)
- Producing formatted documents from markdown (see `markdown-html/md-document/`)

**Important Caveats:**
- The auditor reports counts and structure. It does not render the document, so layout, page breaks and visual formatting are not checked.
- Style enforcement uses the ids you pass in `--allowed-styles`; it does not read a style guide document.
- It does not check cross-references or a table of contents for broken targets.
- The triage thresholds, such as more than 20 comments or style sprawl, are rules of thumb. Content errors like a wrong name, jurisdiction or figure need a human read, as the review checklist states.

---

## Integration Points

- Pairs with `legal/` skills for contract redlines
- Pairs with `marketing/copywriting/` for content review
- Used by `c-level-advisor/board-deck-builder` for board-pack documents
