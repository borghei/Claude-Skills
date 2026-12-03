---
name: healthtech-advisor
description: >
  Strategic advisory for digital health founders on HIPAA scope, FDA SaMD
  classification, EHR integration, and payor/provider GTM. Use when scoping a
  healthtech idea, deciding whether a product description puts you in HIPAA scope
  (Covered Entity, Business Associate or neither), or when HIPAA, FDA SaMD, EHR or telehealth comes up.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: vertical-advisors
  domain: healthtech
  updated: 2026-05-04
  python-tools: phi_scope_checker.py
  tech-stack: healthtech, digital-health
  tags:
    - healthtech
    - hipaa
    - fda-samd
    - ehr-integration
    - digital-health
---

# Healthtech Advisor

Strategic frameworks for digital health and healthtech founders, operators, and product leaders. **Complements** (does not replace) the RA/QM compliance domain. RA/QM covers regulatory and quality management for medical devices; this skill covers business-side strategy for health software companies.

> **Disclaimer:** Frameworks and orientation only. Not legal, regulatory, clinical, or compliance advice. Healthtech businesses need licensed counsel (HIPAA, FDA, fraud-and-abuse), clinical advisors, and qualified RA/QM specialists. Use this skill to organize strategy; engage specialists for binding decisions.

---

## Table of Contents

- [Keywords](#keywords)
- [Clarify First](#clarify-first)
- [Quick Start](#quick-start)
- [Core Workflows](#core-workflows)
- [Tools](#tools)
- [Reference Guides](#reference-guides)
- [Templates](#templates)
- [Best Practices](#best-practices)

---

## Keywords

healthtech, digital health, HIPAA, PHI, BAA, business associate, covered entity, FDA SaMD, software as medical device, EHR, EMR, FHIR, HL7, telehealth, digital therapeutics, DTx, payor, provider, value-based care, fee-for-service, RPM, remote patient monitoring

---

## Clarify First

Healthtech advice turns on whose health data the product touches and what the product claims to do with it. Settle the inputs below before producing anything. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **HIPAA role:** Whether the company handles PHI on behalf of a Covered Entity (a Business Associate), is a Covered Entity itself, or collects consumer health data outside HIPAA decides which BAAs are needed and how hosting must be built. The status depends on the relationship, not the data type, so `phi_scope_checker.py` needs a description that says what data flows from whom to whom.
- **Intended use and claims:** Under the IMDRF framework, the severity of the healthcare situation and the significance of the information decide whether software is FDA Class I, II or III or unregulated wellness. Marketing claims can move a wellness product into regulated territory.
- **Jurisdiction:** State laws such as California's CMIA and Washington's My Health My Data reach beyond HIPAA, and Texas and New York have their own. SaMD classification also differs between the US and the EU.
- **Buyer:** Payor, provider, employer, individual, pharma or government. Payor deals take 24 to 36 months, providers require EHR integration, and employers buy on the benefits cycle, so the buyer sets the timeline and the team you need.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

---

## Quick Start

### 10-Minute Scope Check

1. Write a 1-paragraph description of what your product does and what data it touches
2. Save it as `description.txt` (about 30 words or more), then run `python3 scripts/phi_scope_checker.py description.txt` from this folder (or pipe it: `python3 scripts/phi_scope_checker.py - < description.txt`)
3. Use the output to scope HIPAA exposure and identify whether you're a Business Associate, Covered Entity, neither, or both

### Pick a GTM

1. Read `references/gtm_patterns.md`
2. Identify your buyer: payor, provider, employer, individual, pharma, government
3. Each GTM has a different sales motion, contract length, and economics — pick before committing engineering

---

## Core Workflows

### Workflow 1: HIPAA Scope and BAA Strategy

**Goal:** Determine whether HIPAA applies, in what capacity (Covered Entity, Business Associate, neither), and what BAAs you need with whom.

**Steps:**
1. Run PHI scope checker on your product description
2. Identify: do you handle PHI on behalf of a Covered Entity (you're a BA), are you a CE yourself, or are you handling consumer-generated health data outside HIPAA?
3. Map BAA requirements: with which Covered Entities you operate as BA, with which subcontractors you operate as BA-of-BA
4. Engage HIPAA-specialist counsel to review scope before launch
5. Operationalize: BA-grade hosting, encryption, access controls, audit logs, breach notification process

**Time Estimate:** 4-8 weeks for first scope and BAA template.

### Workflow 2: FDA SaMD Classification

**Goal:** Determine whether your software is regulated as a medical device by the FDA, and at which classification.

**Steps:**
1. Read `references/fda_samd_basics.md`
2. Apply IMDRF risk categorization framework: severity of healthcare situation × significance of information
3. Determine FDA class (I, II, III) or unregulated wellness category
4. If regulated: pair with `ra-qm-team/fda-compliance/` and `ra-qm-team/iec-62304-compliance/` for the implementation work
5. If unregulated wellness: document why, and avoid claims that would cross into regulated territory

**Time Estimate:** 4-12 weeks for classification, then RA/QM-driven submission timelines.

### Workflow 3: GTM Selection

**Goal:** Pick the buyer segment and sales motion that matches your product.

**Steps:**
1. Read `references/gtm_patterns.md`
2. Map your product's value proposition to each buyer's purchase criteria
3. Recognize the constraints: payor 24-36 month sales cycles, provider IT integration, employer benefits-cycle timing
4. Pick **one** primary motion to start; expand later
5. Build the team that matches the motion — payor sales is different from provider sales is different from D2C

**Time Estimate:** 4-8 weeks for GTM strategy decision.

---

## Tools

### phi_scope_checker.py

Reads a product description and reports the likely HIPAA role, whether health data is tied to identifiers, and which safeguards the text never mentions. Every finding quotes the sentence it relied on and gives a sentence to add. It judges only the text you give it: a safeguard you have but did not write down is reported as missing.

```bash
python3 scripts/phi_scope_checker.py assets/flawed_description.txt
python3 scripts/phi_scope_checker.py assets/flawed_description.txt --format json
cat description.txt | python3 scripts/phi_scope_checker.py -
```

Real output (excerpt):

```
HIPAA / PHI scope scan (read 62 words, 5 sentences)

Role: Business Associate
PHI: likely
Identifiers: patient names
Health terms: diagnoses, medication, EHR

1. [consumer-vs-provider] Consumer-wellness wording sits next to provider/customer wording; ...
   Quote: We also say we are not a medical product and sell direct-to-consumer. || Our customers are hospitals ...
   Fix: State per flow whether a covered entity is involved; ...
...
FIX 7 scope issues
```

Output ends with a draft scope statement (markdown, also under `scope_statement` in JSON) and at most three ranked next actions.

**Exit codes:** `0` scope is stated and safeguards are named; `1` open scope findings; `2` unusable input (missing file, not UTF-8 text, fewer than 15 words). Heuristics (keyword lists, the 15-word floor) are internal; regulatory citations are 45 CFR Part 160/164 (HIPAA Rules).

---

## Reference Guides

- **`references/hipaa_basics.md`** — HIPAA scope, Covered Entity vs Business Associate, BAA requirements, common pitfalls
- **`references/fda_samd_basics.md`** — Software as Medical Device classification, IMDRF framework, US vs EU
- **`references/gtm_patterns.md`** — Payor, provider, employer, individual, pharma, government — sales cycles, contract structures, decision criteria
- **`references/value_based_care_primer.md`** — Fee-for-service vs VBC, capitation, shared savings, ACOs, common models

---

## Templates

- **`assets/hipaa_scope_template.md`** — Document template for capturing HIPAA scope decisions and BAA inventory

---

## Best Practices

- **Engage HIPAA counsel before architecture decisions.** Same point as fintech: regulatory shapes infrastructure.
- **Don't claim HIPAA compliance — be HIPAA compliant.** Marketing claims attract regulator attention; the actual program protects the company.
- **Don't conflate HIPAA and FDA.** They cover different things. HIPAA = data; FDA = device.
- **PHI vs consumer health data.** Apple Health data, fitness tracker data, and consumer wellness data are not always PHI. The status depends on context (Covered Entity relationship), not the data type alone.
- **Plan for state laws.** California (CMIA), Washington (My Health My Data), and others extend beyond HIPAA. Texas, NY have their own.
- **EHR integrations are slow.** Epic, Cerner, athenahealth integrations take months and require partnership programs. Plan accordingly.

---

## Integration Points

- **`ra-qm-team/`** for medical-device-grade compliance work (ISO 13485, MDR, FDA, IEC 62304)
- **`legal/`** for BAA / DPA templates and contract review
- **`engineering/agents/cs-security-engineer.md` (agent)** — healthtech security goes beyond standard SaaS
- **`business-growth/pricing-strategy`** — healthtech pricing has unusual constraints (PMPM, capitation, fee-for-service)
- **`c-level-advisor/agents/cs-ceo-advisor.md` (agent)** — healthtech investor expectations differ from generic SaaS
