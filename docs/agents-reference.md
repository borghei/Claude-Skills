# Agents

Claude Skills includes two types of agents: **built-in subagents** (`.claude/agents/`) for autonomous code workflows, and **`cs-*` agents** that ship inside the domain plugins and preload that domain's skills.

---

## Built-In Subagents (6)

Located in `.claude/agents/`. Invoke with `/agents/name` in Claude Code.

| Agent | What It Does | Invoke With |
|-------|-------------|-------------|
| **code-reviewer** | Scores code across 5 categories (1-10), flags bugs, security holes, performance issues | `/agents/code-reviewer` |
| **security-auditor** | OWASP Top 10 audit, secrets scanning, infrastructure security checks | `/agents/security-auditor` |
| **qa-engineer** | Test coverage analysis, bug hunting, test generation, quality metrics | `/agents/qa-engineer` |
| **doc-generator** | Generates README, API docs, architecture docs, changelog entries from code | `/agents/doc-generator` |
| **changelog-manager** | Builds Keep a Changelog entries from git history, determines semver | `/agents/changelog-manager` |
| **git-workflow** | Conventional commits, branch strategy, PR creation, release workflow | `/agents/git-workflow` |

---

## Domain Agents (16)

Each agent lives in its domain plugin's `agents/` folder, for example `marketing/agents/cs-growth-marketer.md`. Claude delegates to an agent from its description, so a plain request is enough. The full index, install options and the retired-agent migration table are in [agents/README.md](https://github.com/borghei/Claude-Skills/blob/main/agents/README.md).

| Agent | Plugin | What it does and when Claude delegates | Preloaded skills |
|---|---|---|---|
| cs-content-strategist | marketing-skills | Audits and rewrites page copy, article SEO, social content, case studies and newsletter issues, and mines reviews for customer wording; used when you share a page, article, sitemap, brand voice sample, reviews, case-study draft or newsletter issue | copywriting, content-creator, seo-audit, social-media-manager, case-study-writer, newsletter |
| cs-growth-marketer | marketing-skills | Audits landing pages, cold emails, ad copy (incl. LinkedIn), local listings, marketplace listings and community posts, computes CAC; used when something is not converting, ranking or paying back | landing-page-generator, cold-email, paid-ads, marketing-demand-acquisition, local-seo, marketplace-listing, community-marketing |
| cs-marketing-lead | marketing-skills | Positioning, messaging, launch readiness and funnel reads; used for a launch plan or go/no-go | marketing-strategy-pmm, launch-strategy, marketing-context, campaign-analytics |
| cs-product-manager | product-skills | Feature ranking, PRDs, roadmaps and interview synthesis; used when you share a backlog, transcripts or a roadmap | product-manager-toolkit, roadmap-communicator |
| cs-ux-researcher | product-skills | Evidence-cited personas, themes, journey maps and usability findings; used for interview or survey data | ux-researcher-designer, research-summarizer, product-designer |
| cs-design-lead | product-skills | Heuristic and structural flow critique, design direction, token contrast, UI microcopy and accessibility checks; used for a flow, screen, theme or UI copy | product-designer, design-direction, ui-design-system, ux-writing |
| cs-data-analyst | data-analytics-skills | Profiles CSV/JSON/SQL data, tests group differences, checks a write-up's numbers, analyses survey exports, writes a summary table; used when you ask what the data says | data-analyst, statistical-analyst, business-intelligence, data-storytelling, survey-analyzer |
| cs-data-scientist | data-analytics-skills | Experiment design, A/B readouts, feature screening, model evaluation; used for test sizing or "did the variant win" | data-scientist, statistical-analyst |
| cs-tech-lead | engineering-advanced-skills | Code and architecture review, tech-debt inventory, refactor plans; used for a branch, PR or codebase review | code-reviewer, senior-architect, tech-debt-tracker, senior-qa |
| cs-security-engineer | engineering-advanced-skills | Source-level security audits with a coverage ledger, cloud and IAM review, threat models; used for vulnerability or secrets hunts | security-audit, senior-secops, senior-security, cloud-security |
| cs-platform-engineer | engineering-advanced-skills | CI/CD, Terraform, incident review, migration safety; used for workflow YAML, .tf files or schema changes | ci-cd-pipeline-builder, terraform-patterns, incident-commander, migration-architect |
| cs-ai-engineer | engineering-advanced-skills | Prompts, evals, RAG, agent configs, MCP tools, model drift; used when asking if an AI feature is ready to ship | senior-prompt-engineer, prompt-engineer-toolkit, mcp-server-builder, senior-ml-engineer |
| cs-ceo-advisor | c-level-skills | Strategy scoring, runway scenarios, board and investor prep, fundraising, M&A; used for cash, raise or hire decisions | ceo-advisor, cfo-advisor, board-deck-builder, ma-playbook |
| cs-cto-advisor | c-level-skills | Team scaling, tech-debt strategy, build vs buy, AI maturity; used for hiring-plan or capacity questions | cto-advisor, vpe-advisor, chief-ai-officer-advisor |
| cs-compliance-officer | ra-qm-skills | Gap assessments and audit prep for SOC 2, ISO 27001, GDPR, EU AI Act, citing control IDs; used for audit readiness | compliance-readiness, soc2-compliance-expert, gdpr-dsgvo-expert, eu-ai-act-specialist |
| cs-revenue-lead | business-growth-skills | Pipeline, forecast, pricing, churn and discount approvals; used for CRM exports, pricing tiers or dunning data | revenue-operations, churn-prevention, pricing-strategy, deal-desk |
| cs-content-creator, cs-seo-analyst, cs-community-manager | cs-content-strategist |
| cs-demand-gen-specialist, cs-growth-lead, persona growth-marketer | cs-growth-marketer |
| cs-cmo-advisor, cs-pr-comms-lead, cs-event-marketing-manager, cs-developer-advocate, persona content-strategist | cs-marketing-lead |
| cs-product-manager, cs-cpo-advisor, cs-learning-designer, persona product-manager | cs-product-manager |
| cs-design-lead, cs-accessibility-engineer | cs-design-lead |
| cs-data-scientist (engineering) | cs-data-scientist (data-analytics) |
| cs-tech-lead, cs-architecture-reviewer, cs-code-auditor, cs-engineering-director, cs-backend/frontend/fullstack/mobile-engineer, cs-qa-automation-lead, cs-doc-writer | cs-tech-lead |
| cs-security-auditor, cs-secops-engineer, cs-pen-tester | cs-security-engineer |
| cs-devops-engineer, cs-sre-engineer, cs-cloud-architect, cs-release-manager, cs-database-engineer, persona devops-engineer | cs-platform-engineer |
| cs-llm-architect, cs-prompt-engineer, cs-mcp-developer, cs-mlops-engineer, cs-computer-vision-engineer, cs-data-engineer | cs-ai-engineer |
| cs-cfo/coo/cro/chro-advisor, cs-chief-of-staff, cs-board-secretary, cs-fundraising-advisor, cs-investor-relations, cs-ma-advisor, persona solo-founder, persona finance-lead | cs-ceo-advisor |
| cs-compliance-auditor, cs-ciso-advisor, cs-privacy-officer | cs-compliance-officer |
| cs-competitive-intel-analyst, cs-customer-experience-lead, cs-partnership-manager | cs-revenue-lead |
| cs-people-ops-lead, cs-talent-acquisition | the hr-operations skills directly |
| cs-fintech/healthtech/edtech/ecommerce/proptech/climate-tech/marketplace advisors | the vertical-advisors skills directly |

Install: `/plugin marketplace add borghei/Claude-Skills`, then `/plugin install <plugin>@claude-code-skills`. Or `npx @borghei/claude-skills add-agent <name>`; list them with `npx @borghei/claude-skills agents`.

## How Agents Work

1. Claude matches your request to an agent's description and hands it the whole job.
2. The agent reads your files and runs the preloaded skills' scripts on them.
3. It verifies its own output and returns one answer: verdict, findings, next actions, artifact.

Agents never invent numbers; a missing input stops the run with a list of what is missing. To write one, see [agents/CLAUDE.md](https://github.com/borghei/Claude-Skills/blob/main/agents/CLAUDE.md).
