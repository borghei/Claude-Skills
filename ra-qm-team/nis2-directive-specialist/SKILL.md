---
name: nis2-directive-specialist
description: >
  NIS2 Directive (EU 2022/2555) scope check and Article 21 gap assessment. Use when
  deciding whether an organisation is an essential or important entity, when scoring
  answers against the 10 minimum security measures, incident-reporting readiness and
  management accountability, or when planning NIS2 remediation.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: compliance
  domain: cybersecurity-directive
  updated: 2026-03-31
  tags: [nis2, cybersecurity-directive, incident-reporting, supply-chain]
---
# NIS2 Directive Specialist

Tools and guidance for EU Directive 2022/2555 on measures for a high common level of cybersecurity across the Union (NIS2 Directive).

---

## Table of Contents

- [NIS2 Overview](#nis2-overview)
- [Scope and Applicability](#scope-and-applicability)
- [10 Minimum Security Measures](#10-minimum-security-measures-article-21)
- [Incident Reporting Requirements](#incident-reporting-requirements)
- [Management Accountability](#management-accountability-article-20)
- [Supply Chain Security](#supply-chain-security-deep-dive)
- [Penalties](#penalties)
- [NIS2 vs NIS1 Comparison](#nis2-vs-nis1-comparison)
- [Infrastructure Security Checks](#infrastructure-security-checks)
- [Tools](#tools)
- [Reference Guides](#reference-guides)
- [Compliance Assessment Workflow](#compliance-assessment-workflow)
- [NIS2 Implementation Roadmap](#nis2-implementation-roadmap)

---

## NIS2 Overview

The **NIS2 Directive (EU 2022/2555)** is the EU's updated framework for cybersecurity, replacing the original NIS Directive (EU 2016/1148). It entered into force on January 16, 2023, with Member States required to transpose it into national law by **October 17, 2024**.

**Key objectives:**

- Establish a high common level of cybersecurity across the EU
- Harmonize cybersecurity requirements and enforcement
- Expand scope to cover more sectors and entities
- Strengthen incident reporting obligations
- Introduce management accountability for cybersecurity
- Enhance supply chain security requirements

**Legal basis:** Article 114 TFEU (internal market harmonization)

**Relationship to other frameworks:**

| Framework | Relationship |
|-----------|-------------|
| ISO 27001 | NIS2 measures map closely to ISO 27001 controls |
| GDPR | NIS2 complements GDPR for security of processing |
| CER Directive | Critical Entities Resilience — physical security complement |
| DORA | Lex specialis for financial sector entities |
| Cyber Resilience Act | Product security requirements for hardware/software |

---

## Scope and Applicability

### Essential Entities (Annex I — High Criticality Sectors)

| Sector | Sub-sectors |
|--------|------------|
| **Energy** | Electricity (DSOs, TSOs, producers, storage), oil (pipelines, production, refineries, storage), gas (DSOs, TSOs, LNG, storage), hydrogen, district heating/cooling |
| **Transport** | Air (carriers, airports, traffic management), rail (infrastructure managers, operators), water (inland, maritime, port operators), road (traffic management, ITS operators) |
| **Banking** | Credit institutions as defined in Regulation (EU) No 575/2013 |
| **Financial market infrastructure** | Trading venues, central counterparties |
| **Health** | Healthcare providers, EU reference laboratories, entities manufacturing pharmaceutical products, entities manufacturing medical devices considered critical during public health emergencies |
| **Drinking water** | Suppliers and distributors of water intended for human consumption |
| **Waste water** | Entities collecting, disposing, or treating urban waste water, domestic waste water, or industrial waste water |
| **Digital infrastructure** | IXPs, DNS providers, TLD registries, cloud computing providers, data center operators, CDN providers, trust service providers, public electronic communications networks, publicly available electronic communications services |
| **ICT service management (B2B)** | Managed service providers, managed security service providers |
| **Public administration** | Central government entities, regional government entities at NUTS level 1 and 2 |
| **Space** | Operators of ground-based infrastructure supporting space-based services |

### Important Entities (Annex II — Other Critical Sectors)

| Sector | Sub-sectors |
|--------|------------|
| **Postal and courier services** | Providers of postal services including courier services |
| **Waste management** | Entities carrying out waste management (excluding those for whom waste management is not their principal economic activity) |
| **Chemicals** | Entities manufacturing, producing, or distributing chemical substances and mixtures |
| **Food** | Food businesses engaged in wholesale distribution, industrial production, and processing |
| **Manufacturing** | Medical devices and in vitro diagnostics, computer/electronic/optical products, electrical equipment, machinery and equipment, motor vehicles/trailers, other transport equipment |
| **Digital providers** | Online marketplaces, online search engines, social networking services platforms |
| **Research** | Research organizations |

### Size Thresholds

Size classes follow Commission Recommendation 2003/361/EC: the staff ceiling AND either the turnover or the balance-sheet ceiling must hold for a class.

| Category | Staff | Annual turnover | Annual balance sheet |
|----------|-------|-----------------|----------------------|
| Small | < 50 | <= EUR 10M | <= EUR 10M |
| **Medium** (in scope in listed sectors) | < 250 | <= EUR 50M | <= EUR 43M |
| **Large** | >= 250 | > EUR 50M | > EUR 43M |

An enterprise that exceeds the staff ceiling is in the next class up regardless of turnover. If you do not give `--balance-sheet`, the analyzer judges size on staff and turnover only and says so in its output.

**Automatic inclusion regardless of size:**

- Trust service providers
- TLD name registries
- DNS service providers
- Public electronic communications networks/services
- Public administration entities
- Sole provider of a service in a Member State
- Entity whose disruption could have significant impact on public safety, security, or health
- Entity whose disruption could induce systemic risk (especially cross-border)

**Exclusions:**

- Micro and small enterprises (generally excluded unless specifically designated)
- National security, public security, defense, law enforcement
- Judiciary, parliaments, central banks

---

## 10 Minimum Security Measures (Article 21)

All essential and important entities must implement appropriate and proportionate technical, operational, and organizational measures to manage cybersecurity risks. These measures must be based on an **all-hazards approach** and cover at minimum:

### 1. Risk Analysis and Information System Security Policies

Establish and maintain comprehensive risk analysis processes and information security policies covering all information systems.

**Requirements:**
- Formal risk assessment methodology
- Asset inventory and classification
- Security policy framework (approved by management body)
- Regular policy review cycles (at least annually)
- Risk appetite and tolerance definitions
- Documented risk treatment plans

### 2. Incident Handling

Implement procedures for detecting, managing, and responding to cybersecurity incidents.

**Requirements:**
- Incident detection capabilities
- Incident classification and triage procedures
- Incident response plans and playbooks
- Incident escalation procedures
- Post-incident review process
- Integration with CSIRT reporting (see Incident Reporting section)

### 3. Business Continuity and Crisis Management

Ensure service continuity during and after cybersecurity incidents.

**Requirements:**
- Business impact analysis (BIA)
- Business continuity plans (BCP)
- Disaster recovery plans (DRP)
- Backup management policies
- Crisis management procedures
- Regular testing of continuity plans (at least annually)
- Recovery time objectives (RTO) and recovery point objectives (RPO)

### 4. Supply Chain Security

Address security risks in relationships with direct suppliers and service providers.

**Requirements:**
- Supplier risk assessment process
- Security requirements in contracts with suppliers
- Monitoring of supplier security posture
- Supplier incident notification requirements
- Assessment of aggregate supply chain risks
- Product/service quality and cybersecurity practices of suppliers

### 5. Security in Network and Information Systems Acquisition, Development, and Maintenance

Integrate security throughout the system lifecycle.

**Requirements:**
- Secure development lifecycle (SDLC) practices
- Vulnerability management procedures
- Security testing (SAST, DAST, penetration testing)
- Patch management processes
- Change management with security review
- Secure configuration management

### 6. Policies and Procedures for Assessing Effectiveness

Evaluate whether cybersecurity risk management measures are effective.

**Requirements:**
- Security metrics and KPIs
- Regular security assessments and audits
- Penetration testing program
- Vulnerability scanning
- Compliance monitoring
- Continuous improvement processes

### 7. Basic Cyber Hygiene Practices and Cybersecurity Training

Ensure all personnel have adequate cybersecurity awareness and skills.

**Requirements:**
- Cybersecurity awareness training for all staff
- Role-based security training for technical staff
- Management body cybersecurity training (mandatory under Article 20)
- Phishing simulation exercises
- Security awareness campaigns
- Training records and effectiveness measurement

### 8. Policies and Procedures Regarding Use of Cryptography and Encryption

Protect data confidentiality and integrity through cryptographic controls.

**Requirements:**
- Cryptography policy
- Encryption standards for data at rest and in transit
- Key management procedures
- Certificate management
- Cryptographic algorithm selection guidance
- Regular review of cryptographic implementations

### 9. Human Resources Security, Access Control Policies, and Asset Management

Manage people, access, and assets securely.

**Requirements:**
- Pre-employment screening and security checks
- Security responsibilities in employment contracts
- Departure procedures (access revocation)
- Role-based access control (RBAC)
- Privileged access management (PAM)
- Asset inventory and ownership
- Acceptable use policies

### 10. Multi-Factor Authentication, Secured Communications, and Emergency Communications

Deploy strong authentication and secure communication channels.

**Requirements:**
- MFA for all remote access and privileged accounts
- MFA for access to critical systems
- Continuous authentication where appropriate
- Encrypted communications (TLS 1.2+ minimum)
- Secure emergency communication channels
- Out-of-band communication capabilities
- Secure voice and video communications

---

## Incident Reporting Requirements

NIS2 introduces a **multi-stage incident reporting regime** for significant incidents. An incident is considered significant if it causes or is capable of causing:

- Severe operational disruption or financial loss
- Considerable material or non-material damage to other persons

### Reporting Timeline

| Stage | Deadline | Content |
|-------|----------|---------|
| **Early warning** | Within **24 hours** of becoming aware | Whether the incident is suspected of being caused by unlawful or malicious acts, whether it could have cross-border impact |
| **Incident notification** | Within **72 hours** of becoming aware | Update of early warning, initial assessment of severity and impact, indicators of compromise where applicable |
| **Intermediate report** | Upon CSIRT/authority request | Status update on incident handling and response |
| **Final report** | Within **1 month** of incident notification | Detailed description of the incident and its root cause, mitigation measures applied and ongoing, cross-border impact if applicable |

### Additional Requirements

- Entities must **inform recipients of their services** without undue delay if the significant incident is likely to adversely affect the provision of those services
- Member States may require entities to use specific platforms or templates
- CSIRTs must provide feedback and guidance within 24 hours of receiving early warning
- Active cyber threats must be reported to recipients of services along with remediation measures

---

## Management Accountability (Article 20)

NIS2 introduces **personal accountability for management bodies** — a significant departure from NIS1.

**Key requirements:**

1. **Approval and oversight**: Management bodies must approve cybersecurity risk management measures and oversee their implementation
2. **Liability**: Management bodies can be held liable for infringements of Article 21
3. **Training**: Members of management bodies must undergo cybersecurity training and encourage similar training for employees
4. **Sufficient knowledge**: Management bodies must have sufficient knowledge and skills to assess cybersecurity risks and management practices

**Consequences of non-compliance:**

- Member States may impose a **temporary prohibition** on natural persons holding management responsibilities at CEO or legal representative level in essential entities
- Administrative fines and other enforcement measures
- Personal liability for management body members who fail to comply

---

## Penalties

### Administrative Fines

| Entity Type | Maximum Fine |
|------------|-------------|
| **Essential entities** | **€10,000,000** or **2% of total worldwide annual turnover**, whichever is higher |
| **Important entities** | **€7,000,000** or **1.4% of total worldwide annual turnover**, whichever is higher |

### Other Enforcement Measures

**For essential entities (Article 32):**
- Binding instructions
- Orders to implement security audit recommendations
- Orders to bring measures into compliance
- Temporary suspension of certifications or authorizations
- Temporary prohibition of management responsibilities for responsible natural persons

**For important entities (Article 33):**
- Binding instructions
- Orders to implement security audit recommendations
- Orders to bring measures into compliance
- Administrative fines

### Supervisory Regime Differences

| Aspect | Essential Entities | Important Entities |
|--------|-------------------|-------------------|
| **Supervision** | Ex-ante (proactive) | Ex-post (reactive/complaint-based) |
| **Audits** | Regular security audits | Audits when justified |
| **On-site inspections** | Yes | Upon reasonable request |
| **Management bans** | Yes (temporary) | No |

---

## NIS2 vs NIS1 Comparison

| Aspect | NIS1 (2016/1148) | NIS2 (2022/2555) |
|--------|-------------------|-------------------|
| **Scope** | Operators of essential services and digital service providers in a narrower set of sectors | 18 sectors (Annex I and II) plus size-cap rule; entity counts vary by Member State transposition |
| **Entity classification** | OES and DSP | Essential and Important |
| **Security measures** | General requirements | 10 specific minimum measures |
| **Incident reporting** | No specific timeline | 24h / 72h / 1 month staged |
| **Management accountability** | Not specified | Mandatory training, personal liability |
| **Supply chain** | Not addressed | Explicit requirements |
| **Penalties** | Set by Member States | Harmonized: €10M/2% or €7M/1.4% |
| **Supervision** | Varied | Harmonized ex-ante/ex-post |
| **Peer review** | Limited | Enhanced peer review mechanism |
| **Vulnerability disclosure** | Not addressed | Coordinated vulnerability disclosure |
| **Size threshold** | Member State designation | Clear size-cap rules |
| **Enforcement** | Weak, inconsistent | Strong, harmonized |

---

## Tools

Run from the skill folder. Both tools read your input, never canned data.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Scope analyzer: outside NIS2 scope on the facts given. Compliance checker: every assessed control is `yes` or `not_applicable`. |
| 1 | Scope analyzer: in scope, obligations apply. Compliance checker: gaps or unanswered controls found. |
| 2 | Unusable input: unreadable or non-JSON file, unknown sector/sub-sector, missing or negative numbers, assessment with no valid answers, bad `--measures`. One-line message on stderr, never a traceback. |

`--format text|json` on both (`--json` is a legacy alias). `--output FILE` writes the report there.

### Scope analyzer: `scripts/nis2_scope_analyzer.py`

```bash
python3 scripts/nis2_scope_analyzer.py --config assets/org_in_scope.json
python3 scripts/nis2_scope_analyzer.py --sector digital_infrastructure --sub-sector cloud_computing \
  --employees 200 --turnover 50 --balance-sheet 40 --checklist
python3 scripts/nis2_scope_analyzer.py --list-sectors
```

Real output (excerpt, `assets/org_in_scope.json`):

```
  Sector:       energy
  Sub-sector:   electricity
  Employees:    520
  Size category:     large (staff + turnover + balance sheet (Recommendation 2003/361/EC))
  In NIS2 scope: YES
  Inclusion reasons:
    - Size threshold met: large enterprise
    - Significant impact on public safety, security, or health
...
FIX: in scope as ESSENTIAL entity - 10 obligations apply (see above)
```

Config keys: `sector`, `sub_sector`, `employees`, `turnover_millions_eur`, optional `balance_sheet_millions_eur`, `sole_provider`, `significant_impact`, `systemic_risk`. Add `--checklist` for the compliance checklist (always present under JSON).

### Compliance checker: `scripts/nis2_compliance_checker.py`

```bash
python3 scripts/nis2_compliance_checker.py --template > assessment.json   # fill in every response
python3 scripts/nis2_compliance_checker.py assessment.json
python3 scripts/nis2_compliance_checker.py assessment.json --measures 1 2 4 --format json
```

Each control takes `yes`, `partial`, `no` or `not_applicable`. Anything else (the template placeholder, a typo, a missing control) is reported as **unanswered** and excluded from the score; it is never counted as 0 or as compliant. The overall score is shown only when at least 90% of controls are answered (heuristic threshold); otherwise it is withheld and says why. Score bands (`strong`, `adequate`, ...) are an internal heuristic, not a regulatory grade. Weights are the skill's own prioritisation, not set by the Directive.

Real output (excerpt, `assets/flawed_assessment.json`):

```
Read: 64 controls: 63 answered, 0 not_applicable, 1 unanswered/invalid
  Overall score: 74.1/100 (adequate)
  [!!!] M1.1: Is there a formal risk assessment methodology documented and approved?
        Your answer: 'no' (non_compliant); notes: Risk register exists in a spreadsheet, no methodology
        Fix: Establish a documented risk assessment methodology covering identification, ...
NEXT ACTIONS
  1. M1.1: Establish a documented risk assessment methodology ...
FIX 22 gaps (1 unanswered)
```

Samples in `assets/`: `sample_assessment.json` (exit 0), `flawed_assessment.json` (exit 1), `malformed_assessment.json` (exit 2); `org_out_of_scope.json` (0), `org_in_scope.json` (1), `malformed_org.json` (2). Contract: `assets/contract.json`.

---

## Reference Guides

### [Extended guidance](references/nis2-extended-guidance.md)

Supply chain deep-dive, infrastructure security checks, 12-month implementation roadmap and resource estimates.

### [NIS2 Requirements Guide](references/nis2-requirements-guide.md)

Complete coverage of all 10 minimum security measures with implementation guidance, incident reporting procedures, management accountability requirements, supply chain security framework, and ISO 27001 control mapping.

### [NIS2 Implementation Playbook](references/nis2-implementation-playbook.md)

12-month implementation roadmap with resource requirements, policy templates, technical controls checklist, training requirements, and cost estimation framework.

---

## Clarify First

Before running the assessment, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Entity scope:** sector (Annex I vs Annex II), size thresholds, and any automatic-inclusion criteria (determines Essential vs Important classification and the obligation set).
- **Task:** scope determination, 10-measure compliance check, or supply-chain assessment (selects the tool and workflow).
- **Member State:** which national transposition applies (the tools assess the directive baseline, not country-specific law).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Compliance Assessment Workflow

### Phase 1: Scope Determination

```
1. Identify sector and sub-sector classification
   → Use NIS2 Scope Analyzer tool
2. Determine entity size (employees, turnover, balance sheet)
3. Check for automatic inclusion criteria
4. Classify as Essential or Important entity
5. Identify applicable Member State transposition requirements
```

### Phase 2: Gap Assessment

```
1. Document current security posture
2. Map existing controls to NIS2 10 minimum measures
   → Use NIS2 Compliance Checker tool
3. Assess incident reporting readiness
4. Evaluate supply chain security maturity
5. Review management accountability compliance
6. Generate gap analysis report
```

### Phase 3: Remediation Planning

```
1. Prioritize gaps by risk and regulatory impact
2. Develop remediation roadmap (see Implementation Playbook)
3. Allocate budget and resources
4. Define project milestones and ownership
5. Establish governance structure
```

### Phase 4: Implementation

```
1. Implement technical controls
2. Develop and approve policies
3. Deploy monitoring and detection capabilities
4. Establish incident reporting procedures
5. Conduct supply chain security assessments
6. Train management body and staff
```

### Phase 5: Continuous Compliance

```
1. Regular compliance assessments (set a cadence your risk assessment justifies; the Directive does not fix one)
2. Annual management body training refresh
3. Incident response exercises (biannual)
4. Supply chain security reviews (annual)
5. Policy review and update cycles
6. Audit preparation and execution
```

---

## Troubleshooting

| Problem | Likely Cause | Resolution |
|---------|-------------|------------|
| Scope Analyzer returns "out of scope" for an entity that should be in scope | Automatic inclusion criteria not triggered; size thresholds not met | Check for automatic inclusion flags (DNS providers, TLD registries, sole provider). Verify `--turnover` and `--employees` values. Use `--checklist` flag to review all criteria. |
| Overall score is withheld | Fewer than 90% of controls answered | Run `--template` to regenerate a fresh assessment template. Every control needs `yes`, `partial`, `no` or `not_applicable`; others are reported as unanswered. |
| Gap report does not cover all 10 measures | `--measures` flag is filtering output | Remove the `--measures` flag to assess all 10 Article 21 measures. Verify the config JSON includes all measure sections. |
| Entity classified as "Important" instead of "Essential" | Sector falls under Annex II rather than Annex I | Review sector/sub-sector classification. Annex I sectors produce Essential entities; Annex II sectors produce Important entities. Size also matters. |
| National transposition requirements unclear | Member State transposition differs by country | Check the Member State's national law and its competent authority; the tools assess against the Directive baseline only. |
| Incident reporting readiness shows `n/a` | No `incident_reporting` answers supplied | Answer IR.1-IR.5 in the assessment JSON. |

---

## Success Criteria

- All in-scope entities correctly classified as Essential or Important with documented rationale for the classification decision
- Every one of the 10 minimum measures is assessed, and each gap has an owner and a date (score targets are an internal choice, not set by the Directive)
- Incident reporting procedures tested and validated against the 24h/72h/1-month staged timeline, with documented CSIRT contact and reporting templates
- Management body members have completed mandatory cybersecurity training with documented attendance and knowledge assessment records
- Supply chain security program covers 100% of Tier 1 (critical) suppliers with quality agreements, right-to-audit clauses, and incident notification requirements in contracts
- Gap analysis produces a prioritized remediation roadmap with assigned owners, budgets, and milestone dates for every identified gap
- Reassessments on a documented cadence show the gap count trending down, reported to management

---

## Scope & Limitations

**In Scope:**
- NIS2 Directive (EU 2022/2555) compliance assessment and gap analysis
- Entity classification (Essential vs Important) per Annex I and Annex II
- All 10 Article 21 minimum security measures assessment
- Incident reporting readiness evaluation against the multi-stage reporting regime
- Supply chain security framework assessment (Tier 1/2/3 suppliers)
- Management accountability verification per Article 20
- Cross-framework mapping to ISO 27001 controls

**Out of Scope:**
- National transposition specifics (varies by Member State; the tools assess against the directive baseline, not country-specific implementing legislation)
- Technical penetration testing or vulnerability scanning (use infrastructure-compliance-auditor for technical checks)
- CER Directive (EU 2022/2557) physical resilience requirements (complementary but separate regulation)
- DORA (EU 2022/2554) requirements for financial sector entities (use dora-compliance-expert for lex specialis)
- Legal advice on penalty exposure or liability (consult qualified legal counsel)
- Real-time infrastructure monitoring or SIEM deployment

---

## Integration Points

| Skill | Integration |
|-------|------------|
| [information-security-manager-iso27001](../information-security-manager-iso27001/) | NIS2 measures map closely to ISO 27001 Annex A controls; use ISO 27001 ISMS as the implementation backbone for NIS2 compliance |
| [infrastructure-compliance-auditor](../infrastructure-compliance-auditor/) | Validate technical controls (DNS, TLS, MFA, encryption, monitoring) that satisfy NIS2 Article 21 requirements |
| [dora-compliance-expert](../dora-compliance-expert/) | DORA is lex specialis for financial sector entities; coordinate NIS2 and DORA assessments to avoid duplication |
| [nist-csf-specialist](../nist-csf-specialist/) | NIST CSF 2.0 functions map to NIS2 measures; use CSF maturity assessor to benchmark cybersecurity posture |
| [soc2-compliance-expert](../soc2-compliance-expert/) | SOC 2 Trust Services Criteria overlap significantly with NIS2 measures; leverage existing SOC 2 evidence |
| [isms-audit-expert](../isms-audit-expert/) | ISO 27001 audit evidence directly supports NIS2 compliance demonstrations |

---

## Tool Reference

| Tool | Input | Flags |
|------|-------|-------|
| `nis2_scope_analyzer.py` | `--sector`, `--sub-sector`, `--employees`, `--turnover` (or `--config FILE`) | `--balance-sheet`, `--sole-provider`, `--significant-impact`, `--systemic-risk`, `--checklist`, `--list-sectors`, `--format text\|json`, `--output` |
| `nis2_compliance_checker.py` | assessment JSON (positional or `--config`) | `--template`, `--measures N...`, `--format text\|json`, `--output` |

---

*Last Updated: March 2026*
*Directive Reference: EU 2022/2555*
*Applicable From: October 17, 2024 (Member State transposition deadline)*
