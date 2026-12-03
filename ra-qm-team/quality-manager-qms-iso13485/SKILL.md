---
name: quality-manager-qms-iso13485
description: >
  ISO 13485 Quality Management System implementation and maintenance for medical
  device organizations: QMS design, document control, internal audit, CAPA and
  certification support. Use when building or auditing an ISO 13485:2016 QMS, when
  you need an internal audit checklist by clause or process, or when you have a
  completed audit record to check for missing evidence, NCs and unaudited clauses.
license: MIT + Commons Clause
metadata:
  version: 1.1.0
  author: borghei
  category: compliance
  domain: quality-management
  updated: 2026-06-15
  tags:
    - iso-13485
    - qms
    - design-control
    - supplier-qualification
    - medical-device
---
# Quality Manager - QMS ISO 13485 Specialist

ISO 13485:2016 Quality Management System implementation, maintenance, and certification support for medical device organizations. Covers the full lifecycle from gap analysis through certification, plus the FDA QMSR transition (effective Feb 2026), digital/electronic QMS, and AI-enabled device considerations.

## Core Capabilities

- **QMS implementation** — gap analysis, Quality Manual (Clause 4.2.2), the 6 mandatory documented procedures, four-tier document hierarchy, certification readiness
- **Document control** — numbering conventions, change control, review schedules, electronic document management (eDMS)
- **Internal audit** — annual audit programs, individual audit execution, auditor qualification, finding classification (Clause 8.2.4)
- **Process validation** — IQ/OQ/PQ protocols, revalidation triggers, special-process examples (Clause 7.5.6)
- **Supplier qualification** — A/B/C categorization, scored evaluation, monitoring, software/cloud provider assessment (Clause 7.4)
- **Cross-framework integration** — FDA QMSR, 21 CFR Part 11 / EU Annex 11, ISO 42001 (AI), remote/hybrid audits, cybersecurity-driven CAPA

## When to Use

- Building an ISO 13485:2016 QMS from scratch or remediating gaps
- Preparing for or transitioning to the FDA QMSR
- Establishing document control, internal audit, validation, or supplier programs
- Modernizing to a digital/electronic QMS (Part 11 / Annex 11)
- Integrating AI-enabled device or cybersecurity requirements into the QMS

## Clarify First

Before building or assessing the QMS, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Task:** QMS implementation/gap analysis, internal audit, process validation, or supplier qualification (picks the workflow and script).
- **Standard scope:** ISO 13485 only, FDA QMSR transition, or digital QMS (Part 11 / Annex 11) (determines which requirements and retained FDA items apply).
- **Certification stage:** building from scratch, remediating gaps, or certification readiness (sets the depth).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

```bash
python3 scripts/qms_audit_checklist.py --clause 7.3            # group 7.3.x, or one clause like 7.3.2
python3 scripts/qms_audit_checklist.py --process design-control
python3 scripts/qms_audit_checklist.py --audit-type system --format json
python3 scripts/qms_audit_checklist.py --process capa --results assets/flawed_audit_results.json
```

`--results FILE` checks a completed audit record (JSON list of `{clause, result: C|NC|OBS|NA, evidence}`).
It flags NCs, results without evidence, unknown clauses and in-scope clauses never audited. Real output:

```
Read 3 entries covering 2 of 2 clauses in scope.
Tally: C=1 NC=1 OBS=0 NA=0
- [nonconformity] 8.5.2 Corrective Action: NC - CAPA-014 closed without effectiveness check
    fix: state the requirement not met, open a correction and a CAPA decision under 8.5.2, ...
- [no-evidence] 8.5.3 Preventive Action: C with no evidence
- [unknown-clause] entry 3: clause '9.9'
FIX 3 issues
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Checklist generated, list printed, or `--results` record is clean |
| 1 | `--results` has findings (NC, missing evidence, unknown clause, unaudited clause) |
| 2 | Unusable input: unknown clause/process, no action given, unreadable/empty/non-JSON results file |

Samples: `assets/sample_audit_results.json` (exit 0), `flawed_` (exit 1), `malformed_` (exit 2).
The checklist question bank is the tool's own wording of the ISO 13485:2016 clauses, not the standard's text;
verify against your licensed copy.

## References

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/core-workflows.md](references/core-workflows.md)** — step-by-step workflows + tables for QMS implementation, document control, internal audit, process validation, and supplier qualification. Read when executing any core QMS process.
- **[references/process-reference.md](references/process-reference.md)** — ISO 13485 clause structure, management review inputs (5.6.2), record retention, and decision frameworks (exclusions, NC disposition tree, CAPA initiation). Read when mapping clauses or making disposition/CAPA decisions.
- **[references/advanced-integration.md](references/advanced-integration.md)** — FDA QMSR alignment, digital QMS, 21 CFR Part 11 / EU Annex 11, remote audits, ISO 42001 AI integration, software/cloud supplier qualification, cybersecurity CAPA. Read when modernizing the QMS or integrating cross-framework requirements.
- **[references/operations-and-troubleshooting.md](references/operations-and-troubleshooting.md)** — troubleshooting table, success criteria, and the full `qms_audit_checklist.py` flag reference. Read when diagnosing tool output or validating QMS completeness.
- **[references/iso13485-clause-requirements.md](references/iso13485-clause-requirements.md)** — detailed requirements for each ISO 13485:2016 clause with audit questions. Read when interpreting a specific clause in depth.
- **[references/qms-process-templates.md](references/qms-process-templates.md)** — ready-to-use templates for document control, audit, CAPA, supplier, and training. Read when producing QMS artifacts.

## Scope & Limitations

**In Scope:**
- ISO 13485:2016 QMS implementation from gap analysis through certification
- Document control system design (numbering, approval, change control, review schedules)
- Internal audit program planning and execution per Clause 8.2.4
- Process validation methodology (IQ/OQ/PQ) per Clause 7.5.6
- Supplier qualification and monitoring per Clause 7.4
- FDA QMSR transition planning and gap analysis
- Digital QMS implementation (eDMS, Part 11, Annex 11 requirements)
- Remote and hybrid audit methodology
- AI-enabled medical device QMS considerations (ISO 42001 integration)

**Out of Scope:**
- Clinical evaluation or clinical investigation management (use regulatory-affairs-head for clinical evidence strategy)
- Product-specific design control execution (the skill provides the design control framework, not product-specific design inputs/outputs)
- Sterilization validation protocol development (requires product-specific expertise per ISO 11135/11137/17665)
- Regulatory submission preparation (use fda-consultant-specialist or mdr-745-specialist)
- Post-market surveillance program execution (use risk-management-specialist for post-production risk monitoring)
- IT infrastructure or cybersecurity implementation (use infrastructure-compliance-auditor for technical security)

## Integration Points

| Skill | Integration |
|-------|------------|
| [quality-manager-qmr](../quality-manager-qmr/) | QMR oversees QMS effectiveness; management review inputs include QMS process performance metrics |
| [capa-officer](../capa-officer/) | CAPA system (Clause 8.5) is a core QMS process; CAPA effectiveness feeds into management review |
| [qms-audit-expert](../qms-audit-expert/) | Internal audit program (Clause 8.2.4) evaluates QMS processes; audit findings drive CAPA and improvement |
| [quality-documentation-manager](../quality-documentation-manager/) | Document and record control (Clause 4.2) provides the documentation foundation for the entire QMS |
| [risk-management-specialist](../risk-management-specialist/) | ISO 14971 risk management integrates with design control (Clause 7.3) and product realization planning (Clause 7.1) |
| [fda-consultant-specialist](../fda-consultant-specialist/) | QMSR alignment requires mapping FDA-specific requirements (MDR reporting, UDI, Part 11) beyond ISO 13485 |
| [regulatory-affairs-head](../regulatory-affairs-head/) | Regulatory strategy informs QMS scope, market-specific requirements, and certification timelines |
