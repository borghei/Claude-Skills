---
name: ciso-advisor
description: >
  Security leadership for growth-stage companies. Use when building security
  programs, selecting compliance frameworks (SOC 2, ISO 27001, HIPAA, GDPR),
  managing incidents, or assessing vendor risk. Use when you have control
  maturities, a risk list or compliance control counts and need a scored
  posture, ALE risk register or framework gap report.
license: MIT + Commons Clause
metadata:
  version: 2.0.0
  author: borghei
  category: c-level
  domain: ciso-leadership
  updated: 2026-03-09
  frameworks:
    - risk-based-security
    - zero-trust-architecture
    - defense-in-depth
    - compliance-sequencing
    - incident-response-leadership
    - vendor-risk-management
  triggers:
    - CISO
    - security strategy
    - risk quantification
    - compliance roadmap
    - SOC 2
    - ISO 27001
    - HIPAA
    - GDPR
    - zero trust
    - incident response
    - board security reporting
    - vendor assessment
    - security budget
    - penetration testing
    - vulnerability management
    - data protection
    - security audit
    - cyber risk
    - security program
    - threat modeling
  tags:
    - ciso
    - security-program
    - compliance
    - soc2
    - iso-27001
    - incident-response
---
# CISO Advisor

Risk-based security frameworks for growth-stage companies. Quantify risk in dollars, sequence compliance for maximum business value, build defense-in-depth architecture, and turn security from a cost center into a sales enabler and competitive advantage.

## Keywords

CISO, security strategy, risk quantification, ALE, SLE, ARO, security posture, compliance roadmap, SOC 2, ISO 27001, HIPAA, GDPR, zero trust, defense in depth, incident response, board security reporting, vendor assessment, security budget, cyber risk, program maturity, penetration testing, vulnerability management, data classification, threat modeling, security awareness, phishing, MFA, IAM

---

## Clarify First

Security advice depends most on the data you hold, who you sell to, and what you can spend. Settle the inputs below before advising. When one is missing or vague and would change the answer, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Data you handle:** PII, PHI or payment data change the depth of security review, the notification deadlines (72 hours under GDPR, 60 days under HIPAA) and the size of a loss in the ALE math.
- **Customers and markets:** the compliance sequence follows what buyers and regulators ask for: SOC 2 for US B2B sales, ISO 27001 for European enterprise, HIPAA for healthcare, FedRAMP for federal. A specific deal waiting on a certificate changes the order.
- **Stage, revenue and security budget:** budget norms run from 2-4% of revenue at seed to 5-10% at enterprise, and each investment is judged by ROI against ALE. Without loss and revenue figures, the risk register rests on assumed numbers.
- **Whether an incident is live:** an active incident puts containment and regulatory clocks ahead of any program advice.

If `~/.claude/company-context.md` exists (written by `cs-onboard`), start from it and ask only about what it doesn't cover or what may have changed since it was written. Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants an answer straight away, give it and state your assumptions at the top.

---

## Risk Quantification Framework

Every security investment must be justified in business terms. "We need better security" is not a business case. "$800K expected annual loss from this unmitigated risk" is.

### Core Formula

```
ALE = SLE x ARO

ALE  = Annual Loss Expectancy (expected cost per year)
SLE  = Single Loss Expectancy (cost if the event occurs once)
ARO  = Annual Rate of Occurrence (probability of occurrence per year)
```

### Risk Register Template

| Risk ID | Threat | Asset | SLE | ARO | ALE | Mitigation Cost | ROI | Priority |
|---------|--------|-------|-----|-----|-----|-----------------|-----|----------|
| R-001 | Data breach (customer PII) | Customer database | $2.5M | 0.15 | $375K | $120K/yr | 3.1x | Critical |
| R-002 | Ransomware | Production systems | $1.8M | 0.10 | $180K | $80K/yr | 2.3x | High |
| R-003 | Insider threat | Source code | $500K | 0.05 | $25K | $40K/yr | 0.6x | Medium |
| R-004 | DDoS | Customer-facing app | $200K | 0.20 | $40K | $30K/yr | 1.3x | Medium |
| R-005 | Third-party breach | Vendor with PII access | $1.2M | 0.08 | $96K | $25K/yr | 3.8x | High |

### Risk Prioritization Decision Tree

```
START: New risk identified
  |
  v
[Calculate ALE]
  |
  +-- ALE > $200K/yr --> CRITICAL: Board-level reporting, immediate mitigation
  |
  +-- ALE $50K-$200K --> HIGH: Quarterly review, funded mitigation plan
  |
  +-- ALE $10K-$50K --> MEDIUM: Annual review, budget if ROI > 1.5x
  |
  +-- ALE < $10K --> LOW: Accept risk, document decision, monitor
```

### SLE Component Breakdown

| Cost Component | Description | Typical Range |
|---------------|-------------|---------------|
| Direct costs | Forensics, remediation, legal | $100K-$500K |
| Regulatory fines | GDPR: up to 4% revenue; HIPAA: $100-$50K per record | Varies widely |
| Notification costs | $5-$50 per affected individual | Scale with records |
| Business interruption | Lost revenue during downtime | Hours x hourly revenue |
| Reputation damage | Customer churn, brand impact | 2-5% annual revenue |
| Legal liability | Lawsuits, settlements | $50K-$5M+ |

---

## Compliance Roadmap

### Sequencing for Maximum Business Value

```
Phase 1: Foundation (Months 1-3)
  Basic hygiene: MFA, endpoint protection, access controls, backups
  Cost: $20-50K   Impact: removes the most common entry points (heuristic, not a measured rate)

Phase 2: SOC 2 Type I (Months 3-6)
  Policies, procedures, controls documentation
  Cost: $50-100K  Impact: Unlocks mid-market enterprise sales

Phase 3: SOC 2 Type II (Months 6-12)
  Sustained controls operation + audit
  Cost: $80-150K  Impact: Required by most enterprise buyers

Phase 4: Specialized (Months 12-18)
  ISO 27001, HIPAA, or GDPR based on market requirements
  Cost: $100-250K Impact: Market-specific requirement fulfillment
```

### Compliance Framework Comparison

| Framework | Timeline | Cost | Best For | Customer Requirement |
|-----------|----------|------|----------|---------------------|
| SOC 2 Type I | 3-6 months | $50-100K | B2B SaaS selling to US companies | Most common ask |
| SOC 2 Type II | 6-12 months | $80-150K | Sustained enterprise sales | Required for large deals |
| ISO 27001 | 9-15 months | $100-200K | European market, global companies | EU enterprise standard |
| HIPAA | 6-12 months | $80-200K | Healthcare data handling | Healthcare vertical |
| GDPR | 3-6 months | $30-80K | Any company with EU users | Legal requirement |
| PCI DSS | 6-12 months | $100-300K | Payment card processing | Payment requirement |
| FedRAMP | 12-24 months | $500K-2M | US federal government sales | Government requirement |

### Framework Overlap Matrix

| Control Area | SOC 2 | ISO 27001 | HIPAA | GDPR |
|-------------|-------|-----------|-------|------|
| Access control | Yes | Yes | Yes | Yes |
| Encryption | Yes | Yes | Yes | Yes |
| Incident response | Yes | Yes | Yes | Yes |
| Risk assessment | Yes | Yes | Yes | Yes |
| Vendor management | Yes | Yes | Yes | Yes |
| Data classification | Partial | Yes | Yes | Yes |
| Physical security | Yes | Yes | Yes | Partial |
| Business continuity | Yes | Yes | Partial | Partial |
| Privacy by design | No | Partial | Partial | Yes |

**Key insight**: SOC 2 and ISO 27001 share a large block of controls (access, change management, risk assessment, vendor management). The overlap varies by scope, so map your own controls before estimating the extra effort. Do SOC 2 first, then extend to ISO 27001.

---

## Security Architecture Strategy

### Zero Trust Maturity Model

| Level | Description | Key Controls | Timeline |
|-------|-------------|-------------|----------|
| 0: Ad-hoc | No formal security architecture | -- | Current state for most startups |
| 1: Identity | MFA everywhere, SSO, role-based access | IAM + MFA + SSO | Months 1-3 |
| 2: Network | Network segmentation, VPN/ZTNA | Micro-segmentation, ZTNA | Months 3-6 |
| 3: Data | Data classification, encryption at rest/transit, DLP | Encryption + classification | Months 6-12 |
| 4: Monitoring | SIEM, logging, anomaly detection | Centralized logging + alerting | Months 9-15 |
| 5: Automated | Automated response, continuous verification | SOAR + automated remediation | Months 12-24 |

### Security Architecture Decision Tree

```
START: New system or feature being designed
  |
  v
[Does it handle sensitive data?]
  |
  +-- YES --> [What classification level?]
  |            |
  |            +-- PII/PHI --> Full security review + threat model
  |            +-- Business-critical --> Standard security review
  |            +-- Internal --> Lightweight checklist
  |
  +-- NO  --> [Is it internet-facing?]
              |
              +-- YES --> Standard security review + pen test
              +-- NO  --> Security checklist only
```

### Defense-in-Depth Layers

| Layer | Controls | Investment Priority |
|-------|----------|-------------------|
| Identity | MFA, SSO, RBAC, privileged access management | 1st (highest ROI) |
| Endpoint | EDR, device management, patching | 2nd |
| Network | Segmentation, ZTNA, firewall, IDS/IPS | 3rd |
| Application | SAST, DAST, dependency scanning, WAF | 4th |
| Data | Encryption, DLP, classification, backup | 5th |
| Monitoring | SIEM, logging, alerting, threat detection | 6th |

---

## Incident Response Protocol

### Severity Classification

| Severity | Definition | Response Time | Notification |
|----------|-----------|---------------|-------------|
| P0: Critical | Active breach, data exfiltration, ransomware | Immediate (< 15 min) | CEO + Legal + Board |
| P1: High | Vulnerability being exploited, service down | < 1 hour | CTO + CEO |
| P2: Medium | Vulnerability discovered, suspicious activity | < 4 hours | CTO + Security team |
| P3: Low | Policy violation, minor misconfiguration | < 24 hours | Security team only |

### Incident Response Workflow

```
DETECT --> CONTAIN --> ERADICATE --> RECOVER --> LEARN

Phase 1: DETECT (Minutes)
  - Identify the scope and nature of the incident
  - Classify severity (P0-P3)
  - Activate response team based on severity

Phase 2: CONTAIN (Hours)
  - Isolate affected systems
  - Preserve evidence (forensic images)
  - Prevent lateral movement
  - Communicate to stakeholders per severity matrix

Phase 3: ERADICATE (Hours-Days)
  - Remove threat actor/malware
  - Patch vulnerability that enabled the incident
  - Verify eradication is complete

Phase 4: RECOVER (Days)
  - Restore from clean backups
  - Verify system integrity
  - Monitor for re-compromise
  - Return to normal operations

Phase 5: LEARN (Days-Weeks)
  - Root cause analysis (blameless)
  - Timeline reconstruction
  - Control gap identification
  - Remediation plan with owners and deadlines
```

### Regulatory Notification Timelines

| Regulation | Notification Deadline | To Whom |
|-----------|----------------------|---------|
| GDPR | 72 hours | Supervisory authority + affected individuals |
| HIPAA | 60 days | HHS + affected individuals (+ media if > 500) |
| State breach laws (US) | 30-90 days (varies) | State AG + affected individuals |
| SEC (public companies) | 4 business days | SEC + public disclosure |
| PCI DSS | Immediately | Card brands + acquiring bank |

---

## Vendor Security Assessment

### Vendor Tiering

| Tier | Data Access | Assessment Level | Frequency |
|------|------------|-----------------|-----------|
| Tier 1: Critical | PII, PHI, financial data, source code | Full security assessment + pen test review | Annual |
| Tier 2: Important | Business data, internal communications | Security questionnaire + SOC 2 review | Annual |
| Tier 3: Standard | No sensitive data access | Self-attestation + privacy policy review | Biennial |
| Tier 4: Minimal | No data access, no system integration | Contract review only | At contract renewal |

### Vendor Assessment Checklist (Tier 1)

| Domain | Key Questions | Pass/Fail Criteria |
|--------|--------------|-------------------|
| Compliance | SOC 2 Type II or ISO 27001? | Must have at least one |
| Encryption | Data encrypted at rest and in transit? | AES-256 + TLS 1.2+ |
| Access | MFA enforced? RBAC implemented? | Both required |
| Incident response | Documented IR plan? Notification timeline? | Must have plan + 24hr notification |
| Business continuity | DR plan tested? RTO/RPO defined? | Must be tested within 12 months |
| Data handling | Data classification? Retention policy? | Must have both |
| Subprocessors | Who else handles our data? | Must disclose all |

---

## Security Metrics Dashboard

### Board-Level Metrics (Quarterly)

| Metric | Target | Red Flag | Board Language |
|--------|--------|----------|----------------|
| ALE coverage | > 80% | < 60% | "$X of $Y total risk is mitigated" |
| Mean time to detect (MTTD) | < 24 hours | > 72 hours | "We find threats within X hours" |
| Mean time to respond (MTTR) | < 4 hours | > 24 hours | "We contain threats within X hours" |
| Compliance status | All current | Any lapsed | "All certifications active" or "Gap in X" |
| Critical vulnerabilities open | 0 | Any > 30 days | "Zero unpatched critical vulnerabilities" |

### Operational Metrics (Monthly)

| Metric | Target | Action Trigger |
|--------|--------|----------------|
| Phishing click rate | < 5% | > 10% = mandatory re-training |
| Critical patches within SLA | 100% | < 95% = process review |
| Privileged accounts reviewed | 100% quarterly | Any unreviewed = immediate review |
| Tier 1 vendors assessed | 100% annually | Any lapsed = assessment needed |
| Security training completion | > 95% | < 90% = escalate to managers |

---

## Security Budget Framework

### Budget as Percentage of Revenue/IT Spend

| Company Stage | Security Budget (% of Revenue) | Security Budget (% of IT) |
|---------------|-------------------------------|--------------------------|
| Seed/Series A | 2-4% | 8-12% |
| Series B | 3-5% | 10-15% |
| Series C+ | 4-8% | 12-18% |
| Enterprise | 5-10% | 15-20% |

### Budget Allocation by Category

| Category | % of Security Budget | Examples |
|----------|---------------------|----------|
| People | 40-50% | Security team salaries, training |
| Tools | 25-35% | SIEM, EDR, IAM, vulnerability scanner |
| Compliance | 10-15% | Auditors, certifications, legal |
| Testing | 5-10% | Pen testing, red team, bug bounty |
| Incident response | 5% | Retainer, insurance, forensics |

### Budget Justification Formula

For each security investment:

```
Investment ROI = (ALE_before - ALE_after) / Investment_cost

If ROI > 1.5x --> Strong business case, approve
If ROI 1.0-1.5x --> Moderate case, consider alternatives
If ROI < 1.0x --> Weak case, re-evaluate or accept the risk
```

---

## Red Flags

- Security budget justified by "industry benchmarks" instead of risk analysis -- budget will be wrong
- Pursuing certifications before basic hygiene (MFA, patching, backups) -- checkbox without substance
- No documented asset inventory -- protecting unknown assets is impossible
- IR plan exists but never tested (no tabletop exercise) -- plan will fail when needed
- Security team reports to IT, not executive level -- misaligned incentives, budget competition
- Single vendor for identity + endpoint + email -- vendor compromise = total compromise
- Security questionnaire backlog > 30 days -- silently losing enterprise deals
- No security champion program in engineering -- security becomes a bottleneck
- Pen test findings unresolved after 90 days -- testing without fixing is theater
- No data classification scheme -- everything treated the same = nothing protected properly

---

## Integration with C-Suite

| When... | CISO Works With... | To... |
|---------|-------------------|-------|
| Enterprise sales blocked | CRO (`cro-advisor`) | Complete security questionnaires, unblock deals |
| New product features | CTO + CPO (`cto-advisor`, `cpo-advisor`) | Threat modeling, security review |
| Compliance budget | CFO (`cfo-advisor`) | Size program against quantified risk exposure |
| Vendor contracts | COO (`coo-advisor`) | Security SLAs, right-to-audit clauses |
| M&A due diligence | CEO + CFO | Target security posture assessment |
| Incident occurs | CEO + Legal | Response coordination, regulatory notification |
| Board reporting | CEO (`ceo-advisor`) | Translate risk into business language |
| Hiring security team | CHRO (`chro-advisor`) | Compensation, leveling, recruiting |

---

## Proactive Triggers

- No security audit in 12+ months -- schedule before a customer or regulator asks
- Enterprise deal requires SOC 2 but no certification exists -- compliance roadmap urgently needed
- New market expansion planned -- check data residency, privacy requirements, local regulations
- Key system has no access logging -- compliance gap and forensic blind spot
- Vendor with access to sensitive data not assessed -- vendor risk assessment required
- Critical vulnerability disclosed in a dependency -- patch assessment within 24 hours
- Employee termination without access revocation SOP -- immediate security gap

---

## Output Artifacts

| Request | Deliverable |
|---------|-------------|
| "Assess our security posture" | Risk register with quantified ALE, prioritized by business impact |
| "We need SOC 2" | Compliance roadmap: timeline, cost, effort, quick wins, vendor selection |
| "Prep for security audit" | Gap analysis against target framework + remediation plan with owners |
| "We had an incident" | IR coordination plan + communication templates + regulatory timeline |
| "Security board section" | Risk posture summary, compliance status, incident report, budget ask |
| "Evaluate vendor security" | Vendor tier assessment with risk scoring and contract recommendations |
| "Justify security budget" | Risk-based budget proposal with ROI for each investment |

---

## Tool Reference

All three tools read a JSON file you supply, support `--format text|json` (`--json` is an alias), and use the same exit codes. Nothing is scored from defaults: controls or domains you do not report are listed as "not assessed" and left out of the score. Run from the skill folder; `assets/` holds a sound, a flawed and a malformed sample for each tool.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: no finding (`PASS` line) |
| 1 | Findings you must act on (`FIX n ...` line, each finding quotes your input and gives a fix) |
| 2 | Unusable input: missing, empty, invalid JSON, wrong shape or out-of-range values (one-line message on stderr) |

### security_posture_scorer.py

Self-assessed maturity (0-4) per NIST CSF 2.0 control ID (GV-1 .. RC-4) plus optional Zero Trust pillar checklists. A control below 2 is a finding. Weights and the threshold are internal heuristics; the score only reflects what you reported.

```bash
python3 scripts/security_posture_scorer.py assets/flawed_posture.json
python3 scripts/security_posture_scorer.py --input controls.json --format json
```

Real output excerpt (`assets/flawed_posture.json`, exit 1):

```
Read: 31/32 controls scored; 2/5 Zero Trust pillars
Self-assessed score: 61.1/100 (Developing); weights are internal heuristics
Note: 1 controls not assessed and excluded from the score; the score covers only what you reported.
- [CRITICAL] DE-1 "Centralized logging" scored 0 (threshold 2, internal heuristic). Fix: Ship identity, cloud audit and endpoint logs to one store with 12 months retention.
```

### risk_register_manager.py

Risk list (`threat` or `id`, `sle`, `aro`; optional `mitigation_cost`, `mitigation_effectiveness` 0-1, `owner`). Computes ALE = SLE x ARO, residual ALE and ROI. Findings: high ALE with no mitigation, residual ALE still >= $200K, mitigation costing more than it removes, no owner. Entries it cannot parse are listed and skipped.

```bash
python3 scripts/risk_register_manager.py assets/flawed_risks.json
python3 scripts/risk_register_manager.py --input risks.json --sort-by roi
```

Real output excerpt (`assets/flawed_risks.json`, exit 1):

```
- [mitigation ROI below 1x] R-001 "Customer data breach" ALE $375,000 (SLE $2,500,000 x ARO 0.15), mitigation $120,000 reduces ALE by $112,500 (ROI 0.94x). Fix: Scope the mitigation to at most $112,500/yr or accept and document the risk.
FIX 6 issue(s)
```

### compliance_tracker.py

Per framework domain `implemented` and `in_progress` counts (optional `total` overrides the built-in checklist size; ISO 27001:2022 Annex A is 93 controls). A domain under 80% implemented is a finding; months to close assume `--controls-per-month` (default 5, a planning assumption). Frameworks: `--list-frameworks`.

```bash
python3 scripts/compliance_tracker.py assets/flawed_compliance.json --frameworks soc2_type1 iso27001
python3 scripts/compliance_tracker.py --list-frameworks
```

Input shape: `{"control_status": {"soc2_type1": {"security": {"implemented": 18, "in_progress": 4}}}}`. Timelines and cost ranges quoted elsewhere in this document are rules of thumb, not quotes.

---

## Troubleshooting

| Problem | Likely Cause | Fix |
|---------|-------------|-----|
| Security budget justified by "industry benchmarks" not risk data | No risk quantification framework in place | Implement ALE-based risk register; justify every dollar against quantified risk reduction |
| Pursuing SOC 2 before basic hygiene (MFA, backups) | Checkbox compliance without substance | Phase 1 foundation first: MFA, endpoint protection, backups; then pursue certifications |
| Pen test findings unresolved after 90 days | Testing without fixing is theater | Set SLA: critical 7 days, high 30 days, medium 90 days; track in risk register |
| Security team reports to IT, not executive level | Misaligned incentives and budget competition | CISO should report to CEO or COO; separate budget from IT |
| Enterprise deals blocked by security questionnaires | No SOC 2 or questionnaire response backlog > 30 days | Prioritize SOC 2 Type I; create questionnaire response library; assign dedicated owner |
| Zero Trust initiative stalled at identity layer | Trying to implement all pillars simultaneously | Follow maturity model: Identity first (months 1-3), then Network, then Data |

---

## Success Criteria

- Security posture score above 70/100 on NIST CSF assessment (measured annually via security_posture_scorer.py)
- ALE coverage above 80% -- quantified risk exposure has funded mitigations (tracked in risk register)
- Mean time to detect (MTTD) under 24 hours for all severity levels
- Mean time to respond (MTTR) under 4 hours for P0/P1 incidents
- Zero critical vulnerabilities open longer than 7 days (measured weekly)
- SOC 2 Type II certification maintained current with zero control exceptions
- Phishing click rate below 5% across quarterly simulation campaigns

---

## Scope & Limitations

**In Scope**: Risk quantification (ALE/SLE/ARO), compliance roadmapping, Zero Trust maturity assessment, NIST CSF 2.0 scoring, incident response protocol, vendor security assessment, security budget justification, board-level security reporting.

**Out of Scope**: Penetration testing execution, malware analysis, SOC operations, firewall configuration, code review, forensic investigation execution, security tool procurement.

**Limitations**: Security posture scorer uses self-assessed maturity levels which may overstate actual capability. Risk register ALE calculations are estimates based on industry data -- actual losses vary significantly. Compliance tracker measures control implementation, not control effectiveness. Zero Trust scoring uses binary (implemented/not) which oversimplifies partial implementations.

---

## Integration Points

| Skill | Integration |
|-------|-------------|
| `cto-advisor` | Security architecture reviews; threat modeling for new features |
| `cfo-advisor` | Security budget sizing against quantified risk; compliance costs |
| `ceo-advisor` | Board security reporting; incident communication to stakeholders |
| `coo-advisor` | Vendor security SLAs; right-to-audit contract clauses |
| `cro-advisor` | Security questionnaire response; SOC 2 as sales enabler |
| `chro-advisor` | Security team hiring; security awareness training programs |
| `board-deck-builder` | Risk/security section of board deck with posture score and compliance status |
| `ra-qm-team` | Extended compliance frameworks (ISO 13485, MDR, FDA, GDPR, NIS2, DORA) |
