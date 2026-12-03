---
title: Claude Skills — Universal AI Skills Library
---

# Claude Skills

**The universal AI skills library for every coding assistant.**

Production-ready skill packages that bundle domain expertise, best practices, analysis tools, and strategic frameworks. Works with Claude Code, Cursor, Copilot, Codex, Windsurf, Cline, Aider, Goose, Jules, and RooCode.

<div class="stats" markdown>
<div class="stat">
<div class="number">411</div>
<div class="label">Skills</div>
</div>
<div class="stat">
<div class="number">1,099</div>
<div class="label">Python Tools</div>
</div>
<div class="stat">
<div class="number">21</div>
<div class="label">Domains</div>
</div>
<div class="stat">
<div class="number">16</div>
<div class="label">Agents</div>
</div>
<div class="stat">
<div class="number">11</div>
<div class="label">Platforms</div>
</div>
</div>

---

## Quick Install

```bash
git clone https://github.com/borghei/Claude-Skills.git
cd Claude-Skills

# Browse skills
ls engineering/ marketing/ product-team/ c-level-advisor/

# Run a Python tool directly
python3 engineering/senior-fullstack/scripts/code_quality_analyzer.py engineering/senior-fullstack/assets/sound_project   # or your own project directory

# Install a skill to your project
python3 scripts/skill-installer.py install senior-fullstack --agent claude
```

See [Installation](getting-started/installation.md) for per-skill install, auto-update setup, and platform-specific instructions.

---

## Domains

<div class="grid" markdown>

<div class="card" markdown>
### :material-cog: Engineering
**100 skills** &middot; 309 tools

Fullstack, DevOps, security, mobile, ML, cloud (AWS/Azure/GCP), MCP servers, CI/CD, observability, chaos engineering, feature flags, kubernetes operators, data quality.

[:octicons-arrow-right-24: Browse skills](skills/engineering.md)
</div>

<div class="card" markdown>
### :material-bullhorn: Marketing
**46 skills** &middot; 167 tools

Content, SEO, AEO, demand gen, paid ads, CRO, email, social, brand, analytics.

[:octicons-arrow-right-24: Browse skills](skills/marketing.md)
</div>

<div class="card" markdown>
### :material-account-tie: C-Level Advisory
**31 skills** &middot; 88+ tools

CEO, CTO, CFO, CMO, CRO, CPO, COO, CHRO, CISO, plus CAIO, CDO, CCO, GC, VPE advisors and board governance.

[:octicons-arrow-right-24: Browse skills](skills/c-level.md)
</div>

<div class="card" markdown>
### :material-shield-check: Compliance
**27 skills** &middot; 50+ tools

ISO 13485, MDR, FDA, SOC 2, GDPR, EU AI Act, NIS2, DORA, NIST CSF, PCI-DSS, plus 6 audit-prep playbooks.

[:octicons-arrow-right-24: Browse skills](skills/compliance.md)
</div>

<div class="card" markdown>
### :material-clipboard-check: ★ Project Management
**74 skills** &middot; 91 tools &middot; *most-used domain*

PRDs (incl. AI features), OKRs, NSM, roadmaps, retros, story splitting, post-mortems, activation funnels, feature flags, career growth, strategy frameworks (BMC/Lean/SWOT/Porter's/Ansoff), GTM. Jira / Linear / Notion / Productboard / Confluence.

[:octicons-arrow-right-24: Browse skills](skills/project-management.md)
</div>

<div class="card" markdown>
### :material-palette-outline: Product Team
**15 skills** &middot; 49 tools

UX research, design systems, A/B tests, product strategy, product analytics, Apple HIG, research synthesis, spec-to-repo, roadmap communication.

[:octicons-arrow-right-24: Browse skills](skills/product.md)
</div>

<div class="card" markdown>
### :material-chart-line: Business & Sales
**28 skills** &middot; 85+ tools

CRO, churn prevention, pricing, referral programs, MEDDIC, pipeline, finance, plus deal-desk, channel-economics, partnerships-architect, commercial-policy.

[:octicons-arrow-right-24: Browse skills](skills/business.md)
</div>

<div class="card" markdown>
### :material-magnify: Research
**4 skills** &middot; 12 tools &middot; *new domain*

Literature review (PRISMA), grant proposals (NIH/NSF/SBIR), patent landscape, intelligence dossiers.

[:octicons-arrow-right-24: Browse skills](skills/research.md)
</div>

<div class="card" markdown>
### :material-database: Data & HR
**12 skills** &middot; 49 tools

SQL, ML ops, dbt, BI, data storytelling, survey analysis, talent acquisition, people analytics, operations.

[:octicons-arrow-right-24: Browse skills](skills/other.md)
</div>

<div class="card" markdown>
### :material-office-building-cog: Business Operations
**6 skills** &middot; 18 tools &middot; *new domain*

Capacity planning, process mapping, vendor lifecycle, internal comms, knowledge base health, SaaS spend optimisation.

[:octicons-arrow-right-24: Browse skills](skills/business-operations.md)
</div>

<div class="card" markdown>
### :material-flask-outline: Research Ops
**4 skills** &middot; 12 tools &middot; *new domain*

Market sizing (TAM/SAM/SOM), product discovery operations, clinical study operations, research budgeting and portfolio funding.

[:octicons-arrow-right-24: Browse skills](skills/research-ops.md)
</div>

<div class="card" markdown>
### :material-language-markdown: Markdown & HTML
**4 skills** &middot; 14 tools &middot; *new domain*

Self-contained HTML documents and slide decks from markdown, a pre-publication review gate, and document design tokens.

[:octicons-arrow-right-24: Browse skills](skills/markdown-html.md)
</div>

<div class="card" markdown>
### :material-tools: Tools — LinkedIn
**12 skills** &middot; 27 tools &middot; *new domain*

The LinkedIn suite: story interviews, planning, post writing, humanizing, comments and replies, profile, employee advocacy, and engagement analysis. Offline tools, nothing is posted for you.

[:octicons-arrow-right-24: Browse skills](skills/tools.md)
</div>

</div>

---

## What You Get

| | |
|---|---|
| **411 Skills** | Production-ready expertise across 21 professional domains. Project Management is the most-used (74 skills). |
| **1,099 Python Tools** | CLI scripts for code quality, SEO, DCF valuation, compliance auditing, flow metrics, capacity planning, statistical testing, clinical study sizing -- all standard library, no ML dependencies |
| **16 Agents** | One per job (tech lead, data analyst, growth marketer, compliance officer, etc.); each runs its skills' tools end to end and returns one verdict |
| **6 Subagents** | Autonomous Claude Code agents for code review, security audit, QA, docs, changelog, and git workflows |
| **12 CI/CD Workflows** | Ready-to-use GitHub Actions for quality gates, release drafting, skill validation |
| **10 Platforms** | Claude Code, Cursor, Copilot, Codex, Windsurf, Cline, Aider, Goose, Jules, RooCode |

---

## Usage Examples

**Run a Python tool:**

```bash
python3 engineering/claude-code-mastery/scripts/claudemd_optimizer.py CLAUDE.md
```

```
CLAUDE.md Optimization Report
  Score: 72/100 | Lines: 142 | Tokens: ~1,850 (9.3% of budget)
  Missing: Code Style, Testing Strategy
  Redundancy: 3 issues found (-120 tokens)
```

**Use a subagent:**

```
> /agents/code-reviewer Review the last commit for security issues
```

```
Code Review: 7/10 | 1 critical (SQL injection), 1 high (missing auth), 1 N+1 query
```

---

## License

**MIT + Commons Clause** -- Free for open-source, personal, education, and internal business use. Cannot be sold or repackaged as a paid product. See [LICENSE](https://github.com/borghei/Claude-Skills/blob/main/LICENSE) for full terms.
