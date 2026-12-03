---
name: nist-csf-specialist
description: >
  NIST Cybersecurity Framework 2.0 maturity scoring against a target tier, gap
  analysis, and control mapping between CSF 2.0 and ISO 27001:2022, SOC 2, HIPAA and
  PCI-DSS v4.0. Use when you have a per-category assessment JSON to score, or a list of
  ISO/SOC 2/HIPAA/PCI controls to translate into CSF categories (or the reverse).
license: MIT + Commons Clause
metadata:
  version: 1.1.0
  author: borghei
  category: compliance
  domain: cybersecurity-framework
  updated: 2026-06-15
  tags: [nist-csf, cybersecurity, maturity-assessment, risk-management]
---
# NIST CSF 2.0 Specialist

Implement, assess, and manage cybersecurity programs aligned with the NIST Cybersecurity Framework 2.0 — the definitive standard for organizational cybersecurity risk management. CSF 2.0 (Feb 2024) applies to all organizations and adds GOVERN as a sixth, top-level function alongside IDENTIFY, PROTECT, DETECT, RESPOND, and RECOVER.

## Core Capabilities

- **Maturity assessment** — score all 22 categories across 6 functions on the 1–4 tier scale (Partial → Risk Informed → Repeatable → Adaptive) with evidence-backed gap analysis
- **Profiles & gap analysis** — build current and target profiles, then derive a prioritized, phased remediation roadmap
- **Cross-framework mapping** — map CSF categories to ISO 27001:2022, SOC 2 TSC, HIPAA Security Rule, and PCI-DSS v4.0 to reduce dual-audit burden
- **Program implementation** — 12-month phased roadmap covering governance, core protections, detection/response, and resilience

## When to Use

Use this skill when you hear: "NIST cybersecurity framework", "CSF 2.0", "NIST compliance", "cybersecurity risk management", "NIST controls", "NIST assessment", "cybersecurity maturity", "NIST CSF profile", "cybersecurity governance", "cybersecurity program assessment", "CSF gap analysis", or "cross-framework compliance mapping".

## Clarify First

Before running the assessment, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Target tier:** Partial, Risk Informed, Repeatable, or Adaptive goal (drives the gap analysis and remediation roadmap).
- **Current-state data:** the present maturity scores across the 6 functions / 22 categories (the scoring depends on it).
- **Task:** maturity assessment, profile/gap analysis, or cross-framework mapping (selects the script and any target framework).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

```bash
# Score an assessment against tier 3 (Repeatable); text report with a verdict line
python3 scripts/csf_maturity_assessor.py assets/flawed_assessment.json --target-tier 3

# Same, as a markdown report or JSON
python3 scripts/csf_maturity_assessor.py assets/flawed_assessment.json -t 3 --format markdown --output gap_analysis.md

# Which CSF categories do these ISO 27001 controls cover, and what are their SOC 2 equivalents?
python3 scripts/csf_control_mapper.py assets/sample_controls.txt --source-framework iso27001 --target-framework soc2

# Full unified matrix (all 22 CSF categories x 4 frameworks)
python3 scripts/csf_control_mapper.py --target-framework all --format json
```

Input: an assessment JSON of integer scores 0-4 per category (see `assets/sample_assessment.json`), or control ids
(`--controls A.5.1,A.5.3` or a file, one per line). Categories absent from the assessment are reported as
UNASSESSED and left out of averages; they are never scored as 0.

Real output of the first assessor command above (excerpt):

```
NIST CSF 2.0 maturity: Flawed Corp (target tier 3 Repeatable)
Read: 18 scored categories, 4 not in the input (excluded from averages, not scored as 0)

GOVERN: average 1.17 (Partial), 5 below target
...
[HIGH] PR.DS Data Security: score 1 < tier 3 (rule: gap >=3 CRITICAL, 2 HIGH, 1 MEDIUM). Evidence: "Ad hoc, no written process"
    Fix: Encrypt all data at rest (AES-256) and in transit (TLS 1.2+)
...
FIX 15 gaps below tier 3, 4 categories unassessed
```

Gap severity and the 3-phase roadmap timelines are internal heuristics, not NIST requirements. The control tables
cover the controls listed in this tool only; ids outside them come back as unmatched with a fix.

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Assessor: every scored category meets the target and none is unassessed. Mapper: all listed controls matched (or no list given) |
| 1 | Findings: gaps below target / unassessed categories, or unmatched control ids |
| 2 | Unusable input: missing file, invalid JSON, no `functions`, score outside 0-4, empty control list, bad flag combination. One-line message on stderr |

`--format text|json|markdown` on both tools (`--json` is an alias for json).

## References

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/framework-reference.md](references/framework-reference.md)** — CSF 2.0 overview, the six functions with all categories (key activities, implementation guidance, maturity indicators), profiles, tiers, and the full cross-framework mapping tables (ISO 27001, SOC 2, HIPAA, PCI-DSS). Read when you need framework foundations or mapping detail.
- **[references/assessment-and-roadmap.md](references/assessment-and-roadmap.md)** — per-function assessment checklists, the 5-week maturity-assessment workflow, the 12-month implementation roadmap, validation checkpoints, and success criteria. Read when planning or running an engagement.
- **[references/tools-and-troubleshooting.md](references/tools-and-troubleshooting.md)** — detailed tool capabilities, input JSON format, full usage examples, flag reference tables, and the troubleshooting guide. Read when running the scripts or debugging output.
- **[references/csf-functions-guide.md](references/csf-functions-guide.md)** — complete CSF 2.0 taxonomy: every function, category, subcategory, evidence requirement, and common assessment question. Read for subcategory-level depth during detailed assessment.
- **[references/csf-implementation-playbook.md](references/csf-implementation-playbook.md)** — step-by-step implementation guide with templates, prioritization, and budgeting. Read when standing up or maturing a program.

## Scope & Limitations

**In Scope:**
- NIST CSF 2.0 maturity assessment across all 6 functions and 22 categories
- Current and target profile creation with gap analysis
- Cross-framework control mapping to ISO 27001:2022, SOC 2 TSC, HIPAA Security Rule, and PCI-DSS v4.0
- Implementation roadmap generation with phased milestones
- Tier-based scoring (Partial, Risk Informed, Repeatable, Adaptive)

**Out of Scope:**
- NIST SP 800-53 control-level implementation (CSF is a framework, not a control catalog; use SP 800-53 for prescriptive controls)
- Technical security testing, vulnerability scanning, or penetration testing (use infrastructure-compliance-auditor)
- Sector-specific Community Profiles (the tool provides organizational profiles; community profiles require sector-specific customization)
- Real-time security monitoring or SIEM configuration
- Compliance certification (NIST CSF is voluntary and does not offer formal certification)
- Legal or regulatory advice on specific compliance obligations

## Integration Points

| Skill | Integration |
|-------|------------|
| [soc2-compliance-expert](../soc2-compliance-expert/) | SOC 2 TSC maps directly to CSF functions; use the control mapper to generate a unified control matrix reducing dual-audit burden |
| [information-security-manager-iso27001](../information-security-manager-iso27001/) | ISO 27001 Annex A controls are the implementation backbone for CSF categories; CSF maturity scores inform ISMS continual improvement |
| [infrastructure-compliance-auditor](../infrastructure-compliance-auditor/) | Validates technical controls (access, encryption, monitoring, endpoints) that underpin PROTECT and DETECT function scores |
| [pci-dss-specialist](../pci-dss-specialist/) | PCI-DSS v4.0 requirements map to CSF categories; use cross-framework mapper for payment environments |
| [nis2-directive-specialist](../nis2-directive-specialist/) | NIS2 Article 21 measures align to CSF functions; CSF maturity assessment benchmarks NIS2 compliance posture |
| [dora-compliance-expert](../dora-compliance-expert/) | DORA ICT risk management pillars map to GOVERN and IDENTIFY functions; use CSF as the unifying assessment framework |
