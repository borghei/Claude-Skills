---
title: Agents
---

# Agents

**16 agents**, each one a specialist that runs several skills end to end. You hand it your files (a
landing page, a CSV export, a branch, a board deck), it runs the right tools in order, rewrites or
re-checks what fails and answers with one verdict, grounded findings, a fix for each and at most
three next actions. It never fills a gap with sample data: when input is missing it says what to send.

## The 16 agents

| Domain | Agents |
|---|---|
| Marketing | `cs-content-strategist`, `cs-growth-marketer`, `cs-marketing-lead` |
| Product | `cs-product-manager`, `cs-ux-researcher`, `cs-design-lead` |
| Data & analytics | `cs-data-analyst`, `cs-data-scientist` |
| Engineering | `cs-tech-lead`, `cs-security-engineer`, `cs-platform-engineer`, `cs-ai-engineer` |
| Leadership | `cs-ceo-advisor`, `cs-cto-advisor` |
| Compliance | `cs-compliance-officer` |
| Revenue | `cs-revenue-lead` |

What each one does, when Claude hands work to it and which skills it preloads:

[:octicons-arrow-right-24: All 16 agents](task-agents.md)

## Install

```bash
# Claude Code plugin: a domain's skills plus its agents
/plugin marketplace add borghei/Claude-Skills
/plugin install marketing-skills@claude-code-skills

# or one agent with the skills it uses
npx @borghei/claude-skills agents
npx @borghei/claude-skills add-agent cs-growth-marketer
```

Then ask in plain words, for example: "Use cs-growth-marketer on `landing.html`: why isn't it
converting?" Claude also delegates on its own when your request matches an agent's description.

## Coming from v4?

The 68 older role agents and 8 personas were merged into these 16 in v5.0.0. The
[migration table](https://github.com/borghei/Claude-Skills/blob/main/agents/README.md#migration)
maps every retired name to its replacement.

## Subagents (Claude Code only)

**6 built-in subagents** in `.claude/agents/` work on this repository itself:

| Subagent | Purpose |
|---|---|
| `code-reviewer` | PR review with security and quality checks |
| `security-auditor` | Security vulnerability scanning |
| `qa-engineer` | Test generation and quality assurance |
| `doc-generator` | Documentation generation from code |
| `changelog-manager` | Changelog updates from git history |
| `git-workflow` | Branch management and PR creation |

!!! tip "Agents are optional"
    Every skill also works on its own: run its tool on your file. Agents save you choosing the tools
    and reading their output.
