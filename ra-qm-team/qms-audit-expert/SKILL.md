---
name: qms-audit-expert
description: >
  ISO 13485 internal audit expertise for medical device QMS, with a script that
  checks an audit program (overdue, never-audited, repeat-finding and uncovered
  clauses) and builds a risk-based schedule. Use when planning an internal audit
  program, classifying nonconformities, verifying CAPA closure, or preparing for an
  external audit.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: compliance
  domain: quality-audit
  updated: 2026-03-31
  tags: [iso-13485, audit, nonconformity, quality-audit, certification]
---
# QMS Audit Expert

ISO 13485 internal audit methodology for medical device quality management systems.

---

## Table of Contents

- [Audit Planning Workflow](#audit-planning-workflow)
- [Audit Execution](#audit-execution)
- [Nonconformity Management](#nonconformity-management)
- [External Audit Preparation](#external-audit-preparation)
- [Reference Documentation](#reference-documentation)
- [Tools](#tools)

---

## Clarify First

Before planning or executing the audit, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Audit purpose:** internal scheduled audit, external/certification prep, or mock audit (sets the scope and formality).
- **Processes/clauses in scope:** which ISO 13485 clauses (drives the checklist and frequency).
- **Risk level and prior findings per process:** picks audit frequency and sample size.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Audit Planning Workflow

Plan risk-based internal audit program:

1. List all QMS processes requiring audit
2. Assign risk level to each process (High/Medium/Low)
3. Review previous audit findings and trends
4. Determine audit frequency by risk level
5. Assign qualified auditors (verify independence)
6. Create annual audit schedule
7. Communicate schedule to process owners
8. **Validation:** All ISO 13485 clauses covered within cycle

### Risk-Based Audit Frequency

| Risk Level | Frequency | Criteria |
|------------|-----------|----------|
| High | Quarterly | Design control, CAPA, production validation |
| Medium | Semi-annual | Purchasing, training, document control |
| Low | Annual | Infrastructure, management review (if stable) |

### Audit Scope by Clause

| Clause | Process | Focus Areas |
|--------|---------|-------------|
| 4.2 | Document Control | Document approval, distribution, obsolete control |
| 5.6 | Management Review | Inputs complete, decisions documented, actions tracked |
| 6.2 | Training | Competency defined, records complete, effectiveness verified |
| 7.3 | Design Control | Inputs, reviews, V&V, transfer, changes |
| 7.4 | Purchasing | Supplier evaluation, incoming inspection |
| 7.5 | Production | Work instructions, process validation, DHR |
| 7.6 | Calibration | Equipment list, calibration status, out-of-tolerance |
| 8.2.2 | Internal Audit | Schedule compliance, auditor independence |
| 8.3 | NC Product | Identification, segregation, disposition |
| 8.5 | CAPA | Root cause, implementation, effectiveness |

### Auditor Independence

Verify auditor independence before assignment:

- [ ] Auditor not responsible for area being audited
- [ ] No direct reporting relationship to auditee
- [ ] Not involved in recent activities under audit
- [ ] Documented qualification for audit scope

---

## Audit Execution

Conduct systematic internal audit:

1. Prepare audit plan (scope, criteria, schedule)
2. Review relevant documentation before audit
3. Conduct opening meeting with auditee
4. Collect evidence (records, interviews, observation)
5. Classify findings (Major/Minor/Observation)
6. Conduct closing meeting with preliminary findings
7. Prepare audit report within 5 business days
8. **Validation:** All scope items covered, findings supported by evidence

### Evidence Collection

| Method | Use For | Documentation |
|--------|---------|---------------|
| Document review | Procedures, records | Document number, version, date |
| Interview | Process understanding | Interviewee name, role, summary |
| Observation | Actual practice | What, where, when observed |
| Record trace | Process flow | Record IDs, dates, linkage |

### Audit Questions by Clause

**Document Control (4.2):**
- Show me the document master list
- How do you control obsolete documents?
- Show me evidence of document change approval

**Design Control (7.3):**
- Show me the Design History File for [product]
- Who participates in design reviews?
- Show me design input to output traceability

**CAPA (8.5):**
- Show me the CAPA log with open items
- How do you determine root cause?
- Show me effectiveness verification records

See `references/iso13485-audit-guide.md` for complete question sets.

### Finding Documentation

Document each finding with:

```
Requirement: [Specific ISO 13485 clause or procedure]
Evidence: [What was observed, reviewed, or heard]
Gap: [How evidence fails to meet requirement]
```

**Example:**
```
Requirement: ISO 13485:2016 Clause 7.6 requires calibration
at specified intervals.

Evidence: Calibration records for pH meter (EQ-042) show
last calibration 2024-01-15. Calibration interval is
12 months. Today is 2025-03-20.

Gap: Equipment is 2 months overdue for calibration,
representing a gap in calibration program execution.
```

---

## Nonconformity Management

Classify and manage audit findings:

1. Evaluate finding against classification criteria
2. Assign severity (Major/Minor/Observation)
3. Document finding with objective evidence
4. Communicate to process owner
5. Initiate CAPA for Major/Minor findings
6. Track to closure
7. Verify effectiveness at follow-up
8. **Validation:** Finding closed only after effective CAPA

### Classification Criteria

| Category | Definition | CAPA Required | Timeline |
|----------|------------|---------------|----------|
| Major | Systematic failure or absence of element | Yes | 30 days |
| Minor | Isolated lapse or partial implementation | Recommended | 60 days |
| Observation | Improvement opportunity | Optional | As appropriate |

### Classification Decision

```
Is required element absent or failed?
├── Yes → Systematic (multiple instances)? → MAJOR
│   └── No → Could affect product safety? → MAJOR
│       └── No → MINOR
└── No → Deviation from procedure?
    ├── Yes → Recurring? → MAJOR
    │   └── No → MINOR
    └── No → Improvement opportunity? → OBSERVATION
```

### CAPA Integration

| Finding Severity | CAPA Depth | Verification |
|------------------|------------|--------------|
| Major | Full root cause analysis (5-Why, Fishbone) | Next audit or within 6 months |
| Minor | Immediate cause identification | Next scheduled audit |
| Observation | Not required | Noted at next audit |

See `references/nonconformity-classification.md` for detailed guidance.

---

## External Audit Preparation

Prepare for certification body or regulatory audit:

1. Complete all scheduled internal audits
2. Verify all findings closed with effective CAPA
3. Review documentation for currency and accuracy
4. Conduct management review with audit as input
5. Prepare facility and personnel
6. Conduct mock audit (full scope)
7. Brief personnel on audit protocol
8. **Validation:** Mock audit findings addressed before external audit

### Pre-Audit Readiness Checklist

**Documentation:**
- [ ] Quality Manual current
- [ ] Procedures reflect actual practice
- [ ] Records complete and retrievable
- [ ] Previous audit findings closed

**Personnel:**
- [ ] Key personnel available during audit
- [ ] Subject matter experts identified
- [ ] Personnel briefed on audit protocol
- [ ] Escorts assigned

**Facility:**
- [ ] Work areas organized
- [ ] Documents at point of use current
- [ ] Equipment calibration status visible
- [ ] Nonconforming product segregated

### Mock Audit Protocol

1. Use external auditor or qualified internal auditor
2. Cover full scope of upcoming external audit
3. Simulate actual audit conditions (timing, formality)
4. Document findings as for real audit
5. Address all Major and Minor findings before external audit
6. Brief management on readiness status

---

## Reference Documentation

### ISO 13485 Audit Guide

`references/iso13485-audit-guide.md` contains:

- Clause-by-clause audit methodology
- Sample audit questions for each clause
- Evidence collection requirements
- Common nonconformities by clause
- Finding severity classification

### Nonconformity Classification

`references/nonconformity-classification.md` contains:

- Severity classification criteria and decision tree
- Impact vs. occurrence matrix
- CAPA integration requirements
- Finding documentation templates
- Closure requirements by severity

---

## Tools

### Audit Schedule Optimizer

```bash
python3 scripts/audit_schedule_optimizer.py assets/flawed_processes.json --today 2026-12-03
python3 scripts/audit_schedule_optimizer.py processes.json --format json
cat processes.json | python3 scripts/audit_schedule_optimizer.py -
```

Reads your process list, reports findings (each quotes the input value and gives a fix), and
builds a dated schedule. Intervals come from risk level: HIGH 90, MEDIUM 180, LOW 365 days
(internal heuristic, per the table above; ISO 13485 only requires planned intervals). Audits
are capped per calendar month (`--audits-per-month`, default 4). It never invents processes:
no input means exit 2. Pass `--today YYYY-MM-DD` for a reproducible plan.

Real output (excerpt):

```
Read 9 processes (as of 2026-12-03, horizon 12 months, max 4 audits/month)

- [overdue] Document Control: last_audit_date 2025-10-01, MEDIUM risk -- 248 days past due; MEDIUM-risk interval is 180 days (internal heuristic), due 2026-03-30.
  Fix: Audit Document Control now (first slots in the schedule), before any routine audit.
- [never-audited] Training and Competency: last_audit_date missing -- No audit date recorded for Training and Competency.
  Fix: Schedule Training and Competency in the first slot below and record the date in the input.
- [overdue] Design Control: last_audit_date 2026-03-15, HIGH risk -- 173 days past due; HIGH-risk interval is 90 days (internal heuristic), due 2026-06-13.
  Fix: Audit Design Control now (first slots in the schedule), before any routine audit.
- [repeat-findings] Design Control: previous_findings: 4 -- 3 or more prior findings (internal heuristic) suggests a systemic cause.
...
Audits per month: 2026-12=3, 2027-02=2, 2027-03=2, 2027-05=2, 2027-06=4, 2027-07=2, 2027-08=3, 2027-09=1, 2027-11=4, 2027-12=1

Next actions:
1. Audit Document Control now (first slots in the schedule), before any routine audit.
2. Schedule Training and Competency in the first slot below and record the date in the input.
3. Make the next Design Control audit a focused audit of the closed CAPAs' effectiveness.

FIX 6 issues
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | No findings (`PASS`) |
| 1 | Findings the program owner must act on (`FIX n issues`) |
| 2 | Unusable input: missing, empty, invalid JSON, bad `risk_level` or date (`BLOCKED: ...`, on stderr) |

### Process input

```json
{
  "processes": [
    {"name": "Design Control", "iso_clause": "7.3", "risk_level": "HIGH",
     "last_audit_date": "2024-06-15", "previous_findings": 2}
  ]
}
```

`name` and `risk_level` (HIGH/MEDIUM/LOW) are required. `last_audit_date` is `YYYY-MM-DD`; leave it
out for a never-audited process (reported as a finding, scheduled first). `iso_clause` is used for
the coverage check against the eleven clauses in the scope table plus 8.2.1.
Samples: `assets/sample_processes.json` (exit 0), `assets/flawed_processes.json` (exit 1),
`assets/malformed_processes.json` (exit 2).

---

## Audit Program Metrics

Track audit program effectiveness:

| Metric | Target | Measurement |
|--------|--------|-------------|
| Schedule compliance | >90% | Audits completed on time |
| Finding closure rate | >95% | Findings closed by due date |
| Repeat findings | <10% | Same finding in consecutive audits |
| CAPA effectiveness | >90% | Verified effective at follow-up |
| Auditor utilization | 4 days/month | Audit days per qualified auditor |

---

## Troubleshooting

| Problem | Likely Cause | Resolution |
|---------|-------------|------------|
| A process appears several times in the schedule | The horizon is longer than its interval | Each process repeats every interval inside `--months`. Shorten `--months` or accept the repeats. |
| Exit 2 with `last_audit_date ... is not YYYY-MM-DD` | Date not in ISO 8601 | Use `YYYY-MM-DD`; the tool refuses other formats instead of guessing. |
| Audits pushed past their due date | More audits due than `--audits-per-month` allows | Raise `--audits-per-month` or add auditors; overdue items still go first. |
| `uncovered-clause` finding | Input process list is incomplete | Add the process named in the finding's fix line. |
| Finding classified as Minor but should be Major | Classification was applied inconsistently | Apply the decision tree: systematic failure or absent element = Major; isolated lapse = Minor. Consider whether the finding could affect product safety (auto-escalate to Major). |
| External auditor raises finding already closed internally | CAPA effectiveness verification not completed before external audit | Ensure all internal audit findings have completed CAPA with documented effectiveness verification before the external audit date. Close the loop, do not just complete the action. |
| Audit report rejected by process owner | Findings not supported by objective evidence | Every finding must reference specific evidence (document number, record ID, observation details). Rework findings using the Requirement-Evidence-Gap format documented in this skill. |

---

## Success Criteria

- Annual audit schedule covers 100% of ISO 13485 clauses with risk-based frequency (quarterly for high-risk, semi-annual for medium, annual for low)
- Schedule compliance rate exceeds 90% (audits completed on time vs. planned)
- All Major findings result in full root cause analysis CAPA initiated within 30 days and verified effective within 6 months
- Finding closure rate exceeds 95% by due date, with no overdue Major findings at any point
- Repeat finding rate below 10% across consecutive audit cycles, demonstrating effective corrective actions
- Auditor independence verified and documented for every audit assignment (no self-auditing of own work area)
- Mock audit conducted before every external certification or surveillance audit with all Major and Minor findings resolved

---

## Scope & Limitations

**In Scope:**
- ISO 13485:2016 internal audit planning, scheduling, and execution
- Risk-based audit frequency optimization
- Nonconformity classification (Major/Minor/Observation) with decision tree
- CAPA integration for audit findings
- External audit preparation and mock audit protocols
- Audit program metrics and effectiveness tracking

**Out of Scope:**
- External audit execution (this skill supports preparation for and response to external audits, not conducting them)
- Regulatory inspection management (FDA, Notified Body inspections have jurisdiction-specific protocols beyond internal audit scope)
- Detailed CAPA root cause analysis methodology (use capa-officer skill for 5-Why, Fishbone, FTA, FMEA)
- ISO 19011 auditor certification or training program administration
- Technical product testing or process validation
- QMSR-specific audit checklist generation (use quality-manager-qms-iso13485 for QMSR gap analysis)

---

## Integration Points

| Skill | Integration |
|-------|------------|
| [quality-manager-qms-iso13485](../quality-manager-qms-iso13485/) | Provides the QMS process framework that the audit program evaluates; audit results feed into management review inputs |
| [capa-officer](../capa-officer/) | Major and Minor audit findings trigger CAPA initiation; CAPA effectiveness verification closes the audit finding loop |
| [quality-documentation-manager](../quality-documentation-manager/) | Document control audit coverage (Clause 4.2) validates document numbering, approval workflows, and Part 11 compliance |
| [quality-manager-qmr](../quality-manager-qmr/) | Audit program results are a required management review input (Clause 5.6.2); QMR oversees audit program effectiveness |
| [risk-management-specialist](../risk-management-specialist/) | Risk management process audit (Clause 7.1) verifies ISO 14971 implementation and risk file completeness |

---

## Tool Reference

### audit_schedule_optimizer.py

| Flag | Required | Description |
|------|----------|-------------|
| `input` or `--processes` | Yes | JSON file with a `processes` list (or `-` for stdin) |
| `--format` | No | `text` (default) or `json`; `--output` and `--json` are legacy aliases |
| `--months` | No | Planning horizon in months (default 12) |
| `--audits-per-month` | No | Max audits per calendar month (default 4) |
| `--today` | No | Override today, `YYYY-MM-DD` |
