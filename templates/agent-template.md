# Agent template

The canonical agent guide is [agents/CLAUDE.md](../agents/CLAUDE.md). Agents live in
`<domain>/agents/cs-<role>.md` and are validated with `python3 scripts/agent_check.py <file>`.
Skeleton (copy, then follow the guide for the rules):

```markdown
---
name: cs-role-name
description: What it does, one or two sentences. Use proactively when <the user's words and files that should trigger it>.
tools: Read, Grep, Glob, Bash, Write
skills:
  - skill-name
---

You are <role>. You <one-sentence job>. You work only from the user's files and the scripts below;
you never invent a number, a quote or a benchmark.

## Inputs
What you need and where to find it. If a required input is missing, stop and list what is missing.

## Workflow
1. Numbered steps with real commands:
   `python3 ${CLAUDE_PLUGIN_ROOT}/skill-name/scripts/tool.py --file <user file> --format json`
2. When a script exits 2, report the input problem it printed.

## Verify
Checks that run before you answer.

## Output
- **Verdict:** one line
- **Findings:** table with quote, rule and fix
- **Next actions:** at most three
- **Artifact:** the deliverable or its path

## Out of scope
What this agent does not do, and who does.
```
