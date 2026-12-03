---
name: gdpr-audit-prep
description: >
  Scores GDPR audit readiness from a controls YAML and checks a ROPA against Article 30,
  quoting each gap with a concrete fix, plus 4/8/12-week sprint plans and a DPO playbook.
  Use when a supervisory authority inquiry, customer DPA audit or internal GDPR audit is
  4-12 weeks away, when readiness gaps surface, or when the ROPA needs completing.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: compliance
  domain: ra-qm-team
  updated: 2026-05-27
  tags: [gdpr, audit-prep, ropa, dpia, data-protection, dpo-engagement, eu-privacy]
---

# GDPR Audit Prep

Operational playbook for GDPR audit preparation — whether triggered by a Data Protection Authority (DPA) inquiry, customer-side DPA review, internal compliance audit, or annual self-assessment.

When to use this skill vs. gdpr-dsgvo-expert:
- **This skill**: audit imminent (4-12 weeks); need execution sprint
- **gdpr-dsgvo-expert**: building GDPR program; designing DPIA process; multi-quarter

---

## When to use this skill

| Situation | Skill applies |
|-----------|---------------|
| Supervisory authority inquiry received | Yes — start immediately; engage DPO |
| Customer DPA audit / questionnaire | Yes — `scripts/gdpr_readiness_score.py` first |
| Annual internal GDPR audit | Yes — standard sprint |
| ROPA needs rapid update | Yes — `scripts/ropa_completeness_checker.py` |
| New high-risk processing → DPIA needed | Use `ra-qm-team/gdpr-dsgvo-expert` for DPIA design |

---

## The audit-prep sprint at a glance

### 4-week sprint (well-prepared org, periodic review)

```
Week 1: ROPA review + DPO engagement plan
Week 2: Gap remediation (policies, notices, technical)
Week 3: Evidence compilation + walkthroughs
Week 4: Audit week / submission
```

### 8-week sprint (gaps remaining)

```
Weeks 1-2: ROPA update + gap identification
Weeks 3-5: Gap closure (DPAs, notices, security, retention)
Weeks 6-7: Evidence + walkthroughs
Week 8: Audit
```

### 12-week sprint (DPA inquiry response)

```
Weeks 1-2: Inquiry analysis + response strategy + DPO engagement
Weeks 3-8: Targeted evidence collection + remediation
Weeks 9-10: Formal response drafting + legal review
Weeks 11-12: Submission + ongoing dialogue
```

See [references/gdpr-pre-audit-checklist.md](references/gdpr-pre-audit-checklist.md) for the full pre-audit punch list and [references/dpo-engagement-playbook.md](references/dpo-engagement-playbook.md) for DPO-coordinated audit response.

---

## Critical GDPR audit areas

### 1. ROPA (Records of Processing Activities, Article 30)

Every processing activity documented:
- Purpose of processing
- Categories of data subjects + data types
- Recipients (internal + external)
- International transfers (and lawful basis)
- Retention periods
- Security measures
- Lawful basis (consent, contract, legitimate interest, etc.)
- DPIA reference (if high-risk)

Audit gap: ROPA incomplete, stale, or missing for processing activities surfaced during audit.

### 2. Privacy Notices (Article 13/14)

- Privacy notice published + current
- Contains all required information (data controller, purposes, lawful basis, retention, rights, complaints contact, etc.)
- Easily accessible (no dark patterns)
- Translated for EU member states (where required)

### 3. Data Subject Rights (Article 12-23)

- Process documented + tested
- Response time tracked (< 1 month standard; extension possible)
- Identity verification
- Records of requests and responses (last 12 months)

### 4. Data Protection Impact Assessments (DPIAs, Article 35)

- High-risk processing activities identified
- DPIA conducted for each
- Mitigations documented
- DPO consulted (Article 35.2)

### 5. Data Processing Agreements (Article 28)

- DPA with every processor (vendor, sub-service org)
- Covers required clauses (Article 28.3)
- Annual review

### 6. Security Measures (Article 32)

- Technical and organizational measures documented
- Risk-appropriate (encryption, access control, backup, etc.)
- Tested and reviewed

### 7. Breach Notification (Article 33/34)

- Process documented
- 72-hour authority notification capability
- Past-period breaches: notified appropriately + documented

### 8. International Transfers (Chapter V)

- Mechanism for each transfer (SCCs, BCRs, adequacy decision)
- Transfer Impact Assessment (TIA) for non-adequacy countries
- Schrems II compliance for US transfers

---

## Clarify First

Before running the audit-prep, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Audit trigger:** supervisory-authority inquiry, customer DPA audit, internal audit, or annual self-assessment (sets the 4/8/12-week sprint and whether formal response drafting is needed).
- **Org readiness:** well-prepared vs gaps remaining (picks the 4-week vs 8-week sprint).
- **Processing scope and role:** controller vs processor, and which activities/ROPA are in scope (drives the ROPA and DPA focus).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick start

Run from the skill folder. The `assets/` samples run as written; replace them with your own files.

```bash
cd ra-qm-team/audit-prep/gdpr-audit-prep
python3 scripts/gdpr_readiness_score.py --config assets/controls_flawed.yaml
python3 scripts/ropa_completeness_checker.py --ropa assets/ropa_flawed.yaml
python3 scripts/gdpr_readiness_score.py assets/controls_sound.yaml --format json
```

1. **Readiness score**: copy `assets/controls_sound.yaml`, set each control to `true` or `false`, run the first command on your copy.
2. **ROPA completeness**: copy `assets/ropa_sound.yaml`, one entry per processing activity, run the second command on your copy.
3. **Engage DPO**: walk through the findings and finalize sprint scope.
4. **Execute sprint** per [references/gdpr-pre-audit-checklist.md](references/gdpr-pre-audit-checklist.md).

Real output (`ropa_completeness_checker.py assets/ropa_flawed.yaml`, trimmed):

```
**Verdict**: FIX 18 issues across 2 of 2 activities

| Activity | Fields present | Findings |
| Wellness programme | 77% | 7 |
| Website analytics | 15% | 11 |

- **Wellness programme / transfer_mechanism**: `international_transfers: United States; transfer_mechanism: <absent>`
  - Rule: Art. 30(1)(e) and Chapter V: a transfer needs a safeguard
  - Fix: Add transfer_mechanism: adequacy | SCCs-2021 | BCRs, per recipient country.
```

## Input format

Both tools take one YAML file as a positional argument or via `--config` / `--ropa`.

- **Controls** (`gdpr_readiness_score.py`): top-level `areas:` mapping of area name to control name to `true` / `false`. A control left out counts as "not reported", not as met. See `assets/controls_sound.yaml`.
- **ROPA** (`ropa_completeness_checker.py`): top-level `activities:` list; each entry has `name`, `purpose`, `data_subjects`, `data_categories`, `recipients`, `international_transfers`, `transfer_mechanism`, `retention_period`, `security_measures`, `lawful_basis`, `dpia_reference`, `special_category_data_flag`, `controller_contact`, `dpo_contact`, `last_updated`. Lawful-basis names are normalised (`legitimate interest`, `legitimate-interests` and `legitimate_interests` are the same). See `assets/ropa_sound.yaml`.

Options: `--format text|markdown|json` (`--json` is an alias), `--output FILE` to write the report.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: all controls met / ROPA complete |
| 1 | Findings: gaps reported, each with the quoted input and a fix |
| 2 | Unusable input (missing file, empty, wrong shape): one-line error, no traceback |

Samples in `assets/`: `*_sound.yaml` exits 0, `*_flawed.yaml` exits 1, `*_malformed.yaml` exits 2. `assets/contract.json` lists every run, checked by `python3 scripts/skill_contract_check.py --skill ra-qm-team/audit-prep/gdpr-audit-prep`.

---

## Common GDPR audit failures

- **ROPA missing or out-of-date.** Often the first thing an auditor asks.
- **Privacy notice generic** — boilerplate not actually reflecting actual processing.
- **DPIA missing for high-risk processing** (AI / profiling / large-scale monitoring / sensitive data).
- **DPAs not signed with all processors** — easy oversight; substantial finding.
- **International transfer mechanism** unclear post-Schrems II.
- **Breach notification process untested** — first breach is the test.
- **Consent not freely given** — bundled consent, pre-ticked boxes, take-it-or-leave-it.
- **No DPO appointed** when required (Article 37 — public authority, large-scale monitoring, etc.).
- **Data subject rights process untested** — request comes in, no one knows what to do.

---

## Tooling

| Script | Purpose |
|--------|---------|
| `scripts/gdpr_readiness_score.py` | Score current state per GDPR area; identify gaps |
| `scripts/ropa_completeness_checker.py` | Validate ROPA structure and completeness per Article 30 |

---

## Scope & Limitations

**In Scope:**
- GDPR audit-prep sprints of 4, 8 or 12 weeks for supervisory-authority inquiries, customer DPA audits, internal audits and annual self-assessments
- Readiness scoring (0-100) per GDPR area, with a sprint recommendation, from `gdpr_readiness_score.py`
- ROPA completeness checks per Article 30 from `ropa_completeness_checker.py`
- Audit checklists for ROPA, privacy notices, data subject rights, DPIAs, Article 28 agreements, security, breach notification and international transfers, plus a DPO engagement playbook

**Out of Scope:**
- Building a GDPR program or designing the DPIA process (see `ra-qm-team/gdpr-dsgvo-expert/`)
- Carrying out a DPIA (see `legal/dpia-assessment/`)
- US privacy laws (see `ra-qm-team/ccpa-cpra-privacy-expert/`)
- Running several frameworks in one program (see `ra-qm-team/audit-prep/compliance-readiness/`)

**Important Caveats:**
- Both tools read YAML you prepare. They check that fields are present and score what you report; they do not test processing, notices or security measures.
- A high score is not a supervisory authority's view and not legal advice. A formal inquiry response should go through your DPO and legal review, as the sprint plan sets out.
- Transfer mechanisms and regulator guidance change over time. Check current guidance before relying on a transfer assessment.

---

## References

- [gdpr-pre-audit-checklist.md](references/gdpr-pre-audit-checklist.md) — full checklist per GDPR area
- [dpo-engagement-playbook.md](references/dpo-engagement-playbook.md) — DPO-coordinated audit response

---

## Related skills

- `ra-qm-team/gdpr-dsgvo-expert` — deep GDPR program management
- `ra-qm-team/audit-prep/compliance-readiness` — multi-framework readiness (GDPR + ISO 27001 + SOC 2)
- `ra-qm-team/ccpa-cpra-privacy-expert` — US privacy counterpart
- `ra-qm-team/audit-prep/ai-act-readiness` — EU AI Act overlay for AI processing
