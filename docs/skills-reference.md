# Skills Reference

Complete reference for **411 skills across 21 domains**. Each skill is a self-contained package with documentation (`SKILL.md`), Python CLI tools (`scripts/`), knowledge bases (`references/`), and user templates (`assets/`).

> **Note:** The per-domain tables below are the canonical listing and are generated against `cli/skills.json`. The dated *Additions* sections that follow are a historical changelog — the skills they mention also appear in their domain table.

---

## Nov 2026 Additions — interface design (3 new skills)

Choosing a design system, building sites that don't look generic, and refining an existing interface.

- Product Team: [design-direction](https://github.com/borghei/Claude-Skills/blob/main/product-team/design-direction/SKILL.md) — turns a product brief into a design-system spec and audits real CSS themes against it
- Engineering: [marketing-site-builder](https://github.com/borghei/Claude-Skills/blob/main/engineering/marketing-site-builder/SKILL.md) — builds company and product sites with one system and a voice of their own, checked by a static finish gate
- Engineering: [interface-refinement](https://github.com/borghei/Claude-Skills/blob/main/engineering/interface-refinement/SKILL.md) — 19 refinement commands, a project context file and a static detector for generic AI-looking UI
- Changed: [landing-page-generator](https://github.com/borghei/Claude-Skills/blob/main/marketing/landing-page-generator/SKILL.md) — bans vague button labels and invented proof; tools fixed and exit 0/1/2

---

## Nov 2026 Additions — founder toolkit (3 new skills)

Testing a new business before spending on it: what each sale earns and how much cash the first year needs, how a simulated buyer panel reacts, and whether the offer gives buyers a reason to say yes.

- Finance: [launch-economics](https://github.com/borghei/Claude-Skills/blob/main/finance/launch-economics/SKILL.md) — unit economics, break-even, year-one cash and a computed launch verdict that never reads VIABLE on simulated demand alone
- Research Ops: [synthetic-buyer-panel](https://github.com/borghei/Claude-Skills/blob/main/research-ops/synthetic-buyer-panel/SKILL.md) — reproducible persona cards and a tally of buy rates, objections and price corridors
- Business Growth: [offer-design](https://github.com/borghei/Claude-Skills/blob/main/business-growth/offer-design/SKILL.md) — offer stack from buyer obstacles, an affordable guarantee and honest urgency, scored before launch

---

## Nov 2026 Additions (12 new skills) and agent-workflow fold-ins

Skills for working alongside coding agents: diagnosing hard bugs, module design, shared vocabulary, PR descriptions, git safety hooks, human-only steps, plan interrogation, decision mapping, issue triage, async decisions, structured learning and agent-session retros. Seven existing skills gained matching workflows: two-axis spec-fidelity review (code-reviewer), conversation-to-spec and implement-from-spec loops (spec-driven-workflow), tracer-bullet ticket slicing (spec-to-repo, backlog-refinement), writing for agents (write-a-skill), background-agent handoff (handoff) and cited repo research notes (dossier).

- Engineering: bug-diagnosis, deep-module-design, domain-modeling, pr-description-writer, git-guardrails, human-step-wizard
- Project Management: discovery/plan-grilling, execution/wayfinder, execution/issue-triage, execution/decision-questionnaire
- Personal Productivity: learning-workspace
- Workflow: session-retro

---

## Sep 2026 Additions (4 new skills) and 2026 refresh

AI-era skills for marketing and PM, plus a refresh of existing marketing and PM skills against 2025–2026 platform, API and regulatory changes (retired rich results, AI crawler controls, Productboard API v2, Jira enhanced search, Notion data sources, DORA 2024 benchmarks, EU AI Act Omnibus).

- [ai-content-disclosure](https://github.com/borghei/Claude-Skills/blob/main/marketing/ai-content-disclosure/SKILL.md) — AI-content and review disclosure checks: EU AI Act Art. 50, FTC reviews rule, platform AI labels (2 tools)
- [conversational-ads](https://github.com/borghei/Claude-Skills/blob/main/marketing/conversational-ads/SKILL.md) — Ads in ChatGPT, Google AI Overviews / AI Mode and Copilot (2 tools)
- [ai-prototyping](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/ai-prototyping/SKILL.md) — Idea → AI prototype → user validation → handoff gate (2 tools)
- [agents-in-the-team](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/agents-in-the-team/SKILL.md) — Delivery when AI agents take tickets: delegation, review capacity, metrics (2 tools)

---

## Jul 2026 Additions (25 new skills, 3 new domains)

Three new domains plus fill-in across engineering, PM, productivity, marketing, data and finance.

### Business Operations — NEW DOMAIN (+6)
- [capacity-planner](https://github.com/borghei/Claude-Skills/blob/main/business-operations/capacity-planner/SKILL.md) — Effective capacity from raw headcount; hire/contract/defer scenarios (3 tools)
- [process-mapper](https://github.com/borghei/Claude-Skills/blob/main/business-operations/process-mapper/SKILL.md) — SIPOC + swimlane capture, cycle-time and bottleneck analysis (3 tools)
- [vendor-management](https://github.com/borghei/Claude-Skills/blob/main/business-operations/vendor-management/SKILL.md) — Selection scorecards, risk tiering, renewal tracking (3 tools)
- [internal-comms](https://github.com/borghei/Claude-Skills/blob/main/business-operations/internal-comms/SKILL.md) — Sequence and pressure-test internal announcements (3 tools)
- [knowledge-ops](https://github.com/borghei/Claude-Skills/blob/main/business-operations/knowledge-ops/SKILL.md) — Wiki staleness, ownership gaps, orphans, findability (3 tools)
- [procurement-optimizer](https://github.com/borghei/Claude-Skills/blob/main/business-operations/procurement-optimizer/SKILL.md) — Seat utilisation, redundant tools, renewal leverage (3 tools)

### Research Ops — NEW DOMAIN (+4)
- [market-research](https://github.com/borghei/Claude-Skills/blob/main/research-ops/market-research/SKILL.md) — TAM/SAM/SOM reconciled top-down and bottom-up (3 tools)
- [product-research](https://github.com/borghei/Claude-Skills/blob/main/research-ops/product-research/SKILL.md) — Method selection, recruiting, interview guides, evidence scoring (3 tools)
- [clinical-research](https://github.com/borghei/Claude-Skills/blob/main/research-ops/clinical-research/SKILL.md) — Protocol structure, endpoints, power planning, site feasibility (5 tools)
- [research-finance](https://github.com/borghei/Claude-Skills/blob/main/research-ops/research-finance/SKILL.md) — Study budgets, cost per insight, burn against milestones (3 tools)

### Markdown-HTML — NEW DOMAIN (+4)
- [md-document](https://github.com/borghei/Claude-Skills/blob/main/markdown-html/md-document/SKILL.md) — Markdown → self-contained HTML report with TOC and cross-refs (4 tools)
- [md-slides](https://github.com/borghei/Claude-Skills/blob/main/markdown-html/md-slides/SKILL.md) — Markdown → HTML deck with speaker notes and density linter (4 tools)
- [md-review](https://github.com/borghei/Claude-Skills/blob/main/markdown-html/md-review/SKILL.md) — Pre-publication gate: structure, links, readability, a11y (3 tools)
- [design-system](https://github.com/borghei/Claude-Skills/blob/main/markdown-html/design-system/SKILL.md) — Design tokens, light/dark theming, WCAG contrast validation (3 tools)

### Fill-in across existing domains (+11)
- Engineering: [code-tour](https://github.com/borghei/Claude-Skills/blob/main/engineering/code-tour/SKILL.md), [spec-driven-workflow](https://github.com/borghei/Claude-Skills/blob/main/engineering/spec-driven-workflow/SKILL.md), [write-a-skill](https://github.com/borghei/Claude-Skills/blob/main/engineering/write-a-skill/SKILL.md), [agent-harness](https://github.com/borghei/Claude-Skills/blob/main/engineering/agent-harness/SKILL.md), [cloud-security](https://github.com/borghei/Claude-Skills/blob/main/engineering/cloud-security/SKILL.md)
- Project Management: [meeting-analyzer](https://github.com/borghei/Claude-Skills/blob/main/project-management/meeting-analyzer/SKILL.md), [team-communications](https://github.com/borghei/Claude-Skills/blob/main/project-management/team-communications/SKILL.md)
- Personal Productivity: [capture](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/capture/SKILL.md), [deep-work](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/deep-work/SKILL.md), [reflect](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/reflect/SKILL.md)
- Data & Analytics: [statistical-analyst](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/statistical-analyst/SKILL.md)

---

## May 2026 Tier-3 Additions (12 new PM skills)

Atomic PM skills covering classic strategy frameworks, GTM, and execution. Adds two new PM subfolders.

### Strategy frameworks — `project-management/strategy-frameworks/` (+5)
- [business-model-canvas](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/business-model-canvas/SKILL.md) — Osterwalder 9-block + cross-block coherence validator (1 tool)
- [lean-canvas](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/lean-canvas/SKILL.md) — Ash Maurya startup canvas + unfair-advantage discipline (1 tool)
- [swot-analysis](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/swot-analysis/SKILL.md) — SWOT + TOWS matrix + evidence audit (1 tool)
- [porters-five-forces](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/porters-five-forces/SKILL.md) — Industry analysis + strategy translation (1 tool)
- [ansoff-matrix](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/ansoff-matrix/SKILL.md) — Growth quadrants + stage-appropriate investment mix (1 tool)

### Go-to-market — `project-management/gtm/` (+2)
- [gtm-strategy](https://github.com/borghei/Claude-Skills/blob/main/project-management/gtm/gtm-strategy/SKILL.md) — ICP × motion × channels × messaging + T-90 → T+90 sequence (1 tool)
- [ideal-customer-profile](https://github.com/borghei/Claude-Skills/blob/main/project-management/gtm/ideal-customer-profile/SKILL.md) — 8-dimension ICP + qualification rubric + scoring (1 tool, 2 modes)

### Discovery additions (+2)
- [opportunity-solution-tree](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/opportunity-solution-tree/SKILL.md) — Teresa Torres OST: outcome → opportunity → solution → test (1 tool)
- [metrics-dashboard](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/metrics-dashboard/SKILL.md) — NS + inputs + guardrails + operational; anti-vanity audit (1 tool)

### Execution additions (+3)
- [stakeholder-map](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/stakeholder-map/SKILL.md) — Power × Interest 2x2 + DACI + blocker conversion plans (1 tool)
- [test-scenarios](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/test-scenarios/SKILL.md) — 7-category coverage (happy / edge / error / empty / concurrent / a11y / security) (1 tool)
- [sprint-plan](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/sprint-plan/SKILL.md) — Capacity math + commit/stretch discipline + DoD audit (1 tool)

**Tier 3 totals:** 12 skills · 12 stdlib Python validators · 24 reference docs · ~12K lines

---

## May 2026 Tier-2 Additions (14 new skills)

### C-Level Advisory (+5)
- [chief-ai-officer-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/chief-ai-officer-advisor/SKILL.md) — AI strategy, governance, risk register, investment planner, maturity assessor (3 tools)
- [chief-data-officer-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/chief-data-officer-advisor/SKILL.md) — Data strategy, governance audit (DAMA-DMBOK), platform evaluator, maturity assessor (3 tools)
- [chief-customer-officer-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/chief-customer-officer-advisor/SKILL.md) — CX strategy, churn intervention planner, VoC program designer, CX maturity scorer (3 tools)
- [general-counsel-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/general-counsel-advisor/SKILL.md) — Legal risk register, contract portfolio analyzer, regulatory calendar generator (3 tools)
- [vpe-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/vpe-advisor/SKILL.md) — Engineering org health scorer, DORA/DevEx productivity dashboard, capacity planner (3 tools)

### Product Team (+5)
- [product-analytics](https://github.com/borghei/Claude-Skills/blob/main/product-team/product-analytics/SKILL.md) — Metric tree designer, event taxonomy auditor, retention cohort analyzer (3 tools)
- [apple-hig-expert](https://github.com/borghei/Claude-Skills/blob/main/product-team/apple-hig-expert/SKILL.md) — HIG compliance checker, component pattern lookup, accessibility auditor (3 tools)
- [research-summarizer](https://github.com/borghei/Claude-Skills/blob/main/product-team/research-summarizer/SKILL.md) — Synthesis organizer, insight quality scorer, findings brief generator (3 tools)
- [spec-to-repo](https://github.com/borghei/Claude-Skills/blob/main/product-team/spec-to-repo/SKILL.md) — PRD-to-tickets decomposer, branch-naming validator, PR scope analyzer (3 tools)
- [roadmap-communicator](https://github.com/borghei/Claude-Skills/blob/main/product-team/roadmap-communicator/SKILL.md) — Audience translator, confidence band generator, roadmap diff reporter (3 tools)

### Research — NEW DOMAIN (+4)
- [litreview](https://github.com/borghei/Claude-Skills/blob/main/research/litreview/SKILL.md) — Search strategy builder (PRISMA-aligned), source quality scorer, thematic synthesis builder (3 tools)
- [grants](https://github.com/borghei/Claude-Skills/blob/main/research/grants/SKILL.md) — Funder fit scorer, proposal structure validator (NIH/NSF/SBIR/foundation/DARPA), budget realism checker (3 tools)
- [patent](https://github.com/borghei/Claude-Skills/blob/main/research/patent/SKILL.md) — Prior-art search planner, claim landscape mapper, patentability scorer (5-dim) (3 tools)
- [dossier](https://github.com/borghei/Claude-Skills/blob/main/research/dossier/SKILL.md) — Dossier outline generator, source triangulation validator (Admiralty Code), fact/inference separator (3 tools)

**Tier 2 totals:** 14 skills · 42 stdlib Python scripts · 42 reference docs · ~24K lines

---

## Apr 2026 Tier-1 Additions (17 new skills)

### Engineering (+6)
- [feature-flags-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/feature-flags-architect/SKILL.md) — Flag types, rollout playbooks, kill switches, debt cleanup (3 tools)
- [chaos-engineering](https://github.com/borghei/Claude-Skills/blob/main/engineering/chaos-engineering/SKILL.md) — Hypothesis-driven fault injection; gameday playbooks; maturity model (3 tools)
- [kubernetes-operator](https://github.com/borghei/Claude-Skills/blob/main/engineering/kubernetes-operator/SKILL.md) — Operator pattern, CRDs, reconciliation, finalizers (3 tools)
- [azure-cloud-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/azure-cloud-architect/SKILL.md) — Azure-specific service selection, WAF, cost (3 tools)
- [gcp-cloud-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/gcp-cloud-architect/SKILL.md) — GCP-specific service selection, CAF, cost (3 tools)
- [data-quality-auditor](https://github.com/borghei/Claude-Skills/blob/main/engineering/data-quality-auditor/SKILL.md) — DQ dimensions, check catalog, incident response (3 tools)

### Business & Growth — Commercial mechanics (+4)
- [deal-desk](https://github.com/borghei/Claude-Skills/blob/main/business-growth/deal-desk/SKILL.md) — Charter, approval matrix, packet, velocity (3 tools)
- [channel-economics](https://github.com/borghei/Claude-Skills/blob/main/business-growth/channel-economics/SKILL.md) — Channel models, TCO, tier economics, mix (3 tools)
- [partnerships-architect](https://github.com/borghei/Claude-Skills/blob/main/business-growth/partnerships-architect/SKILL.md) — Partnership types, deal structures, eval, ROI (3 tools)
- [commercial-policy](https://github.com/borghei/Claude-Skills/blob/main/business-growth/commercial-policy/SKILL.md) — Policy charter, compliance, deviation, generator (3 tools)

### RA/QM — Audit-prep playbooks (+6, new `audit-prep/` subfolder)
- [soc2-audit-prep](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/soc2-audit-prep/SKILL.md) — 4/8/12-week SOC 2 sprint (2 tools)
- [gdpr-audit-prep](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/gdpr-audit-prep/SKILL.md) — DPA inquiry + customer audit response (2 tools)
- [fda-qsr-audit-prep](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/fda-qsr-audit-prep/SKILL.md) — 21 CFR 820 / QMSR + 483/WL response (2 tools)
- [ai-act-readiness](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/ai-act-readiness/SKILL.md) — EU AI Act conformity prep + GPAI obligations (2 tools)
- [aims-audit](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/aims-audit/SKILL.md) — ISO 42001 AIMS certification prep (2 tools)
- [compliance-readiness](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/compliance-readiness/SKILL.md) — Multi-framework orchestrator with shared evidence (3 tools)

### Marketing (+1)
- [aeo](https://github.com/borghei/Claude-Skills/blob/main/marketing/aeo/SKILL.md) — Answer Engine Optimization for LLM citation (ChatGPT/Claude/Gemini) (3 tools)

---

## Engineering (100)

Core software engineering expertise with Python automation tools.

### Core Engineering (28)

| Skill | Description | Tools |
|-------|-------------|-------|
| [senior-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-architect/SKILL.md) | System design, distributed systems, architectural patterns | 2 |
| [senior-frontend](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-frontend/SKILL.md) | Next 16 / Vite 8 project and component scaffolds that build and lint clean, plus a framework-aware bundle analyzer | 3 |
| [senior-backend](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-backend/SKILL.md) | API design, microservices, databases, caching, queues | 2 |
| [senior-fullstack](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-fullstack/SKILL.md) | React, Node.js, databases, API design, system architecture | 3 |
| [senior-qa](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-qa/SKILL.md) | Test strategy, automation frameworks, performance testing | 2 |
| [senior-devops](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-devops/SKILL.md) | Docker, Kubernetes, Terraform, CI/CD, monitoring, SRE | 2 |
| [senior-secops](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-secops/SKILL.md) | Security operations, vulnerability management, incident response | 2 |
| [senior-security](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-security/SKILL.md) | OWASP, threat modeling, penetration testing, compliance | 2 |
| [senior-mobile](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-mobile/SKILL.md) | React Native, iOS, Android, cross-platform, app store | 3 |
| [senior-cloud-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-cloud-architect/SKILL.md) | AWS, GCP, Azure, multi-cloud, cost optimization | - |
| [senior-data-scientist](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-data-scientist/SKILL.md) | A/B testing, statistical analysis, feature engineering | 3 |
| [senior-data-engineer](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-data-engineer/SKILL.md) | Airflow, Spark, data pipelines, warehousing | 3 |
| [senior-ml-engineer](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-ml-engineer/SKILL.md) | ML pipelines, model deployment, MLOps, RAG systems | 3 |
| [senior-prompt-engineer](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-prompt-engineer/SKILL.md) | Prompt optimization, LLM evaluation, agents | 3 |
| [senior-computer-vision](https://github.com/borghei/Claude-Skills/blob/main/engineering/senior-computer-vision/SKILL.md) | Object detection, image segmentation, model training | 3 |
| [aws-solution-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/aws-solution-architect/SKILL.md) | Serverless patterns, CloudFormation, cost optimization | 2 |
| [code-reviewer](https://github.com/borghei/Claude-Skills/blob/main/engineering/code-reviewer/SKILL.md) | PR analysis, code quality checking, review automation | 2 |
| [incident-commander](https://github.com/borghei/Claude-Skills/blob/main/engineering/incident-commander/SKILL.md) | Incident response, severity classification, RCA | 3 |
| [ms365-tenant-manager](https://github.com/borghei/Claude-Skills/blob/main/engineering/ms365-tenant-manager/SKILL.md) | Office 365/Azure AD administration | 2 |
| [tdd-guide](https://github.com/borghei/Claude-Skills/blob/main/engineering/tdd-guide/SKILL.md) | Test-driven development workflow | 2 |
| [tech-stack-evaluator](https://github.com/borghei/Claude-Skills/blob/main/engineering/tech-stack-evaluator/SKILL.md) | Framework comparison, TCO analysis | 2 |
| [claude-code-mastery](https://github.com/borghei/Claude-Skills/blob/main/engineering/claude-code-mastery/SKILL.md) | CLAUDE.md optimization, skill authoring, subagents, hooks | 3 |
| [codex-cli-specialist](https://github.com/borghei/Claude-Skills/blob/main/engineering/codex-cli-specialist/SKILL.md) | Cross-platform skill authoring, Codex CLI, conversion tools | 3 |
| [devops-workflow-engineer](https://github.com/borghei/Claude-Skills/blob/main/engineering/devops-workflow-engineer/SKILL.md) | GitHub Actions, CI/CD pipelines, deployment strategies | 3 |
| [qa-browser-automation](https://github.com/borghei/Claude-Skills/blob/main/engineering/qa-browser-automation/SKILL.md) | 11-phase browser QA, health scoring, WCAG audit, visual regression | 4 |
| [release-orchestrator](https://github.com/borghei/Claude-Skills/blob/main/engineering/release-orchestrator/SKILL.md) | Release pipeline, pre-flight checks, versioning, readiness scoring | 4 |
| [doc-drift-detector](https://github.com/borghei/Claude-Skills/blob/main/engineering/doc-drift-detector/SKILL.md) | Documentation drift analysis, staleness scoring, API doc validation | 4 |
| [design-auditor](https://github.com/borghei/Claude-Skills/blob/main/engineering/design-auditor/SKILL.md) | Grades a UI: 12-category score, AI-slop scan, token compliance with file:line, WCAG 2.2 contrast; hands fixes to interface-refinement | 10 |

### Advanced Engineering (32)

Enterprise-grade skills with sophisticated analysis tooling.

| Skill | Description | Tools |
|-------|-------------|-------|
| [agent-designer](https://github.com/borghei/Claude-Skills/blob/main/engineering/agent-designer/SKILL.md) | Multi-agent architecture, tool schema generation | 3 |
| [api-design-reviewer](https://github.com/borghei/Claude-Skills/blob/main/engineering/api-design-reviewer/SKILL.md) | REST API linting, breaking change detection, scoring | 3 |
| [database-designer](https://github.com/borghei/Claude-Skills/blob/main/engineering/database-designer/SKILL.md) | Schema analysis, ERD generation, index optimization | 3 |
| [dependency-auditor](https://github.com/borghei/Claude-Skills/blob/main/engineering/dependency-auditor/SKILL.md) | Multi-language dependency scanning, license compliance | 3 |
| [interview-system-designer](https://github.com/borghei/Claude-Skills/blob/main/engineering/interview-system-designer/SKILL.md) | Interview loop design, question banks, calibration | 3 |
| [migration-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/migration-architect/SKILL.md) | Zero-downtime migration planning, rollback strategies | 3 |
| [observability-designer](https://github.com/borghei/Claude-Skills/blob/main/engineering/observability-designer/SKILL.md) | SLO design, alert optimization, dashboard generation | 3 |
| [rag-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/rag-architect/SKILL.md) | RAG pipeline building, chunking optimization | 3 |
| [release-manager](https://github.com/borghei/Claude-Skills/blob/main/engineering/release-manager/SKILL.md) | Automated changelog, semantic versioning | 3 |
| [skill-tester](https://github.com/borghei/Claude-Skills/blob/main/engineering/skill-tester/SKILL.md) | Meta-skill validator, quality scoring | 3 |
| [tech-debt-tracker](https://github.com/borghei/Claude-Skills/blob/main/engineering/tech-debt-tracker/SKILL.md) | AST parsing, debt prioritization, trend analysis | 3 |
| [agent-protocol](https://github.com/borghei/Claude-Skills/blob/main/engineering/agent-protocol/SKILL.md) | AI agent communication protocols, MCP, A2A, tool schemas | - |
| [agent-workflow-designer](https://github.com/borghei/Claude-Skills/blob/main/engineering/agent-workflow-designer/SKILL.md) | Multi-agent orchestration, workflow DAGs, agent routing | - |
| [api-test-suite-builder](https://github.com/borghei/Claude-Skills/blob/main/engineering/api-test-suite-builder/SKILL.md) | API testing frameworks, contract testing, load testing | - |
| [ci-cd-pipeline-builder](https://github.com/borghei/Claude-Skills/blob/main/engineering/ci-cd-pipeline-builder/SKILL.md) | CI/CD design, GitHub Actions, GitLab CI, deployment strategies | - |
| [codebase-onboarding](https://github.com/borghei/Claude-Skills/blob/main/engineering/codebase-onboarding/SKILL.md) | New developer onboarding, codebase docs, architecture guides | - |
| [database-schema-designer](https://github.com/borghei/Claude-Skills/blob/main/engineering/database-schema-designer/SKILL.md) | Schema design, normalization, migration planning, ERD | - |
| [env-secrets-manager](https://github.com/borghei/Claude-Skills/blob/main/engineering/env-secrets-manager/SKILL.md) | Secrets management, .env security, Vault, rotation policies | - |
| [git-worktree-manager](https://github.com/borghei/Claude-Skills/blob/main/engineering/git-worktree-manager/SKILL.md) | Git worktree workflows, parallel development, branches | - |
| [mcp-server-builder](https://github.com/borghei/Claude-Skills/blob/main/engineering/mcp-server-builder/SKILL.md) | MCP server development, tool definition, transport protocols | - |
| [monorepo-navigator](https://github.com/borghei/Claude-Skills/blob/main/engineering/monorepo-navigator/SKILL.md) | Monorepo tooling, workspace management, build caching | - |
| [performance-profiler](https://github.com/borghei/Claude-Skills/blob/main/engineering/performance-profiler/SKILL.md) | Performance analysis, flame graphs, memory profiling | - |
| [playwright-pro](https://github.com/borghei/Claude-Skills/blob/main/engineering/playwright-pro/SKILL.md) | E2E testing with Playwright, page objects, CI integration | - |
| [changelog-generator](https://github.com/borghei/Claude-Skills/blob/main/engineering/changelog-generator/SKILL.md) | Automated changelogs, conventional commits, release notes | - |
| [pr-review-expert](https://github.com/borghei/Claude-Skills/blob/main/engineering/pr-review-expert/SKILL.md) | PR review best practices, automated checks, checklists | - |
| [runbook-generator](https://github.com/borghei/Claude-Skills/blob/main/engineering/runbook-generator/SKILL.md) | Operational runbooks, incident procedures, automation | - |
| [saas-scaffolder](https://github.com/borghei/Claude-Skills/blob/main/engineering/saas-scaffolder/SKILL.md) | SaaS boilerplate, auth, billing, multi-tenancy | - |
| [skill-security-auditor](https://github.com/borghei/Claude-Skills/blob/main/engineering/skill-security-auditor/SKILL.md) | Security audit for AI skills, prompt injection detection | - |
| [context-engine](https://github.com/borghei/Claude-Skills/blob/main/engineering/context-engine/SKILL.md) | Context management for AI agents, memory systems | - |
| [self-improving-agent](https://github.com/borghei/Claude-Skills/blob/main/engineering/self-improving-agent/SKILL.md) | Self-improving AI patterns, feedback loops, metrics | - |
| [prompt-engineer-toolkit](https://github.com/borghei/Claude-Skills/blob/main/engineering/prompt-engineer-toolkit/SKILL.md) | Prompt engineering frameworks, evaluation, optimization | - |
| [stripe-integration-expert](https://github.com/borghei/Claude-Skills/blob/main/engineering/stripe-integration-expert/SKILL.md) | Stripe API, payment flows, subscriptions, webhooks | - |

### Cloud, Infrastructure & Reliability (8)

| Skill | Description | Tools |
|-------|-------------|-------|
| [azure-cloud-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/azure-cloud-architect/SKILL.md) | Azure service selection, Well-Architected Framework, cost | 3 |
| [gcp-cloud-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/gcp-cloud-architect/SKILL.md) | GCP service selection, Cloud Adoption Framework, cost | 3 |
| [kubernetes-operator](https://github.com/borghei/Claude-Skills/blob/main/engineering/kubernetes-operator/SKILL.md) | Operator pattern, CRDs, reconciliation, finalizers | 3 |
| [helm-chart-builder](https://github.com/borghei/Claude-Skills/blob/main/engineering/helm-chart-builder/SKILL.md) | Helm chart analysis, values validation, dependency audit | 2 |
| [terraform-patterns](https://github.com/borghei/Claude-Skills/blob/main/engineering/terraform-patterns/SKILL.md) | Terraform module analysis, IaC misconfiguration scanning | 2 |
| [docker-development](https://github.com/borghei/Claude-Skills/blob/main/engineering/docker-development/SKILL.md) | Dockerfile analysis, layer optimization, compose validation | 2 |
| [chaos-engineering](https://github.com/borghei/Claude-Skills/blob/main/engineering/chaos-engineering/SKILL.md) | Hypothesis-driven fault injection, gameday playbooks, maturity model | 3 |
| [secrets-vault-manager](https://github.com/borghei/Claude-Skills/blob/main/engineering/secrets-vault-manager/SKILL.md) | Vault configuration, secret rotation planning, audit log analysis | 3 |

### Security & Threat (5)

| Skill | Description | Tools |
|-------|-------------|-------|
| [security-audit](https://github.com/borghei/Claude-Skills/blob/main/engineering/security-audit/SKILL.md) | Multi-agent source audit: coverage ledger, independent verification, validated findings | 6 |
| [cloud-security](https://github.com/borghei/Claude-Skills/blob/main/engineering/cloud-security/SKILL.md) | AWS/Azure/GCP posture: IAM least privilege, exposure, encryption, logging | 4 |
| [ai-security](https://github.com/borghei/Claude-Skills/blob/main/engineering/ai-security/SKILL.md) | AI/ML pipeline security, prompt injection, data poisoning risk | 1 |
| [red-team](https://github.com/borghei/Claude-Skills/blob/main/engineering/red-team/SKILL.md) | Engagement scoping, rules of engagement, adversary simulation planning | 1 |
| [threat-detection](https://github.com/borghei/Claude-Skills/blob/main/engineering/threat-detection/SKILL.md) | Log threat analysis, brute force and injection detection, access anomalies | 1 |

### Data & Databases (3)

| Skill | Description | Tools |
|-------|-------------|-------|
| [sql-database-assistant](https://github.com/borghei/Claude-Skills/blob/main/engineering/sql-database-assistant/SKILL.md) | Query optimization, schema exploration, migration SQL generation | 3 |
| [snowflake-development](https://github.com/borghei/Claude-Skills/blob/main/engineering/snowflake-development/SKILL.md) | Snowflake query performance, warehouse sizing, cost troubleshooting | 1 |
| [data-quality-auditor](https://github.com/borghei/Claude-Skills/blob/main/engineering/data-quality-auditor/SKILL.md) | DQ dimensions, check catalog, incident response | 3 |

### AI Systems, Agents & LLM Ops (8)

| Skill | Description | Tools |
|-------|-------------|-------|
| [agenthub](https://github.com/borghei/Claude-Skills/blob/main/engineering/agenthub/SKILL.md) | Multi-agent DAG orchestration, agent spawning, output merging | 4 |
| [agent-harness](https://github.com/borghei/Claude-Skills/blob/main/engineering/agent-harness/SKILL.md) | Agent eval harness: scenario suites, deterministic replay, regression diffing | 2 |
| [agentic-evaluation-framework](https://github.com/borghei/Claude-Skills/blob/main/engineering/agentic-evaluation-framework/SKILL.md) | LLM-as-judge, eval rubrics, pairwise comparison, agent quality | 2 |
| [extended-thinking-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/extended-thinking-architect/SKILL.md) | Reasoning effort, thinking budgets, reasoning-vs-cost tuning | 2 |
| [batch-api-orchestrator](https://github.com/borghei/Claude-Skills/blob/main/engineering/batch-api-orchestrator/SKILL.md) | Batch vs realtime cost modelling, bulk LLM job design | 2 |
| [llm-cost-optimizer](https://github.com/borghei/Claude-Skills/blob/main/engineering/llm-cost-optimizer/SKILL.md) | Token counting, prompt cost estimation, model pricing comparison | 3 |
| [computer-use-automation](https://github.com/borghei/Claude-Skills/blob/main/engineering/computer-use-automation/SKILL.md) | Computer-use agents, screenshot-driven actions, GUI vs API tradeoffs | 2 |
| [prompt-governance](https://github.com/borghei/Claude-Skills/blob/main/engineering/prompt-governance/SKILL.md) | Prompt catalog, versioning, injection audit, quality and compliance review | 2 |

### Developer Workflow & Quality (16)

| Skill | Description | Tools |
|-------|-------------|-------|
| [marketing-site-builder](https://github.com/borghei/Claude-Skills/blob/main/engineering/marketing-site-builder/SKILL.md) ★ NEW | Company and product sites that don't look generic: one system, copy voice, section rhythm, static finish gate | 7 |
| [interface-refinement](https://github.com/borghei/Claude-Skills/blob/main/engineering/interface-refinement/SKILL.md) ★ NEW | Refine an existing UI with named commands (critique, polish, distill, harden…) and a 54-rule generic-design detector | 10 |
| [bug-diagnosis](https://github.com/borghei/Claude-Skills/blob/main/engineering/bug-diagnosis/SKILL.md) ★ NEW | Hard-bug root cause: pass/fail repro, ranked falsifiable hypotheses, bisection, log redaction | 2 |
| [deep-module-design](https://github.com/borghei/Claude-Skills/blob/main/engineering/deep-module-design/SKILL.md) ★ NEW | Small-interface deep modules; ranks shallow, pass-through and leaky code for deepening | 2 |
| [domain-modeling](https://github.com/borghei/Claude-Skills/blob/main/engineering/domain-modeling/SKILL.md) ★ NEW | Project glossary, banned-synonym scan, lightweight decision records | 3 |
| [pr-description-writer](https://github.com/borghei/Claude-Skills/blob/main/engineering/pr-description-writer/SKILL.md) ★ NEW | PR bodies with evidence, verification steps and a one-way/two-way merge-risk call | 2 |
| [git-guardrails](https://github.com/borghei/Claude-Skills/blob/main/engineering/git-guardrails/SKILL.md) ★ NEW | Hook that blocks destructive git commands before an AI agent runs them | 2 |
| [human-step-wizard](https://github.com/borghei/Claude-Skills/blob/main/engineering/human-step-wizard/SKILL.md) ★ NEW | Interactive, resumable bash wizard for steps only a person can do | 2 |
| [write-a-skill](https://github.com/borghei/Claude-Skills/blob/main/engineering/write-a-skill/SKILL.md) | Author, lint, and publish skill packages against the authoring standard | 4 |
| [spec-driven-workflow](https://github.com/borghei/Claude-Skills/blob/main/engineering/spec-driven-workflow/SKILL.md) | Executable specs, traceable requirement IDs, merge-time coverage gates | 3 |
| [code-tour](https://github.com/borghei/Claude-Skills/blob/main/engineering/code-tour/SKILL.md) | Ordered annotated codebase tours with anchors that resist rot | 3 |
| [focused-fix](https://github.com/borghei/Claude-Skills/blob/main/engineering/focused-fix/SKILL.md) | Minimal-blast-radius bugfixes, change scope analysis | 1 |
| [feature-flags-architect](https://github.com/borghei/Claude-Skills/blob/main/engineering/feature-flags-architect/SKILL.md) | Flag types, rollout playbooks, kill switches, debt cleanup | 3 |
| [a11y-audit](https://github.com/borghei/Claude-Skills/blob/main/engineering/a11y-audit/SKILL.md) | WCAG compliance scanning, HTML a11y violations, color contrast | 2 |
| [browser-automation](https://github.com/borghei/Claude-Skills/blob/main/engineering/browser-automation/SKILL.md) | Web automation scripts, scraping, form filling, detection checks | 3 |
| [google-workspace-cli](https://github.com/borghei/Claude-Skills/blob/main/engineering/google-workspace-cli/SKILL.md) | Google Workspace audit, security settings, admin configuration review | 3 |

## C-Level Advisory (31)

Strategic decision-making for executive leadership.

| Skill | Description | Tools |
|-------|-------------|-------|
| [ceo-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/ceo-advisor/SKILL.md) | Strategic planning, board governance, investor relations, M&A | 2 |
| [cto-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/cto-advisor/SKILL.md) | Technical strategy, architecture decisions, engineering leadership | 2 |
| [cfo-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/cfo-advisor/SKILL.md) | Financial planning, fundraising, unit economics, treasury | - |
| [cmo-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/cmo-advisor/SKILL.md) | Brand strategy, demand generation, marketing leadership | - |
| [coo-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/coo-advisor/SKILL.md) | Operations strategy, process optimization, scaling | - |
| [chief-of-staff](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/chief-of-staff/SKILL.md) | Executive operations, cross-functional alignment, strategic initiatives | - |
| [chro-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/chro-advisor/SKILL.md) | People strategy, org design, compensation, workforce planning | - |
| [ciso-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/ciso-advisor/SKILL.md) | Security strategy, risk quantification, compliance roadmap | - |
| [cpo-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/cpo-advisor/SKILL.md) | Product strategy, portfolio management, product-market fit | - |
| [cro-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/cro-advisor/SKILL.md) | Revenue strategy, sales/CS alignment, NRR optimization | - |
| [culture-architect](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/culture-architect/SKILL.md) | Company culture design, values, engagement, remote culture | - |
| [decision-logger](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/decision-logger/SKILL.md) | Decision documentation, ADRs, decision frameworks | - |
| [executive-mentor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/executive-mentor/SKILL.md) | Executive coaching, leadership development, board prep | - |
| [founder-coach](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/founder-coach/SKILL.md) | Founder coaching, fundraising, pivots, co-founder dynamics | - |
| [org-health-diagnostic](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/org-health-diagnostic/SKILL.md) | Organization assessment, health scoring, alignment analysis | - |
| [board-deck-builder](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/board-deck-builder/SKILL.md) | Board presentation design, investor updates, narrative structure | - |
| [board-meeting](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/board-meeting/SKILL.md) | Board meeting facilitation, agenda, minutes, governance | - |
| [change-management](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/change-management/SKILL.md) | Organizational change, ADKAR, Kotter's 8 steps, transformation | - |
| [company-os](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/company-os/SKILL.md) | Operating system for companies, cadences, OKRs, rituals | - |
| [competitive-intel](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/competitive-intel/SKILL.md) | Competitive analysis, battlecards, market intelligence | - |
| [intl-expansion](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/intl-expansion/SKILL.md) | International expansion, market entry, localization | - |
| [ma-playbook](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/ma-playbook/SKILL.md) | M&A strategy, due diligence, integration playbook | - |
| [strategic-alignment](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/strategic-alignment/SKILL.md) | Strategy alignment, OKR cascade, cross-functional sync | - |
| [internal-narrative](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/internal-narrative/SKILL.md) | Internal communications, all-hands, company narratives | - |
| [scenario-war-room](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/scenario-war-room/SKILL.md) | Scenario planning, war gaming, crisis simulation | - |
| [cs-onboard](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/cs-onboard/SKILL.md) | C-suite onboarding, first 90 days, stakeholder mapping | - |
| [chief-ai-officer-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/chief-ai-officer-advisor/SKILL.md) | AI strategy, governance, risk register, investment planning, maturity | 3 |
| [chief-data-officer-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/chief-data-officer-advisor/SKILL.md) | Data strategy, DAMA-DMBOK governance audit, platform evaluation | 3 |
| [chief-customer-officer-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/chief-customer-officer-advisor/SKILL.md) | CX strategy, churn intervention, VoC program design, CX maturity | 3 |
| [general-counsel-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/general-counsel-advisor/SKILL.md) | Legal risk register, contract portfolio analysis, regulatory calendar | 3 |
| [vpe-advisor](https://github.com/borghei/Claude-Skills/blob/main/c-level-advisor/vpe-advisor/SKILL.md) | Engineering org health, DORA/DevEx dashboards, capacity planning | 3 |

## Marketing (46)

Data-driven marketing with Python automation tools.

| Skill | Description | Tools |
|-------|-------------|-------|
| [content-creator](https://github.com/borghei/Claude-Skills/blob/main/marketing/content-creator/SKILL.md) | Brand voice analyzer, SEO optimizer, content frameworks | 2 |
| [marketing-demand-acquisition](https://github.com/borghei/Claude-Skills/blob/main/marketing/marketing-demand-acquisition/SKILL.md) | Demand gen, paid media, SEO, partnerships | 1 |
| [marketing-strategy-pmm](https://github.com/borghei/Claude-Skills/blob/main/marketing/marketing-strategy-pmm/SKILL.md) | Positioning, GTM, competitive intelligence | - |
| [app-store-optimization](https://github.com/borghei/Claude-Skills/blob/main/marketing/app-store-optimization/SKILL.md) | ASO for iOS & Android | - |
| [campaign-analytics](https://github.com/borghei/Claude-Skills/blob/main/marketing/campaign-analytics/SKILL.md) | Multi-touch attribution, funnel analysis, ROI | 3 |
| [social-media-analyzer](https://github.com/borghei/Claude-Skills/blob/main/marketing/social-media-analyzer/SKILL.md) | Social media performance tracking, engagement metrics | - |
| [brand-strategist](https://github.com/borghei/Claude-Skills/blob/main/marketing/brand-strategist/SKILL.md) | Brand positioning, identity systems, brand architecture | - |
| [growth-marketer](https://github.com/borghei/Claude-Skills/blob/main/marketing/growth-marketer/SKILL.md) | Experimentation, funnel optimization, viral loops, retention | - |
| [marketing-analyst](https://github.com/borghei/Claude-Skills/blob/main/marketing/marketing-analyst/SKILL.md) | Attribution modeling, ROI analysis, campaign optimization | - |
| [seo-specialist](https://github.com/borghei/Claude-Skills/blob/main/marketing/seo-specialist/SKILL.md) | Technical SEO, keyword research, link building, analytics | - |
| [ad-creative](https://github.com/borghei/Claude-Skills/blob/main/marketing/ad-creative/SKILL.md) | Ad creative design, A/B testing, platform-specific formats | - |
| [ai-seo](https://github.com/borghei/Claude-Skills/blob/main/marketing/ai-seo/SKILL.md) | AI-powered SEO, SGE optimization, semantic search | - |
| [brand-guidelines](https://github.com/borghei/Claude-Skills/blob/main/marketing/brand-guidelines/SKILL.md) | Brand identity systems, style guides, voice & tone | - |
| [cold-email](https://github.com/borghei/Claude-Skills/blob/main/marketing/cold-email/SKILL.md) | Cold outreach, personalization, sequences, deliverability | - |
| [content-humanizer](https://github.com/borghei/Claude-Skills/blob/main/marketing/content-humanizer/SKILL.md) | Natural writing patterns, AI detection avoidance, authenticity | - |
| [content-production](https://github.com/borghei/Claude-Skills/blob/main/marketing/content-production/SKILL.md) | Content ops, editorial calendar, workflow management | - |
| [content-strategy](https://github.com/borghei/Claude-Skills/blob/main/marketing/content-strategy/SKILL.md) | Content pillars, audience research, funnel mapping | - |
| [copywriting](https://github.com/borghei/Claude-Skills/blob/main/marketing/copywriting/SKILL.md) | Persuasive writing, PAS, AIDA, BAB frameworks, review mining into a message map | - |
| [copy-editing](https://github.com/borghei/Claude-Skills/blob/main/marketing/copy-editing/SKILL.md) | Style consistency, grammar, editorial standards | - |
| [landing-page-generator](https://github.com/borghei/Claude-Skills/blob/main/marketing/landing-page-generator/SKILL.md) | Landing page design, conversion optimization, CTA strategy | - |
| [marketing-context](https://github.com/borghei/Claude-Skills/blob/main/marketing/marketing-context/SKILL.md) | Market research, customer insights, positioning context | - |
| [marketing-ideas](https://github.com/borghei/Claude-Skills/blob/main/marketing/marketing-ideas/SKILL.md) | Campaign ideation, creative brainstorming, trend analysis | - |
| [marketing-ops](https://github.com/borghei/Claude-Skills/blob/main/marketing/marketing-ops/SKILL.md) | Marketing automation, MarTech stack, data management | - |
| [marketing-psychology](https://github.com/borghei/Claude-Skills/blob/main/marketing/marketing-psychology/SKILL.md) | Behavioral psychology, cognitive biases, persuasion | - |
| [paid-ads](https://github.com/borghei/Claude-Skills/blob/main/marketing/paid-ads/SKILL.md) | PPC campaigns, Google/Meta/LinkedIn Ads, budget optimization, LinkedIn Ads checker | - |
| [social-content](https://github.com/borghei/Claude-Skills/blob/main/marketing/social-content/SKILL.md) | Social media content creation, platform-specific formats | - |
| [programmatic-seo](https://github.com/borghei/Claude-Skills/blob/main/marketing/programmatic-seo/SKILL.md) | Programmatic page generation, template-based SEO at scale | - |
| [schema-markup](https://github.com/borghei/Claude-Skills/blob/main/marketing/schema-markup/SKILL.md) | Structured data, JSON-LD, rich snippets, Knowledge Graph | - |
| [seo-audit](https://github.com/borghei/Claude-Skills/blob/main/marketing/seo-audit/SKILL.md) | Technical SEO audits, Core Web Vitals, crawl analysis | - |
| [site-architecture](https://github.com/borghei/Claude-Skills/blob/main/marketing/site-architecture/SKILL.md) | Information architecture, URL structure, internal linking | - |
| [analytics-tracking](https://github.com/borghei/Claude-Skills/blob/main/marketing/analytics-tracking/SKILL.md) | GTM, event tracking, conversion tracking, GA4 | - |
| [email-sequence](https://github.com/borghei/Claude-Skills/blob/main/marketing/email-sequence/SKILL.md) | Email automation, drip campaigns, nurture flows | - |
| [email-template-builder](https://github.com/borghei/Claude-Skills/blob/main/marketing/email-template-builder/SKILL.md) | Email HTML templates, responsive design, deliverability | - |
| [social-media-manager](https://github.com/borghei/Claude-Skills/blob/main/marketing/social-media-manager/SKILL.md) | Social media management, scheduling, community management | - |
| [launch-strategy](https://github.com/borghei/Claude-Skills/blob/main/marketing/launch-strategy/SKILL.md) | Product launch playbooks, pre/post-launch analysis | - |
| [aeo](https://github.com/borghei/Claude-Skills/blob/main/marketing/aeo/SKILL.md) | Answer Engine Optimization for LLM citation and AI-assistant answers | 3 |
| [ab-test-setup](https://github.com/borghei/Claude-Skills/blob/main/marketing/ab-test-setup/SKILL.md) | Sample size, test duration, significance for conversion experiments | 3 |
| [video-content-strategist](https://github.com/borghei/Claude-Skills/blob/main/marketing/video-content-strategist/SKILL.md) | Video calendars, video SEO, thumbnail and title optimization | 3 |
| [x-twitter-growth](https://github.com/borghei/Claude-Skills/blob/main/marketing/x-twitter-growth/SKILL.md) | Tweet analysis, thread building, posting schedule, follower growth | 3 |
| [ai-content-disclosure](https://github.com/borghei/Claude-Skills/blob/main/marketing/ai-content-disclosure/SKILL.md) ★ NEW | AI-content and review disclosure checks: EU AI Act Art. 50, FTC reviews rule, platform AI labels | 2 |
| [conversational-ads](https://github.com/borghei/Claude-Skills/blob/main/marketing/conversational-ads/SKILL.md) ★ NEW | Ads in ChatGPT, Google AI Overviews / AI Mode and Copilot: placement mix, holdout tests, copy linting | 2 |
| [case-study-writer](https://github.com/borghei/Claude-Skills/blob/main/marketing/case-study-writer/SKILL.md) | Case-study scaffold from interview notes and metrics; proof checker that traces every number and quote in a draft to evidence | 2 |
| [local-seo](https://github.com/borghei/Claude-Skills/blob/main/marketing/local-seo/SKILL.md) | Local business audit from your exports: NAP consistency across listings, hours conflicts, primary category, review reply rate and trend | 3 |
| [newsletter](https://github.com/borghei/Claude-Skills/blob/main/marketing/newsletter/SKILL.md) | Newsletter issue check before sending (subject, links, unsubscribe, one call to action) and performance against your own median | 2 |
| [community-marketing](https://github.com/borghei/Claude-Skills/blob/main/marketing/community-marketing/SKILL.md) | Checks a post against a community's pasted rules and audits promotion share and cadence for Reddit, Discord, Slack and forums | 2 |
| [marketplace-listing](https://github.com/borghei/Claude-Skills/blob/main/marketing/marketplace-listing/SKILL.md) | Amazon, Etsy and Shopify listing audit: limits, keyword coverage, risky claims, title formula | 1 |

## Product Team (15)

User-centered product development with automation tools.

| Skill | Description | Tools |
|-------|-------------|-------|
| [design-direction](https://github.com/borghei/Claude-Skills/blob/main/product-team/design-direction/SKILL.md) ★ NEW | Brief to design-system spec: style direction, palette with computed contrast, type pairing, motion, page patterns, token audit | 5 |
| [product-manager-toolkit](https://github.com/borghei/Claude-Skills/blob/main/product-team/product-manager-toolkit/SKILL.md) | RICE prioritizer, interview analyzer, PRD templates | 2 |
| [agile-product-owner](https://github.com/borghei/Claude-Skills/blob/main/product-team/agile-product-owner/SKILL.md) | User stories, sprint planning, velocity tracking | 1 |
| [product-strategist](https://github.com/borghei/Claude-Skills/blob/main/product-team/product-strategist/SKILL.md) | OKR cascade, market analysis, vision setting | 1 |
| [ui-design-system](https://github.com/borghei/Claude-Skills/blob/main/product-team/ui-design-system/SKILL.md) | Design tokens and component specs from a chosen brand colour, with a WCAG check of every text pair | 2 |
| [ux-researcher-designer](https://github.com/borghei/Claude-Skills/blob/main/product-team/ux-researcher-designer/SKILL.md) | Personas, journey mapping, usability research | 1 |
| [product-designer](https://github.com/borghei/Claude-Skills/blob/main/product-team/product-designer/SKILL.md) | Journey maps, SUS usability scoring and heuristic design critique and wireframe flow critique that gate on real findings | 4 |
| [design-system-lead](https://github.com/borghei/Claude-Skills/blob/main/product-team/design-system-lead/SKILL.md) | Design tokens, component libraries, documentation | - |
| [ab-test-setup](https://github.com/borghei/Claude-Skills/blob/main/product-team/ab-test-setup/SKILL.md) | A/B testing design, statistical significance, feature flags | - |
| [product-analytics](https://github.com/borghei/Claude-Skills/blob/main/product-team/product-analytics/SKILL.md) | Metric tree designer, event taxonomy auditor, retention cohorts | 3 |
| [apple-hig-expert](https://github.com/borghei/Claude-Skills/blob/main/product-team/apple-hig-expert/SKILL.md) | HIG compliance checking, component patterns, accessibility audit | 3 |
| [research-summarizer](https://github.com/borghei/Claude-Skills/blob/main/product-team/research-summarizer/SKILL.md) | Synthesis organizer, insight quality scoring, findings briefs | 3 |
| [spec-to-repo](https://github.com/borghei/Claude-Skills/blob/main/product-team/spec-to-repo/SKILL.md) | PRD-to-tickets decomposition, branch naming, PR scope analysis | 3 |
| [roadmap-communicator](https://github.com/borghei/Claude-Skills/blob/main/product-team/roadmap-communicator/SKILL.md) | Audience translation, confidence bands, roadmap diff reporting | 3 |
| [ux-writing](https://github.com/borghei/Claude-Skills/blob/main/product-team/ux-writing/SKILL.md) | Interface microcopy audit of HTML, JSX/TSX, Vue and strings files, and a voice sheet built from your glossary | 2 |

## Project Management (70) ★ most-visited domain

Delivery excellence with discovery, execution frameworks, career growth, and Jira / Linear / Notion / Confluence integration. See [Quick Start by role](https://github.com/borghei/Claude-Skills/blob/main/project-management/README.md#quick-start-by-role).

### Role-Based Skills (15)

| Skill | Description | Tools |
|-------|-------------|-------|
| [senior-pm](https://github.com/borghei/Claude-Skills/blob/main/project-management/senior-pm/SKILL.md) | Portfolio management, stakeholder mapping, risk analysis, WSJF | 4 |
| [scrum-master](https://github.com/borghei/Claude-Skills/blob/main/project-management/scrum-master/SKILL.md) | Sprint analytics, velocity forecasting, capacity planning, team health | 4 |
| [delivery-manager](https://github.com/borghei/Claude-Skills/blob/main/project-management/delivery-manager/SKILL.md) | Release management, deployment, incident response | - |
| [jira-expert](https://github.com/borghei/Claude-Skills/blob/main/project-management/jira-expert/SKILL.md) | JQL mastery, workflows, automation, dashboards | - |
| [linear-expert](https://github.com/borghei/Claude-Skills/blob/main/project-management/linear-expert/SKILL.md) ★ NEW | GraphQL queries, cycles, projects, Jira → Linear migration | - |
| [confluence-expert](https://github.com/borghei/Claude-Skills/blob/main/project-management/confluence-expert/SKILL.md) | Knowledge management, space architecture | - |
| [notion-pm](https://github.com/borghei/Claude-Skills/blob/main/project-management/notion-pm/SKILL.md) ★ NEW | DB design for PRDs/OKRs/Roadmap/Decisions, Notion API patterns | - |
| [atlassian-admin](https://github.com/borghei/Claude-Skills/blob/main/project-management/atlassian-admin/SKILL.md) | System administration, security, integrations | - |
| [atlassian-templates](https://github.com/borghei/Claude-Skills/blob/main/project-management/atlassian-templates/SKILL.md) | Template design, custom blueprints | - |
| [agile-coach](https://github.com/borghei/Claude-Skills/blob/main/project-management/agile-coach/SKILL.md) | Transformation, framework implementation, coaching | - |
| [program-manager](https://github.com/borghei/Claude-Skills/blob/main/project-management/program-manager/SKILL.md) | Multi-project coordination, portfolio governance | - |
| [sprint-retrospective](https://github.com/borghei/Claude-Skills/blob/main/project-management/sprint-retrospective/SKILL.md) | Data-driven sprint retros, velocity analytics, code churn, trend tracking | 4 |
| [productboard-expert](https://github.com/borghei/Claude-Skills/blob/main/project-management/productboard-expert/SKILL.md) | Insight-to-Feature triage, Driver scoring, Releases, REST API automation | - |
| [meeting-analyzer](https://github.com/borghei/Claude-Skills/blob/main/project-management/meeting-analyzer/SKILL.md) | Decisions, actions and open questions register; ownerless-item flagging | 3 |
| [team-communications](https://github.com/borghei/Claude-Skills/blob/main/project-management/team-communications/SKILL.md) | Channel routing, meeting-load reduction, escalation SLAs, timezone norms | 3 |

### Discovery Skills (11)

| Skill | Description | Tools |
|-------|-------------|-------|
| [plan-grilling](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/plan-grilling/SKILL.md) ★ NEW | Interrogate a plan one round of questions at a time until every decision is settled | 2 |
| [brainstorm-ideas](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/brainstorm-ideas/SKILL.md) | Product Trio ideation, Opportunity Solution Trees | - |
| [brainstorm-experiments](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/brainstorm-experiments/SKILL.md) | Lean experiment design, XYZ hypotheses | 1 |
| [identify-assumptions](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/identify-assumptions/SKILL.md) | Assumption mapping across 4-8 risk categories | 1 |
| [pre-mortem](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/pre-mortem/SKILL.md) | Tiger/Paper Tiger/Elephant risk classification | 1 |
| [interview-synthesis](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/interview-synthesis/SKILL.md) ★ NEW | Interview transcripts → opportunity solution tree | 1 |
| [opportunity-solution-tree](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/opportunity-solution-tree/SKILL.md) | Outcome → opportunity → solution → test | 1 |
| [metrics-dashboard](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/metrics-dashboard/SKILL.md) | North star + inputs + guardrails; anti-vanity audit | 1 |
| [customer-interview-script](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/customer-interview-script/SKILL.md) | Scripted question hierarchy, behavior-over-opinion probes | - |
| [jtbd-workshop](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/jtbd-workshop/SKILL.md) | Switch interviews, forces of progress, ODI outcome scoring | - |
| [ai-prototyping](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/ai-prototyping/SKILL.md) ★ NEW | Idea → AI prototype → user validation → handoff gate | 2 |
| [value-proposition-canvas](https://github.com/borghei/Claude-Skills/blob/main/project-management/discovery/value-proposition-canvas/SKILL.md) | Customer Profile + Value Map with fit validation | - |

### Execution Skills (35)

| Skill | Description | Tools |
|-------|-------------|-------|
| [wayfinder](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/wayfinder/SKILL.md) ★ NEW | Map oversized work as decision tickets, resolve in dependency order, then tracer-bullet tickets | 2 |
| [issue-triage](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/issue-triage/SKILL.md) ★ NEW | Triage state machine for issues and external PRs, plus agent-ready briefs | 2 |
| [decision-questionnaire](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/decision-questionnaire/SKILL.md) ★ NEW | Turn a blocked decision into an async questionnaire a stakeholder can answer | 2 |
| [create-prd](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/create-prd/SKILL.md) | PRD scaffolding with 8-section structure | 1 |
| [prfaq](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/prfaq/SKILL.md) ★ NEW | Amazon Working Backwards PR/FAQ as standalone skill | - |
| [brainstorm-okrs](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/brainstorm-okrs/SKILL.md) | OKR brainstorming and validation (Wodtke) | 1 |
| [north-star-metric](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/north-star-metric/SKILL.md) ★ NEW | NSM + input metric tree with leading indicators | 1 |
| [outcome-roadmap](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/outcome-roadmap/SKILL.md) | Output-to-outcome roadmap transformation | 1 |
| [roadmap-communication](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/roadmap-communication/SKILL.md) ★ NEW | Exec / customer / internal roadmap variants | - |
| [prioritization-frameworks](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/prioritization-frameworks/SKILL.md) | Multi-framework scoring (RICE, ICE, MoSCoW) | 1 |
| [backlog-refinement](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/backlog-refinement/SKILL.md) ★ NEW | INVEST + DoR/DoD + splitting playbook | 1 |
| [story-splitting](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/story-splitting/SKILL.md) ★ NEW | 9 vertical slicing patterns (Lawrence) | - |
| [story-mapping](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/story-mapping/SKILL.md) | Jeff Patton user story mapping | - |
| [job-stories](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/job-stories/SKILL.md) | JTBD When/Want/So backlog format | - |
| [wwas](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/wwas/SKILL.md) | Why-What-Acceptance structured backlog items | - |
| [cycle-time-analyzer](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/cycle-time-analyzer/SKILL.md) ★ NEW | Lead time, cycle time, CFD, Little's Law | 1 |
| [dependency-map](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/dependency-map/SKILL.md) ★ NEW | Cross-team dependencies + critical path | 1 |
| [status-update-generator](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/status-update-generator/SKILL.md) ★ NEW | Weekly exec status from Jira/Linear data | 1 |
| [summarize-meeting](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/summarize-meeting/SKILL.md) | Structured meeting summaries with action items | - |
| [daci-framework](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/daci-framework/SKILL.md) | DACI decision facilitation and governance | - |
| [beta-program](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/beta-program/SKILL.md) ★ NEW | Closed beta playbook (Kano + cohort design) | - |
| [launch-playbook](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/launch-playbook/SKILL.md) ★ NEW | Internal + external launch coordination | - |
| [release-notes](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/release-notes/SKILL.md) | Release notes from tickets/changelogs | 1 |
| [eol-communication](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/eol-communication/SKILL.md) | End-of-life messaging and sunset | - |
| [product-vision](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/product-vision/SKILL.md) | Durable 5-10 year narrative above the north-star metric | - |
| [quarterly-planning](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/quarterly-planning/SKILL.md) | Pre-quarter homework → kickoff → weekly rhythm → close retro | - |
| [ai-feature-prd](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/ai-feature-prd/SKILL.md) | AI/ML PRD sections: model selection, evals, guardrails, HITL, cost | - |
| [pricing-prd](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/pricing-prd/SKILL.md) | Packaging, willingness-to-pay, grandfathering, A/B design, rollback | - |
| [activation-funnel](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/activation-funnel/SKILL.md) | AARRR funnel math, drop-off and bottleneck detection | 1 |
| [customer-feedback-triage](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/customer-feedback-triage/SKILL.md) | Categorize, dedupe and score inbound feature requests | 1 |
| [feature-flag-strategy](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/feature-flag-strategy/SKILL.md) | Flag taxonomy, rollout shapes, kill-switch tree, flag debt | - |
| [post-mortem](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/post-mortem/SKILL.md) | Blameless post-mortems for incidents, escalations, failed experiments | - |
| [agents-in-the-team](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/agents-in-the-team/SKILL.md) ★ NEW | Delegation policy, review capacity and agent vs human delivery metrics | 2 |
| [stakeholder-map](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/stakeholder-map/SKILL.md) | Power × Interest 2x2 + DACI + blocker conversion plans | 1 |
| [test-scenarios](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/test-scenarios/SKILL.md) | 7-category coverage (happy / edge / error / empty / concurrent / a11y / security) | 1 |
| [sprint-plan](https://github.com/borghei/Claude-Skills/blob/main/project-management/execution/sprint-plan/SKILL.md) | Capacity math, commit/stretch discipline, DoD audit | 1 |

### Career Skills (4) ★ NEW

PM career growth — interview prep, ladder rubrics, onboarding, 1:1s. Unique to this library.

| Skill | Description | Tools |
|-------|-------------|-------|
| [pm-interview-prep](https://github.com/borghei/Claude-Skills/blob/main/project-management/career/pm-interview-prep/SKILL.md) | APM → Group PM interview prep (CIRCLES, AARM, STAR) | - |
| [pm-career-ladder](https://github.com/borghei/Claude-Skills/blob/main/project-management/career/pm-career-ladder/SKILL.md) | Rubrics, gap analysis, growth plan, promo packet | - |
| [pm-onboarding](https://github.com/borghei/Claude-Skills/blob/main/project-management/career/pm-onboarding/SKILL.md) | 30-60-90 day plan (Watkins + STARS) | - |
| [pm-1on1s](https://github.com/borghei/Claude-Skills/blob/main/project-management/career/pm-1on1s/SKILL.md) | 1:1 templates by partner type (EM, designer, IC, manager) | - |

### Strategy Frameworks (5)

| Skill | Description | Tools |
|-------|-------------|-------|
| [business-model-canvas](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/business-model-canvas/SKILL.md) | 9-block canvas + cross-block coherence validator | 1 |
| [lean-canvas](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/lean-canvas/SKILL.md) | Startup canvas + unfair-advantage discipline | 1 |
| [swot-analysis](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/swot-analysis/SKILL.md) | SWOT + TOWS matrix + evidence audit | 1 |
| [porters-five-forces](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/porters-five-forces/SKILL.md) | Industry analysis + strategy translation | 1 |
| [ansoff-matrix](https://github.com/borghei/Claude-Skills/blob/main/project-management/strategy-frameworks/ansoff-matrix/SKILL.md) | Growth quadrants + stage-appropriate investment mix | 1 |

### Go-to-Market (2)

| Skill | Description | Tools |
|-------|-------------|-------|
| [gtm-strategy](https://github.com/borghei/Claude-Skills/blob/main/project-management/gtm/gtm-strategy/SKILL.md) | ICP × motion × channels × messaging + T-90 → T+90 sequence | 1 |
| [ideal-customer-profile](https://github.com/borghei/Claude-Skills/blob/main/project-management/gtm/ideal-customer-profile/SKILL.md) | 8-dimension ICP + qualification rubric + scoring | 1 |

## Regulatory Affairs, Quality Management & Compliance (27)

Enterprise compliance across 18 frameworks.

### Medical Device & Quality (12)

| Skill | Description | Tools |
|-------|-------------|-------|
| [regulatory-affairs-head](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/regulatory-affairs-head/SKILL.md) | Regulatory strategy, FDA/EU pathways, market access | 1 |
| [quality-manager-qmr](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/quality-manager-qmr/SKILL.md) | QMS effectiveness, compliance dashboards | 1 |
| [quality-manager-qms-iso13485](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/quality-manager-qms-iso13485/SKILL.md) | ISO 13485 compliance, design control | 1 |
| [capa-officer](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/capa-officer/SKILL.md) | CAPA management, root cause analysis | 1 |
| [quality-documentation-manager](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/quality-documentation-manager/SKILL.md) | Document control, 21 CFR Part 11 | 1 |
| [risk-management-specialist](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/risk-management-specialist/SKILL.md) | Risk register, FMEA, ISO 14971 | 1 |
| [information-security-manager-iso27001](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/information-security-manager-iso27001/SKILL.md) | ISO 27001:2022 ISMS, 93 Annex A controls | 2 |
| [gdpr-dsgvo-expert](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/gdpr-dsgvo-expert/SKILL.md) | GDPR/DSGVO compliance, DPIA, German BDSG | 3 |
| [mdr-745-specialist](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/mdr-745-specialist/SKILL.md) | EU MDR 2017/745, GSPR, EUDAMED, UDI | 1 |
| [fda-consultant-specialist](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/fda-consultant-specialist/SKILL.md) | FDA 510(k)/PMA, QSR/QMSR, HIPAA, cybersecurity | 3 |
| [qms-audit-expert](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/qms-audit-expert/SKILL.md) | ISO 13485 audit planning, nonconformity management | 1 |
| [isms-audit-expert](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/isms-audit-expert/SKILL.md) | ISO 27001 ISMS audits, security control testing | 1 |

### Information Security & Cybersecurity (3)

| Skill | Description | Tools |
|-------|-------------|-------|
| [soc2-compliance-expert](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/soc2-compliance-expert/SKILL.md) | SOC 2 Type I/II, Trust Services Criteria, evidence collection | 3 |
| [nist-csf-specialist](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/nist-csf-specialist/SKILL.md) | NIST CSF 2.0, 6 functions, maturity assessment | 2 |
| [pci-dss-specialist](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/pci-dss-specialist/SKILL.md) | PCI-DSS v4.0, 12 requirements, CDE scoping, tokenization | 2 |

### AI Governance (2)

| Skill | Description | Tools |
|-------|-------------|-------|
| [eu-ai-act-specialist](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/eu-ai-act-specialist/SKILL.md) | EU AI Act risk classification, GPAI, conformity assessment | 3 |
| [iso42001-ai-management](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/iso42001-ai-management/SKILL.md) | ISO 42001:2023 AIMS, AI lifecycle governance | 2 |

### Privacy, Financial & Cybersecurity Directives (3)

| Skill | Description | Tools |
|-------|-------------|-------|
| [ccpa-cpra-privacy-expert](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/ccpa-cpra-privacy-expert/SKILL.md) | CCPA/CPRA consumer privacy, data mapping, opt-out mechanisms | 2 |
| [dora-compliance-expert](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/dora-compliance-expert/SKILL.md) | DORA 5 pillars, ICT risk management, resilience testing | 2 |
| [nis2-directive-specialist](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/nis2-directive-specialist/SKILL.md) | NIS2 10 minimum measures, incident reporting, supply chain security | 2 |

### Cross-Cutting Infrastructure (1)

| Skill | Description | Tools |
|-------|-------------|-------|
| [infrastructure-compliance-auditor](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/infrastructure-compliance-auditor/SKILL.md) | Cross-framework infrastructure security audit (cloud, DNS, TLS, endpoints, CI/CD) | 4 |

### Audit-Prep Playbooks (6)

| Skill | Description | Tools |
|-------|-------------|-------|
| [soc2-audit-prep](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/soc2-audit-prep/SKILL.md) | 4/8/12-week SOC 2 readiness sprint | 2 |
| [gdpr-audit-prep](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/gdpr-audit-prep/SKILL.md) | DPA inquiry + customer audit response | 2 |
| [fda-qsr-audit-prep](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/fda-qsr-audit-prep/SKILL.md) | 21 CFR 820 / QMSR + 483 and warning-letter response | 2 |
| [ai-act-readiness](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/ai-act-readiness/SKILL.md) | EU AI Act conformity prep + GPAI obligations | 2 |
| [aims-audit](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/aims-audit/SKILL.md) | ISO 42001 AIMS certification prep | 2 |
| [compliance-readiness](https://github.com/borghei/Claude-Skills/blob/main/ra-qm-team/audit-prep/compliance-readiness/SKILL.md) | Multi-framework orchestrator with shared evidence | 3 |

## Business Growth (21)

Revenue optimization, CRO, pricing strategy, and customer success.

| Skill | Description | Tools |
|-------|-------------|-------|
| [offer-design](https://github.com/borghei/Claude-Skills/blob/main/business-growth/offer-design/SKILL.md) ★ NEW | Offer stack from buyer obstacles, affordable guarantee, honest urgency, scored | 1 |
| [customer-success-manager](https://github.com/borghei/Claude-Skills/blob/main/business-growth/customer-success-manager/SKILL.md) | Health scoring, churn prediction, expansion analysis | 3 |
| [revenue-operations](https://github.com/borghei/Claude-Skills/blob/main/business-growth/revenue-operations/SKILL.md) | Pipeline analytics, forecast accuracy, GTM efficiency | 3 |
| [sales-engineer](https://github.com/borghei/Claude-Skills/blob/main/business-growth/sales-engineer/SKILL.md) | RFP analysis, competitive positioning, POC planning | 3 |
| [form-cro](https://github.com/borghei/Claude-Skills/blob/main/business-growth/form-cro/SKILL.md) | Form optimization, field reduction, multi-step forms | - |
| [onboarding-cro](https://github.com/borghei/Claude-Skills/blob/main/business-growth/onboarding-cro/SKILL.md) | User onboarding optimization, activation, time-to-value | - |
| [page-cro](https://github.com/borghei/Claude-Skills/blob/main/business-growth/page-cro/SKILL.md) | Landing page CRO, above-the-fold, social proof | - |
| [paywall-upgrade-cro](https://github.com/borghei/Claude-Skills/blob/main/business-growth/paywall-upgrade-cro/SKILL.md) | Paywall optimization, upgrade triggers, pricing pages | - |
| [popup-cro](https://github.com/borghei/Claude-Skills/blob/main/business-growth/popup-cro/SKILL.md) | Exit-intent popups, timing optimization, frequency capping | - |
| [signup-flow-cro](https://github.com/borghei/Claude-Skills/blob/main/business-growth/signup-flow-cro/SKILL.md) | Registration optimization, SSO, progressive profiling | - |
| [churn-prevention](https://github.com/borghei/Claude-Skills/blob/main/business-growth/churn-prevention/SKILL.md) | Churn prediction, retention strategies, win-back campaigns | - |
| [competitive-teardown](https://github.com/borghei/Claude-Skills/blob/main/business-growth/competitive-teardown/SKILL.md) | Competitor analysis, feature comparison, positioning gaps | - |
| [competitor-alternatives](https://github.com/borghei/Claude-Skills/blob/main/business-growth/competitor-alternatives/SKILL.md) | Alternative positioning, comparison pages, switching guides | - |
| [free-tool-strategy](https://github.com/borghei/Claude-Skills/blob/main/business-growth/free-tool-strategy/SKILL.md) | Free tool marketing, product-led growth, conversion funnels | - |
| [pricing-strategy](https://github.com/borghei/Claude-Skills/blob/main/business-growth/pricing-strategy/SKILL.md) | Pricing models, value-based pricing, packaging | - |
| [referral-program](https://github.com/borghei/Claude-Skills/blob/main/business-growth/referral-program/SKILL.md) | Referral mechanics, viral loops, incentive design | - |
| [contract-and-proposal-writer](https://github.com/borghei/Claude-Skills/blob/main/business-growth/contract-and-proposal-writer/SKILL.md) | Contract templates, proposals, SOW, MSA | - |
| [deal-desk](https://github.com/borghei/Claude-Skills/blob/main/business-growth/deal-desk/SKILL.md) | Deal desk charter, approval matrix, deal packet, velocity | 3 |
| [channel-economics](https://github.com/borghei/Claude-Skills/blob/main/business-growth/channel-economics/SKILL.md) | Channel models, TCO, tier economics, channel mix | 3 |
| [partnerships-architect](https://github.com/borghei/Claude-Skills/blob/main/business-growth/partnerships-architect/SKILL.md) | Partnership types, deal structures, evaluation, ROI | 3 |
| [commercial-policy](https://github.com/borghei/Claude-Skills/blob/main/business-growth/commercial-policy/SKILL.md) | Policy charter, compliance, deviation handling, generator | 3 |

## Finance (4)

Financial analysis and valuation.

| Skill | Description | Tools |
|-------|-------------|-------|
| [launch-economics](https://github.com/borghei/Claude-Skills/blob/main/finance/launch-economics/SKILL.md) ★ NEW | Pre-launch unit economics, year-one cash model and a computed go/not-yet verdict | 2 |
| [financial-analyst](https://github.com/borghei/Claude-Skills/blob/main/finance/financial-analyst/SKILL.md) | DCF valuation, ratio analysis, budget variance, forecasting | 4 |
| [saas-metrics-coach](https://github.com/borghei/Claude-Skills/blob/main/finance/saas-metrics-coach/SKILL.md) | MRR, churn, cohort retention, LTV/CAC, unit economics | 3 |
| [business-investment-advisor](https://github.com/borghei/Claude-Skills/blob/main/finance/business-investment-advisor/SKILL.md) | Investment screening, portfolio analysis, due diligence, ROI | 3 |

## Data & Analytics (8)

Data-driven insights and ML operations.

| Skill | Description | Tools |
|-------|-------------|-------|
| [data-analyst](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/data-analyst/SKILL.md) | SQL, visualization, statistical analysis, reporting | - |
| [data-scientist](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/data-scientist/SKILL.md) | ML modeling, experimentation, statistical inference | - |
| [business-intelligence](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/business-intelligence/SKILL.md) | Dashboard design, KPI development, dashboard spec review | - |
| [analytics-engineer](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/analytics-engineer/SKILL.md) | dbt, data modeling, transformation, semantic layer | 4 |
| [ml-ops-engineer](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/ml-ops-engineer/SKILL.md) | Model deployment, monitoring, feature stores, pipelines | - |
| [statistical-analyst](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/statistical-analyst/SKILL.md) | Test selection, assumption checks, power planning, effect sizes | 4 |
| [data-storytelling](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/data-storytelling/SKILL.md) | Checks an analysis write-up against its results file: figures traced, headline and caveats, chart choices | 3 |
| [survey-analyzer](https://github.com/borghei/Claude-Skills/blob/main/data-analytics/survey-analyzer/SKILL.md) | Survey CSV analysis (completion, Wilson intervals, segment cross-tabs, open-text themes) and questionnaire vetting | 2 |

## Sales & Success (5)

Revenue generation and customer success.

| Skill | Description | Tools |
|-------|-------------|-------|
| [account-executive](https://github.com/borghei/Claude-Skills/blob/main/sales-success/account-executive/SKILL.md) | MEDDIC, pipeline management, negotiation, closing | - |
| [customer-success-manager](https://github.com/borghei/Claude-Skills/blob/main/sales-success/customer-success-manager/SKILL.md) | Onboarding, retention, health scoring, expansion | - |
| [sales-engineer](https://github.com/borghei/Claude-Skills/blob/main/sales-success/sales-engineer/SKILL.md) | Technical demos, POC design, RFP responses | - |
| [solutions-architect](https://github.com/borghei/Claude-Skills/blob/main/sales-success/solutions-architect/SKILL.md) | Solution design, integration architecture, technical sales | - |
| [sales-operations](https://github.com/borghei/Claude-Skills/blob/main/sales-success/sales-operations/SKILL.md) | CRM, territory planning, compensation, forecasting | - |

## HR & People (4)

People operations and workforce analytics.

| Skill | Description | Tools |
|-------|-------------|-------|
| [hr-business-partner](https://github.com/borghei/Claude-Skills/blob/main/hr-operations/hr-business-partner/SKILL.md) | Talent strategy, performance management, org design | - |
| [talent-acquisition](https://github.com/borghei/Claude-Skills/blob/main/hr-operations/talent-acquisition/SKILL.md) | Recruiting, sourcing, employer branding, hiring analytics | - |
| [operations-manager](https://github.com/borghei/Claude-Skills/blob/main/hr-operations/operations-manager/SKILL.md) | Process optimization, resource management, efficiency | - |
| [people-analytics](https://github.com/borghei/Claude-Skills/blob/main/hr-operations/people-analytics/SKILL.md) | Workforce analytics, predictive modeling, survey analysis | - |

## Legal (17) — EXPERIMENTAL

Contract, privacy, and dispute workflows. Output is decision support, not legal advice.

| Skill | Description | Tools |
|-------|-------------|-------|
| [contract-review](https://github.com/borghei/Claude-Skills/blob/main/legal/contract-review/SKILL.md) | Playbook-based agreement review with GREEN/YELLOW/RED severity | 2 |
| [nda-review](https://github.com/borghei/Claude-Skills/blob/main/legal/nda-review/SKILL.md) | Clause-by-clause NDA review with redlines, fallbacks, owners | 1 |
| [nda-triage](https://github.com/borghei/Claude-Skills/blob/main/legal/nda-triage/SKILL.md) | Rapid NDA screening, 10-point checklist, approval routing | 2 |
| [tech-contract-negotiation](https://github.com/borghei/Claude-Skills/blob/main/legal/tech-contract-negotiation/SKILL.md) | Negotiation frameworks for tech services and B2B agreements | 2 |
| [vendor-due-diligence](https://github.com/borghei/Claude-Skills/blob/main/legal/vendor-due-diligence/SKILL.md) | IT vendor risk scoring and regulatory compliance checklists | 2 |
| [privacy-compliance](https://github.com/borghei/Claude-Skills/blob/main/legal/privacy-compliance/SKILL.md) | Multi-regulation navigator (GDPR, CCPA, LGPD, PIPL, UK GDPR, …) | 2 |
| [privacy-notice-generator](https://github.com/borghei/Claude-Skills/blob/main/legal/privacy-notice-generator/SKILL.md) | GDPR privacy notices — 6 types, 9 jurisdictions, layered checks | 2 |
| [dpia-assessment](https://github.com/borghei/Claude-Skills/blob/main/legal/dpia-assessment/SKILL.md) | GDPR Art. 35 DPIA with threshold checks and EDPB criteria scoring | 2 |
| [data-breach-response](https://github.com/borghei/Claude-Skills/blob/main/legal/data-breach-response/SKILL.md) | ENISA severity scoring, notification timelines, compliance tracking | 2 |
| [legal-risk-assessment](https://github.com/borghei/Claude-Skills/blob/main/legal/legal-risk-assessment/SKILL.md) | 5x5 severity × likelihood matrix, risk registers, escalation memos | 2 |
| [statute-analysis](https://github.com/borghei/Claude-Skills/blob/main/legal/statute-analysis/SKILL.md) | Statute interpretation, operative keywords, canons of construction | 2 |
| [mediation-analysis](https://github.com/borghei/Claude-Skills/blob/main/legal/mediation-analysis/SKILL.md) | Dispute analysis, settlement ranges, interest mapping, strategy | 2 |
| [tabular-document-review](https://github.com/borghei/Claude-Skills/blob/main/legal/tabular-document-review/SKILL.md) | Bulk document extraction into a cited comparison matrix | 2 |
| [legal-red-team](https://github.com/borghei/Claude-Skills/blob/main/legal/legal-red-team/SKILL.md) | Adversarial verification of AI-generated legal content, citation checks | 2 |
| [legal-canned-responses](https://github.com/borghei/Claude-Skills/blob/main/legal/legal-canned-responses/SKILL.md) | Templated responses to common inquiries with escalation detection | 2 |
| [legal-meeting-briefing](https://github.com/borghei/Claude-Skills/blob/main/legal/legal-meeting-briefing/SKILL.md) | Structured briefings for legally relevant meetings, action tracking | 2 |
| [whistleblower-compliance](https://github.com/borghei/Claude-Skills/blob/main/legal/whistleblower-compliance/SKILL.md) | Whistleblower system audits and compliant reporting policies | 2 |

## Personal Productivity (14)

Individual operating system — capture, focus, review, and the recurring personal deliverables.

| Skill | Description | Tools |
|-------|-------------|-------|
| [learning-workspace](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/learning-workspace/SKILL.md) ★ NEW | Multi-session study workspace: mission, curriculum, lessons, spaced review | 2 |
| [capture](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/capture/SKILL.md) | Trusted capture-and-triage front door so no commitment lives in your head | 2 |
| [deep-work](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/deep-work/SKILL.md) | Block defence, session structure, interruption budgets, deep-work ratio | 2 |
| [weekly-review](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/weekly-review/SKILL.md) | Calendar/tasks/journal → wins, learnings, blockers, next-week priorities | 1 |
| [reflect](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/reflect/SKILL.md) | Score predictions against outcomes; track whether commitments held | 3 |
| [email-triage](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/email-triage/SKILL.md) | Batch email classification and unsubscribe candidates | 1 |
| [calendar-prep](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/calendar-prep/SKILL.md) | One-page meeting briefings from attendees, context, decisions needed | 1 |
| [meeting-insights](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/meeting-insights/SKILL.md) | Transcripts → decisions, actions, owners, due dates, risks | 1 |
| [resume-tailor](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/resume-tailor/SKILL.md) | Keyword extraction, match scoring, impact-rewritten bullets | 1 |
| [lead-researcher](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/lead-researcher/SKILL.md) | ICP qualification, lead-list scoring, personalized outreach hooks | 1 |
| [invoice-organizer](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/invoice-organizer/SKILL.md) | Vendor/expense/tax categorization, duplicate detection, monthly summary | 1 |
| [investor-update-generator](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/investor-update-generator/SKILL.md) | Rubric check for transparency, decision-relevance, specific asks | 1 |
| [pitch-deck-reviewer](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/pitch-deck-reviewer/SKILL.md) | Structure and content scoring against well-known investor heuristics | 1 |
| [domain-name-brainstormer](https://github.com/borghei/Claude-Skills/blob/main/personal-productivity/domain-name-brainstormer/SKILL.md) | Generate and score names for memorability and pronounceability | 1 |

## Vertical Advisors (7)

Strategic, not implementation — regulatory triggers, business models, and GTM per vertical.

| Skill | Description | Tools |
|-------|-------------|-------|
| [fintech-advisor](https://github.com/borghei/Claude-Skills/blob/main/vertical-advisors/fintech-advisor/SKILL.md) | US/EU regulatory triggers, license-vs-partner, KYC/AML, embedded finance | 1 |
| [healthtech-advisor](https://github.com/borghei/Claude-Skills/blob/main/vertical-advisors/healthtech-advisor/SKILL.md) | HIPAA scope, FDA SaMD classification, EHR integration, payor/provider GTM | 1 |
| [edtech-advisor](https://github.com/borghei/Claude-Skills/blob/main/vertical-advisors/edtech-advisor/SKILL.md) | FERPA/COPPA, K-12 vs higher-ed vs L&D, district sales, pricing | 1 |
| [ecommerce-advisor](https://github.com/borghei/Claude-Skills/blob/main/vertical-advisors/ecommerce-advisor/SKILL.md) | Unit economics, fulfillment models, payments, channel strategy | 1 |
| [proptech-advisor](https://github.com/borghei/Claude-Skills/blob/main/vertical-advisors/proptech-advisor/SKILL.md) | Real-estate segments, MLS/brokerage models, licensing, business models | 1 |
| [climate-tech-advisor](https://github.com/borghei/Claude-Skills/blob/main/vertical-advisors/climate-tech-advisor/SKILL.md) | Carbon markets, GHG accounting, climate regulation, funding | 1 |
| [marketplace-advisor](https://github.com/borghei/Claude-Skills/blob/main/vertical-advisors/marketplace-advisor/SKILL.md) | Chicken-and-egg, take rates, liquidity, network effects | 1 |

## Business Operations (6)

Internal operating machinery — capacity, process, vendors, spend, and internal knowledge flow.

| Skill | Description | Tools |
|-------|-------------|-------|
| [capacity-planner](https://github.com/borghei/Claude-Skills/blob/main/business-operations/capacity-planner/SKILL.md) | Effective capacity from headcount; hire/contract/defer scenarios; gap reports | 3 |
| [process-mapper](https://github.com/borghei/Claude-Skills/blob/main/business-operations/process-mapper/SKILL.md) | SIPOC and swimlane capture, cycle-time and bottleneck analysis | 3 |
| [vendor-management](https://github.com/borghei/Claude-Skills/blob/main/business-operations/vendor-management/SKILL.md) | Selection scorecards, risk tiering, renewal deadlines, spend concentration | 3 |
| [procurement-optimizer](https://github.com/borghei/Claude-Skills/blob/main/business-operations/procurement-optimizer/SKILL.md) | Seat utilisation, redundant-tool detection, renewal-timing leverage | 3 |
| [internal-comms](https://github.com/borghei/Claude-Skills/blob/main/business-operations/internal-comms/SKILL.md) | Sequence and pressure-test reorg, policy, and product announcements | 3 |
| [knowledge-ops](https://github.com/borghei/Claude-Skills/blob/main/business-operations/knowledge-ops/SKILL.md) | Knowledge-base staleness, ownership gaps, orphans, duplication, findability | 3 |

## Research (4)

Academic and formal research work — systematic reviews, funding, IP, and intelligence briefings. Distinct from [Research Ops](#research-ops-5), which is the applied/operational side.

| Skill | Description | Tools |
|-------|-------------|-------|
| [litreview](https://github.com/borghei/Claude-Skills/blob/main/research/litreview/SKILL.md) | PRISMA-aligned search strategy, source quality scoring, thematic synthesis | 3 |
| [grants](https://github.com/borghei/Claude-Skills/blob/main/research/grants/SKILL.md) | Funder fit scoring, proposal structure validation, budget realism checks | 3 |
| [patent](https://github.com/borghei/Claude-Skills/blob/main/research/patent/SKILL.md) | Prior-art search planning, claim landscape mapping, patentability scoring | 3 |
| [dossier](https://github.com/borghei/Claude-Skills/blob/main/research/dossier/SKILL.md) | Dossier outlines, source triangulation, fact/inference separation | 3 |

## Research Ops (5)

Applied and operational research — sizing markets, running discovery, and budgeting studies. Distinct from the academic [Research](#research-4) domain above.

| Skill | Description | Tools |
|-------|-------------|-------|
| [synthetic-buyer-panel](https://github.com/borghei/Claude-Skills/blob/main/research-ops/synthetic-buyer-panel/SKILL.md) ★ NEW | Reproducible simulated buyer panel: buy rates, objections, price corridors | 2 |
| [market-research](https://github.com/borghei/Claude-Skills/blob/main/research-ops/market-research/SKILL.md) | TAM/SAM/SOM top-down and bottom-up reconciled, segmentation, survey design | 3 |
| [product-research](https://github.com/borghei/Claude-Skills/blob/main/research-ops/product-research/SKILL.md) | Method selection, recruiting and screening, interview guides, evidence scoring | 3 |
| [clinical-research](https://github.com/borghei/Claude-Skills/blob/main/research-ops/clinical-research/SKILL.md) | Protocol structure, endpoints, eligibility, power planning, site feasibility | 5 |
| [research-finance](https://github.com/borghei/Claude-Skills/blob/main/research-ops/research-finance/SKILL.md) | Study budgets, cost per participant and per insight, burn vs milestones | 3 |

## Documents (4)

Audit tooling for Office and PDF files — stdlib-only OOXML/PDF parsing, no conversion services.

| Skill | Description | Tools |
|-------|-------------|-------|
| [docx-toolkit](https://github.com/borghei/Claude-Skills/blob/main/documents/docx-toolkit/SKILL.md) | Heading hierarchy, comments, tracked changes, cross-refs, style consistency | 1 |
| [xlsx-toolkit](https://github.com/borghei/Claude-Skills/blob/main/documents/xlsx-toolkit/SKILL.md) | Formula density, external refs, named ranges, hidden sheets, validation | 1 |
| [pptx-toolkit](https://github.com/borghei/Claude-Skills/blob/main/documents/pptx-toolkit/SKILL.md) | Slide count, text density, embedded assets, hidden slides, speaker notes | 1 |
| [pdf-toolkit](https://github.com/borghei/Claude-Skills/blob/main/documents/pdf-toolkit/SKILL.md) | Metadata leakage, encryption, JavaScript, embedded files, version | 1 |

## Markdown-HTML (4)

The markdown → HTML publishing pipeline: authored Markdown becomes a self-contained document or deck. Stdlib-only with zero network calls — distinct from [Documents](#documents-4), which parses existing OOXML and PDF files.

| Skill | Description | Tools |
|-------|-------------|-------|
| [md-document](https://github.com/borghei/Claude-Skills/blob/main/markdown-html/md-document/SKILL.md) | Self-contained HTML report: TOC, numbered figures/tables, footnotes, print CSS | 4 |
| [md-slides](https://github.com/borghei/Claude-Skills/blob/main/markdown-html/md-slides/SKILL.md) | Self-contained HTML deck: layouts, speaker notes, keyboard nav, density linter | 4 |
| [md-review](https://github.com/borghei/Claude-Skills/blob/main/markdown-html/md-review/SKILL.md) | Pre-publication gate: heading structure, link resolution, readability, a11y | 3 |
| [design-system](https://github.com/borghei/Claude-Skills/blob/main/markdown-html/design-system/SKILL.md) | Design tokens, light/dark theming, WCAG contrast, one inlinable CSS bundle | 3 |

## Tools (12)

Platform toolkits. The LinkedIn suite: find what to say, plan, write, check, converse, and learn from who responded. Offline, stdlib-only, no posting or scraping.

| Skill | Description | Tools |
|-------|-------------|-------|
| [linkedin-story-interviewer](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-story-interviewer) | Interview that surfaces what you have to say; keeps a local story bank | 2 |
| [linkedin-content-planner](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-content-planner) | Weekly or monthly plan from pillars, cadence and format mix; founder pillar set | 2 |
| [linkedin-post-writer](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-post-writer) | Angle and opening pattern from a brief, post structure, pre-publish gate | 2 |
| [linkedin-hook-analyzer](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-hook-analyzer) | Classifies opening-line patterns in saved posts into reusable templates | 2 |
| [linkedin-humanizer](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-humanizer) | Tiered machine-writing tell audit, emoji scoring, voice fingerprint | 4 |
| [linkedin-content-repurposer](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-content-repurposer) | Thread, transcript or article into a native post, with a fidelity check | 3 |
| [linkedin-comment-writer](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-comment-writer) | Comments that add something, gated by a 13-rule linter | 2 |
| [linkedin-reply-manager](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-reply-manager) | Triage of a pasted comment section and gated reply drafts | 2 |
| [linkedin-thread-tracker](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-thread-tracker) | Local log of comments left: replies received, follow-ups due, dead threads | 2 |
| [linkedin-profile-optimizer](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-profile-optimizer) | Section-by-section profile audit and rewrite | 2 |
| [linkedin-employee-advocacy](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-employee-advocacy) | Team cadence matrix, consent and review rules for an advocacy programme | 2 |
| [linkedin-engagement-analytics](https://github.com/borghei/Claude-Skills/blob/main/tools/linkedin/linkedin-engagement-analytics) | Audience segments from an engagement export, compared with the target | 2 |

## Workflow (3)

Meta-skills for routing work and handing it off.

| Skill | Description | Tools |
|-------|-------------|-------|
| [session-retro](https://github.com/borghei/Claude-Skills/blob/main/workflow/session-retro/SKILL.md) ★ NEW | Turn a coding-agent session's failures and waste into ranked environment fixes | 2 |
| [skill-router](https://github.com/borghei/Claude-Skills/blob/main/workflow/skill-router/SKILL.md) | Match a vague or cross-domain request to the right skill | 1 |
| [handoff](https://github.com/borghei/Claude-Skills/blob/main/workflow/handoff/SKILL.md) | Package in-flight work as a context doc for another person or agent | 1 |
