# NIS2 extended guidance

Moved out of SKILL.md to keep it short. Cost and effort figures are planning heuristics, not sourced benchmarks.

## NIS2 Implementation Roadmap

### 12-Month Plan

| Month | Phase | Key Activities |
|-------|-------|---------------|
| 1–2 | **Assessment** | Scope determination, gap analysis, current state documentation |
| 3–4 | **Planning** | Remediation roadmap, budget allocation, governance setup, quick wins |
| 5–6 | **Foundation** | Core policies, risk framework, asset inventory, management training |
| 7–8 | **Implementation** | Technical controls, monitoring deployment, incident response setup |
| 9–10 | **Supply Chain** | Supplier assessments, contractual updates, third-party risk program |
| 11 | **Testing** | Incident response exercises, penetration testing, compliance validation |
| 12 | **Operationalize** | Final audit, continuous monitoring, ongoing compliance program launch |

### Quick Wins (Month 1–3)

1. Enable MFA for all remote access and privileged accounts
2. Document existing security policies
3. Establish incident reporting contact with national CSIRT
4. Begin management body cybersecurity training
5. Create asset inventory of critical systems
6. Review and update backup procedures

### Resource Estimates

| Organization Size | FTE Requirement | Estimated Budget |
|-------------------|----------------|-----------------|
| Medium (50–249) | 1–2 dedicated + project team | €200K–€500K |
| Large (250–999) | 2–4 dedicated + project team | €500K–€1.5M |
| Enterprise (1000+) | 4–8 dedicated + project team | €1.5M–€5M+ |

---

---


## Infrastructure Security Checks

### DNS Security

- **DNSSEC implementation** is effectively mandatory for DNS service providers and TLD registries under NIS2
- Validate DNSSEC chain of trust for all zones
- Implement DNS monitoring and anomaly detection
- Consider DNS-over-HTTPS (DoH) or DNS-over-TLS (DoT) for internal resolution
- Monitor for DNS tunneling and exfiltration

### Network Monitoring and Segmentation

- Deploy network monitoring for anomaly detection (Article 21(2)(b))
- Implement network segmentation between critical and non-critical systems
- Monitor east-west traffic within data centers
- Deploy network-based intrusion detection/prevention systems
- Maintain network flow logs for forensic analysis

### Endpoint Detection and Response

- Deploy EDR solutions on all endpoints accessing critical systems
- Configure automated threat detection and response
- Maintain endpoint inventory with health status
- Implement application whitelisting for critical systems
- Regular endpoint compliance scanning

### MFA Enforcement (Article 21(2)(j))

- Deploy MFA for all remote access
- Enforce MFA for privileged accounts
- Implement MFA for access to critical systems and data
- Consider passwordless authentication where feasible
- Support hardware security keys (FIDO2/WebAuthn) for high-risk accounts

### Encryption Requirements

- TLS 1.2 minimum for all external communications; TLS 1.3 preferred
- Encrypt data at rest using AES-256 or equivalent
- Implement end-to-end encryption for sensitive communications
- Deploy certificate management and monitoring
- Regular cryptographic algorithm review

### Vulnerability Disclosure Coordination

- Establish a coordinated vulnerability disclosure (CVD) policy
- Designate a vulnerability disclosure contact
- Participate in ENISA's vulnerability database
- Implement responsible disclosure processes
- Track and remediate disclosed vulnerabilities within defined timelines

### Physical Security for Critical Infrastructure

- Physical access controls for data centers and critical facilities
- Environmental monitoring (temperature, humidity, water detection)
- Surveillance and intrusion detection systems
- Visitor management and escort procedures
- Physical security testing as part of overall resilience testing

---


## Supply Chain Security Deep-Dive

Supply chain security is one of the most impactful new requirements under NIS2.

### Requirements

Entities must take into account:

1. **Vulnerabilities specific to each direct supplier and service provider**
2. **Overall quality of products and cybersecurity practices** of suppliers, including secure development procedures
3. **Results of coordinated security risk assessments** of critical supply chains (per Article 22)
4. **Supplier contractual arrangements** including:
   - Security requirements and certifications
   - Right to audit
   - Incident notification obligations
   - Sub-contractor security requirements

### Implementation Framework

**Tier 1 — Critical suppliers:**
- Full security assessment before onboarding
- Annual security audits or certification verification (ISO 27001, SOC 2)
- Real-time incident notification requirements
- Right to audit clauses
- Exit strategy and data portability requirements

**Tier 2 — Important suppliers:**
- Security questionnaire and self-assessment
- Periodic security review (biannual)
- Contractual security requirements
- Incident notification within 48 hours

**Tier 3 — Standard suppliers:**
- Basic security questionnaire
- Annual review of security posture
- Standard contractual security clauses

### Coordinated Risk Assessments (Article 22)

The NIS Cooperation Group may carry out coordinated risk assessments of critical supply chains, considering:

- Technical and non-technical risk factors
- Dependencies and potential points of failure
- Risks from non-EU influence on supply chains

---

