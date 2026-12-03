---
name: eu-ai-act-specialist
description: >
  EU AI Act (Regulation EU 2024/1689) compliance specialist with three offline
  tools: risk classifier, provider/deployer gap checker, and dataset bias
  detector. Use when classifying an AI system (prohibited, high-risk, Art. 50
  transparency, GPAI), checking which Chapter III obligations are still open,
  or testing dataset statistics for bias under Art. 10.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: compliance
  domain: ai-governance
  updated: 2026-03-31
  tags: [eu-ai-act, ai-governance, risk-classification, gpai, conformity]
---
# EU AI Act Compliance Specialist

Production-ready compliance patterns for Regulation (EU) 2024/1689 -- the EU Artificial Intelligence Act. Covers risk classification, provider/deployer obligations, GPAI model requirements, conformity assessment, and AI governance.

---

## Clarify First

Before classifying or mapping obligations, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Intended purpose and domain:** what the system does and its Annex III area (drives the risk classification and which obligations apply).
- **Role:** provider, deployer, GPAI provider, or importer (determines the obligation set).
- **Biometric / GPAI characteristics:** uses biometrics, is a GPAI model, or trained with >10^25 FLOPs (drives the prohibited / high-risk / systemic-risk path and the conformity-assessment route).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## AI System Inventory and Classification Workflow

The agent classifies AI systems under the EU AI Act's risk-based framework and maps applicable obligations.

### Workflow: Classify and Map Obligations

1. **Inventory all AI systems** -- for each system, document: name, provider/developer, description, intended purpose, deployment status, affected persons, geographic scope, data processed, and decision impact level.
2. **Apply classification decision tree** to each system:
   - Does it meet the Art. 3(1) definition of an AI system? If no, document exclusion.
   - Does it fall under a prohibited practice (Art. 5)? If yes, flag as UNACCEPTABLE RISK -- must be discontinued.
   - Is it a safety component of an Annex I product? If yes, HIGH-RISK (product legislation path).
   - Does it fall under an Annex III category? If yes, apply Art. 6(3) exception analysis. If exception does not apply, HIGH-RISK.
   - Does Art. 50 transparency obligation apply? If yes, LIMITED RISK. Otherwise, MINIMAL RISK.
3. **Map obligations** based on classification -- assign compliance owners for each obligation.
4. **Run gap analysis** using `scripts/ai_compliance_checker.py` to identify compliance gaps.
5. **Prioritize remediation** by deadline urgency, penalty severity, and number of affected persons.
6. **Validation checkpoint:** Every AI system classified; prohibited practices flagged for immediate action; high-risk systems have assigned compliance owners and remediation timelines.

### Example: AI System Classification Output

```json
{
  "system_name": "Resume Screener v2.1",
  "provider": "Internal ML Team",
  "intended_purpose": "Screen job applications and rank candidates for recruiter review",
  "ai_act_classification": "HIGH-RISK",
  "classification_rationale": "Annex III Category 4 - Employment: AI for recruitment and screening of job applicants",
  "art_6_3_exception": false,
  "exception_rationale": "System directly influences which candidates proceed to interview stage - not a narrow procedural task",
  "applicable_obligations": [
    "Risk management system (Art. 9)",
    "Data governance (Art. 10)",
    "Technical documentation (Art. 11)",
    "Record-keeping / automatic logging (Art. 12)",
    "Transparency and information to deployers (Art. 13)",
    "Human oversight (Art. 14)",
    "Accuracy, robustness, cybersecurity (Art. 15)",
    "Quality management system (Art. 17)",
    "Conformity assessment (Art. 43)",
    "CE marking (Art. 48)",
    "EU database registration (Art. 49)",
    "Post-market monitoring (Art. 72)"
  ],
  "compliance_deadline": "2027-12-02",
  "assigned_owner": "Head of AI Governance"
}
```

---

## Risk Classification System

The AI Act uses a risk-based approach with four tiers.

### Tier 1: Prohibited Practices (Art. 5) -- Banned from 2 February 2025

| Prohibited Practice | Article |
|---------------------|---------|
| Social scoring by public authorities | Art. 5(1)(c) |
| Real-time remote biometric identification in public spaces (with narrow exceptions) | Art. 5(1)(h) |
| Emotion recognition in workplace and education (except medical/safety) | Art. 5(1)(f) |
| Individual predictive policing based solely on profiling | Art. 5(1)(d) |
| Exploitation of vulnerabilities (age, disability, social/economic situation) | Art. 5(1)(b) |
| Subliminal manipulation causing significant harm | Art. 5(1)(a) |
| Untargeted facial image scraping for recognition databases | Art. 5(1)(e) |
| Biometric categorization by sensitive attributes (race, religion, etc.) | Art. 5(1)(g) |

### Tier 2: High-Risk AI Systems (Art. 6, Annex III)

An AI system is high-risk if it falls under Annex III categories OR is a safety component of a product covered by Annex I harmonization legislation.

**Annex III Categories:**

| # | Category | Examples |
|---|----------|----------|
| 1 | Biometric identification and categorization | Remote biometric ID, emotion recognition |
| 2 | Critical infrastructure management | Road traffic, water/gas/electricity supply, digital infrastructure |
| 3 | Education and vocational training | Admissions, learning outcome evaluation, test monitoring |
| 4 | Employment and workers management | Recruitment/screening, promotion/termination, performance monitoring |
| 5 | Essential private and public services | Creditworthiness, insurance risk, public assistance eligibility |
| 6 | Law enforcement | Polygraph, deepfake detection, crime analytics |
| 7 | Migration, asylum, border control | Asylum risk assessment, visa/permit examination |
| 8 | Administration of justice | Judicial fact-finding, election influence |

### Tier 3: Limited Risk -- Transparency Obligations (Art. 50)

| System Type | Transparency Requirement |
|-------------|------------------------|
| Chatbots / AI interacting with persons | Inform person they are interacting with AI |
| Emotion recognition / biometric categorization | Inform exposed persons of system operation |
| Deepfakes / AI-generated content | Disclose AI generation; machine-readable labelling |
| AI-generated text on public interest matters | Disclose AI generation unless editorially reviewed |

### Tier 4: Minimal Risk

No mandatory requirements. Voluntary codes of conduct encouraged (Art. 95).

---

## Provider Obligations for High-Risk AI

Providers of high-risk AI systems must comply with all of the following:

| # | Obligation | Article | Key Requirement |
|---|-----------|---------|-----------------|
| 1 | Risk Management System | Art. 9 | Continuous iterative process throughout lifecycle; test against defined metrics |
| 2 | Data Governance | Art. 10 | Training/validation/testing datasets meet quality, representativeness, and bias criteria |
| 3 | Technical Documentation | Art. 11 | Drawn up before market placement; kept up to date throughout lifecycle |
| 4 | Record-Keeping / Logging | Art. 12 | Automatic recording of events enabling traceability |
| 5 | Transparency | Art. 13 | Instructions for use with capabilities, limitations, and oversight measures |
| 6 | Human Oversight | Art. 14 | Human-in-the-loop, on-the-loop, or in-command depending on risk |
| 7 | Accuracy, Robustness, Cybersecurity | Art. 15 | Appropriate levels declared and maintained; adversarial resilience |
| 8 | Quality Management System | Art. 17 | Documented QMS covering design, development, testing, data management, post-market |
| 9 | Conformity Assessment | Art. 43 | Internal control (Annex VI) or third-party assessment (Annex VII) |
| 10 | CE Marking | Art. 48 | Affix CE marking before market placement |
| 11 | EU Database Registration | Art. 49 | Register in EU database before market placement |
| 12 | Post-Market Monitoring | Art. 72 | Active systematic data collection; serious incident reporting within 15 days |

---

## Deployer Obligations (Art. 26)

| Obligation | Detail |
|-----------|--------|
| Use per instructions | Operate per provider's instructions for use |
| Human oversight | Assign competent, trained, authorized oversight personnel |
| Input data relevance | Ensure input data is relevant and representative |
| Monitoring | Monitor operation; inform provider of risks/incidents |
| Record-keeping | Keep auto-generated logs (minimum 6 months) |
| Inform workers | Notify workers/representatives before deployment of high-risk AI |
| DPIA | Carry out GDPR Art. 35 data protection impact assessment when required |
| Fundamental Rights Impact Assessment | Required for public bodies / private entities providing public services (Art. 27) |

---

## General-Purpose AI Models (GPAI)

### GPAI Provider Obligations (Art. 53) -- Effective 2 August 2025

| Obligation | Detail |
|-----------|--------|
| Technical documentation | Maintain documentation of model training/testing process |
| Information for downstream | Provide sufficient info for downstream AI system providers |
| Copyright compliance | Comply with EU copyright law; honor opt-out mechanisms |
| Training data summary | Publish detailed summary of training content per AI Office template |
| EU representative | Non-EU providers must appoint EU-based representative |

### Systemic Risk GPAI Models (Art. 51, 55)

Classified as systemic risk if: high impact capabilities, AI Office designation, or trained with >10^25 FLOPs (rebuttable presumption).

**Additional obligations:** Model evaluation with adversarial testing, red-teaming proportionate to risk, systemic risk assessment and mitigation, incident tracking and reporting, cybersecurity protection, energy consumption reporting.

---

## Conformity Assessment Workflow

The agent guides organizations through conformity assessment for high-risk AI systems.

### Workflow: Internal Control (Annex VI)

1. **Establish QMS** per Art. 17 -- document design, development, testing, data management, and post-market monitoring processes.
2. **Compile technical documentation** per Art. 11 -- system description, development process, risk management, data governance, performance metrics.
3. **Implement all Chapter III Section 2 requirements** -- verify each obligation is addressed.
4. **Conduct internal assessment:**
   - Verify risk management system addresses all identified risks (Art. 9)
   - Verify data governance meets Art. 10 requirements
   - Verify technical documentation is complete and current (Art. 11)
   - Verify logging capability (Art. 12)
   - Verify transparency and instructions for use (Art. 13)
   - Verify human oversight design (Art. 14)
   - Verify accuracy, robustness, cybersecurity (Art. 15)
   - Confirm QMS covers all required elements (Art. 17)
5. **Sign EU Declaration of Conformity** (Art. 47), affix CE marking (Art. 48), register in EU database (Art. 49).
6. **Implement post-market monitoring** (Art. 72) and maintain documentation updates.
7. **Validation checkpoint:** All 12 provider obligations verified; declaration signed; CE marking affixed; EU database registration complete; post-market monitoring operational.

### Workflow: Third-Party Assessment (Annex VII)

Required for biometric identification systems (Annex III point 1) and cases where harmonized standards are insufficient.

1. **Complete all internal control steps** above.
2. **Select and engage notified body** with relevant AI system expertise.
3. **QMS assessment** -- notified body reviews and assesses QMS; issues certificate or requires corrective action; annual surveillance.
4. **Technical documentation assessment** -- notified body reviews documentation, tests system, issues type-examination certificate.
5. **Sign EU Declaration of Conformity** with notified body identification number on CE marking.
6. **Maintain ongoing compliance** -- notified body surveillance, notify of significant changes, maintain all documentation.
7. **Validation checkpoint:** Notified body certificates issued; CE marking with NB number affixed; ongoing surveillance scheduled.

---

## Bias Detection and Fairness Testing

The agent performs bias detection per Art. 10 data governance requirements.

### Workflow: Bias Testing

1. **Define protected attributes** -- age, gender, ethnicity, disability, religion, and other relevant characteristics for the system's context.
2. **Analyze data distribution** -- check representation ratios (target: 0.8-1.25 vs. population), class imbalance ratios (>0.5), and coverage of all known groups.
3. **Evaluate outcome fairness** using these metrics:
   - Demographic parity: P(positive outcome) equal across groups (within 80% / four-fifths rule)
   - Equalized odds: TPR and FPR equal across groups (within 80%)
   - Predictive parity: PPV equal across groups (within 80%)
   - Calibration: Predicted probabilities accurate for all groups (within 5pp)
4. **Identify proxy variables** -- check for features correlated with protected attributes.
5. **Implement mitigation** -- data augmentation, re-sampling, re-weighting, adversarial debiasing, threshold adjustment, or reject option classification as appropriate.
6. **Validate** -- re-run analysis to confirm improvement.
7. **Document** -- record all findings, measures taken, and residual bias levels in technical documentation.
8. **Validation checkpoint:** All protected attributes tested; fairness metrics within thresholds or residual bias documented with justification; mitigation measures recorded.

### Example: Bias Detection Command

```bash
# Analyze dataset statistics for bias indicators
python3 scripts/ai_bias_detector.py --input dataset_stats.json \
  --protected-attributes gender,age_group,ethnicity

# Output as JSON for integration with compliance documentation
python3 scripts/ai_bias_detector.py --input dataset_stats.json --format json
```

The tool computes representation ratio, class imbalance, demographic parity (four-fifths) and proxy correlation from the counts you supply. Equalized odds, predictive parity and calibration need per-group TPR/FPR/PPV that this tool does not read; compute them in your evaluation stack and record them in the technical documentation.

---

## Implementation Timeline

| Date | Milestone | Key Requirements |
|------|-----------|-----------------|
| 1 Aug 2024 | Entry into force | Regulation published |
| 2 Feb 2025 | Prohibited practices + AI literacy | Art. 5 prohibitions; Art. 4 AI literacy |
| 2 Aug 2025 | GPAI obligations + governance | Art. 53, 55 GPAI obligations; AI Office operational |
| 2 Aug 2026 | Transparency + general application | Art. 50 transparency (chatbots, deepfakes, AI-generated content); penalties and governance |
| 2 Dec 2026 | Art. 50(2) marking, legacy systems | Machine-readable marking for systems placed on the market before 2 Aug 2026 |
| 2 Dec 2027 | **High-risk, Annex III** | Stand-alone high-risk systems (employment, education, credit, law enforcement and the other Annex III areas): all provider and deployer obligations, conformity, CE marking, registration. Moved from 2 Aug 2026 |
| 2 Aug 2028 | **High-risk, Annex I** | AI that is a safety component of products under EU product-safety law. Moved from 2 Aug 2027 |

Dates as amended by the Digital Omnibus on AI (Regulation (EU) 2026/1744, in force 27 July 2026). Check the [Official Journal text](https://eur-lex.europa.eu/eli/reg/2026/1744/oj) before relying on a date; secondary guidance written before July 2026 still shows the old ones.

### Penalties (Art. 99)

| Violation Type | Maximum Fine | % Global Turnover |
|---------------|-------------|-------------------|
| Prohibited AI practices | EUR 35 million | 7% (whichever higher) |
| High-risk non-compliance | EUR 15 million | 3% (whichever higher) |
| Misleading information to authorities | EUR 7.5 million | 1% (whichever higher) |

SMEs and startups receive proportionate treatment (lower of absolute or percentage).

---

## AI Model Documentation Templates

### Template: AI System Description

```
AI SYSTEM DESCRIPTION
=====================
System Name:
Version:
Provider:
Date:

1. GENERAL INFORMATION
   - Intended purpose:
   - Target users (deployers):
   - Affected persons:
   - Geographic scope:
   - AI Act classification:
   - Annex III category (if applicable):

2. TECHNICAL ARCHITECTURE
   - Model type:
   - Input data modalities:
   - Output description:
   - Key design choices and rationale:

3. TRAINING AND DATA
   - Training data sources:
   - Data volume and characteristics:
   - Data preparation methods:
   - Bias examination results:

4. PERFORMANCE
   - Accuracy metrics:
   - Robustness testing results:
   - Known limitations:
   - Performance across demographic groups:

5. HUMAN OVERSIGHT
   - Oversight level: [human-in-the-loop / on-the-loop / in-command]
   - Override mechanism:
   - Automation bias safeguards:
```

### Template: Risk Management Documentation

```
RISK MANAGEMENT SYSTEM -- AI SYSTEM
====================================
System Name:
Version:
Risk Management Lead:
Date:

1. RISK IDENTIFICATION
   | Risk ID | Description | Likelihood | Severity | Risk Level |
   |---------|-------------|------------|----------|------------|
   | R-001   |             |            |          |            |

2. RISK CONTROL MEASURES
   | Risk ID | Measure | Type | Verification | Status |
   |---------|---------|------|-------------|--------|
   | R-001   |         |      |             |        |

3. RESIDUAL RISK ASSESSMENT
   - Acceptability determination:
   - Overall risk-benefit analysis:

4. POST-MARKET DATA INTEGRATION
   - Review frequency:
   - Trigger conditions for update:
```

---

## Tools

All three tools take a JSON file (positional or `--input`), print a verdict line first and last, support `--format text|json` (`--json` is an alias) and `--output <file>`. Standard library only, no network.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: no trigger / no failed check / no gap in the sections supplied |
| 1 | Findings: obligations, prohibition, failed checks or gaps to act on |
| 2 | Unusable input: missing file, invalid JSON, wrong shape, empty `{}`, wrong value types (one-line error on stderr) |

### AI Risk Classifier

```bash
python3 ra-qm-team/eu-ai-act-specialist/scripts/ai_risk_classifier.py \
  ra-qm-team/eu-ai-act-specialist/assets/flawed_system.json
```

Real output (excerpt, exit 1):

```
FIX: classified HIGH; obligations apply (see below)
...
System:              Resume Screener
Risk Level:          HIGH
HIGH-RISK CATEGORIES (Annex III)
  [4] Employment, workers management, and access to self-employment
      Match reasons: Domain 'employment' matches category, Keyword 'hiring' found in description/sub_domain
...
Fields read: interacts_with_persons, description, domain
```

Needs at least one classification field (`description`, `domain`, or a flag such as `social_scoring`); `{}` exits 2. Keywords match whole words only. A MINIMAL result lists the fields you did not supply, because it only covers what was given. It does not decide the Art. 6(3) exception; do that analysis by hand.

```bash
python3 scripts/ai_risk_classifier.py --inline '{"name": "Resume Screener", "domain": "employment", "description": "screens job applications"}' --format json
```

### AI Compliance Checker

```bash
python3 scripts/ai_compliance_checker.py assets/flawed_compliance_status.json
python3 scripts/ai_compliance_checker.py --input compliance_status.json --role deployer
```

`risk_level` (MINIMAL|LIMITED|HIGH|UNACCEPTABLE) and `role` (provider|deployer) are required; nothing is assumed. Sections absent from the input are listed as "not provided" and excluded from the percentage; unknown fields or non-boolean answers exit 2. The readiness bands (90/70/50/25) and section weights are internal heuristics, not thresholds from the Regulation. Each gap quotes the input (`field = false` or "not stated") and gives the remediation.

### AI Bias Detector

```bash
python3 scripts/ai_bias_detector.py assets/flawed_dataset_stats.json
python3 scripts/ai_bias_detector.py --input dataset_stats.json --protected-attributes gender,age_group
```

Input: `demographics` (attribute -> group -> `count`, optional `positive_outcomes`), optional `population_distribution` and `feature_correlations`. Groups without `positive_outcomes` are skipped for outcome fairness (never treated as 0%). Thresholds: four-fifths rule 0.8 (US EEOC Uniform Guidelines, 1978; a screening heuristic, not an EU legal limit); representation 0.8-1.25, class imbalance 0.5, proxy correlation 0.5 and minimum group size 30 are internal heuristics. Each failed check quotes the groups and rates and gives a fix.

---

## Reference Documentation

| Document | Path | Description |
|----------|------|-------------|
| Classification Guide | `references/ai-act-classification-guide.md` | Complete Annex III categories, decision trees, prohibited practices, GPAI classification |
| Governance Framework | `references/ai-governance-framework.md` | Organizational structure, ethics board, model lifecycle, conformity assessment procedures |
| Documentation Templates | `references/ai-technical-documentation-templates.md` | Full templates for system description, risk management, data governance, testing, oversight, post-market monitoring, incident reporting, FRIA |

---

---

## Troubleshooting

| Problem | Possible Cause | Resolution |
|---------|---------------|------------|
| AI system classified as HIGH-RISK but organization believes it qualifies for Art. 6(3) exception | Exception analysis incomplete or domain mapping incorrect | Re-evaluate against all Art. 6(3) exception criteria; the system must perform a narrow procedural task, improve the result of a previously completed human activity, or be purely preparatory; document rationale with legal review |
| Bias detector reports disparate impact but model performs well overall | Aggregated metrics mask subgroup disparities; four-fifths rule violation on specific protected attributes | Analyze per-group positive outcome rates using `--protected-attributes` flag; implement targeted mitigation (re-sampling, threshold adjustment) for affected groups; document residual bias with justification |
| Compliance checker returns low score despite extensive documentation | Documentation exists but key compliance fields marked as incomplete or not up to date | Verify each obligation field in the input JSON reflects current state; ensure `kept_up_to_date` and `lifecycle_coverage` flags are set; update technical documentation per Art. 11 before reassessment |
| System falls under multiple Annex III categories simultaneously | AI system serves multiple domains (e.g., employment + education) | Classify under the highest-risk applicable category; apply the most stringent obligations; document classification rationale for each category |
| GPAI model obligations unclear for downstream provider | Upstream GPAI provider has not supplied sufficient documentation per Art. 53 | Request technical documentation, training data summary, and copyright compliance information from the GPAI provider; if unavailable, document the gap and assess independent obligations |
| Conformity assessment route uncertain (internal vs. third-party) | Biometric identification system or insufficient harmonized standards | Biometric ID systems (Annex III point 1) require third-party assessment (Annex VII); all others may use internal control (Annex VI) unless harmonized standards are unavailable; consult notified body |
| Post-market monitoring shows model performance degradation | Data drift, concept drift, or deployment context changed since initial assessment | Trigger Art. 72 post-market monitoring procedures; report serious incidents within 15 days; update risk management system and technical documentation; consider re-running conformity assessment |

---

## Success Criteria

- **All AI systems inventoried and classified** -- every system assessed against the risk-based framework with documented classification rationale, including Art. 6(3) exception analysis where applicable
- **Prohibited practices identified and discontinued** -- all Art. 5 prohibited practices flagged by February 2, 2025, with documented evidence of discontinuation or lawful exception application
- **High-risk systems fully compliant by their deadline** (2 December 2027 for Annex III systems, 2 August 2028 for Annex I products) -- all 12 provider obligations verified, EU Declaration of Conformity signed, CE marking affixed, and EU database registration complete
- **Bias testing completed for all high-risk systems** -- demographic parity, equalized odds, and predictive parity metrics within four-fifths threshold for all protected attributes, or residual bias documented with justification
- **GPAI model obligations met by August 2, 2025** -- technical documentation maintained, downstream provider information supplied, copyright compliance verified, and training data summary published
- **Conformity assessment completed per correct route** -- internal control (Annex VI) or third-party assessment (Annex VII) selected based on system classification, with all certificates issued and filed

---

## Scope & Limitations

**In Scope:**
- AI system risk classification across all four tiers (Prohibited, High-Risk, Limited Risk, Minimal Risk)
- Annex III category analysis and Art. 6(3) exception evaluation
- Provider and deployer obligation mapping with compliance gap analysis
- GPAI model classification including systemic risk determination (10^25 FLOPs threshold)
- Bias detection and fairness testing mapped to Art. 10 data governance requirements
- Conformity assessment workflow guidance (Annex VI internal control and Annex VII third-party)
- Implementation timeline tracking with penalty exposure assessment

**Out of Scope:**
- Actual ML model training, retraining, or adversarial testing -- this skill provides compliance frameworks, not ML engineering tools
- Notified body selection, engagement, or audit execution
- National regulatory sandbox applications or experimental AI system exemptions
- Detailed GPAI Code of Practice implementation beyond obligation mapping
- CE marking physical affixation or EU database registration system interaction
- Legal advice on liability, insurance, or contractual allocation of AI Act obligations

**Important Notes:**
- The Digital Omnibus (Regulation (EU) 2026/1744) moved the high-risk deadlines to 2 December 2027 (Annex III) and 2 August 2028 (Annex I). It did not postpone Article 50 transparency, which applies from 2 August 2026. Conformity work for a high-risk system takes many months, so classification and gap analysis should still start now
- Penalties are severe: up to EUR 35 million or 7% of global turnover for prohibited practices, EUR 15 million or 3% for high-risk non-compliance
- SMEs and startups receive proportionate penalty treatment (lower of absolute or percentage)

---

## Integration Points

| Skill | Integration | When to Use |
|-------|-------------|-------------|
| `iso42001-ai-management` | ISO 42001 AIMS provides organizational framework for EU AI Act compliance; certification demonstrates Art. 17 QMS | When building AI governance program that satisfies both ISO 42001 and EU AI Act |
| `gdpr-dsgvo-expert` | Art. 10 data governance overlaps with GDPR; high-risk AI systems processing personal data require DPIA per GDPR Art. 35 | When AI system processes personal data and requires combined DPIA + conformity assessment |
| `mdr-745-specialist` | AI medical devices fall under both EU AI Act and MDR; MDR conformity assessment may satisfy AI Act per Art. 120 | When AI-enabled medical device requires dual MDR and AI Act compliance |
| `fda-consultant-specialist` | Cross-jurisdictional AI/ML SaMD compliance mapping between FDA PCCP and EU AI Act | When AI medical device is marketed in both US and EU |
| `infrastructure-compliance-auditor` | Technical security controls supporting Art. 15 accuracy, robustness, and cybersecurity requirements | When validating infrastructure security for deployed high-risk AI systems |

---

## Tool Reference

| Tool | Input | Flags |
|------|-------|-------|
| `ai_risk_classifier.py` | JSON system description (`name`, `description`, `domain`, `sub_domain`, `uses_biometrics`, `biometric_type`, `biometric_context`, `interacts_with_persons`, `generates_content`, `content_type`, `decision_type`, `affected_persons`, `is_safety_component`, `product_legislation`, `eu_deployment`, `social_scoring`, `manipulates_behavior`, `targets_vulnerable_groups`, `predictive_policing_individual`, `untargeted_scraping`, `is_gpai`, `training_compute_flops`, `critical_infrastructure`, `infrastructure_type`) | `INPUT` or `--input`, `--inline '<json>'`, `--format`, `--output` |
| `ai_compliance_checker.py` | JSON status: `risk_level`, `role`, optional `is_gpai`, `is_systemic_risk`, and one object of true/false answers per section (`risk_management`, `data_governance`, ... `post_market_monitoring`, `deployer`, `gpai`, `gpai_systemic`) | `INPUT` or `--input`, `--role`, `--format`, `--output` |
| `ai_bias_detector.py` | JSON dataset statistics (see above) | `INPUT` or `--input`, `--protected-attributes`, `--format`, `--output` |

Samples in `assets/` (`sample_*` exit 0, `flawed_*` exit 1, `malformed_*` exit 2) show the input shapes; `assets/contract.json` lists the runs checked by `scripts/skill_contract_check.py`.

---

**Regulation Reference:** Regulation (EU) 2024/1689 of the European Parliament and of the Council of 13 June 2024
**Last Updated:** March 2026
**Version:** 1.0.0
