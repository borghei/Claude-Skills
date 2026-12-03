# Agent Development Guide

How to write a `cs-*` agent for this library. `python3 scripts/agent_check.py` enforces everything
marked **(checked)**; reviewers check the rest.

## What an agent is for

A skill is a toolbox: a SKILL.md, scripts, references and templates. An agent is a specialist that
Claude Code hands a whole job to (audit this landing page, profile this dataset, prepare this SOC 2
gap list). It runs the skills' scripts on the user's real files and comes back with one answer that
meets [the output standard](../standards/output-standard.md). Without an agent, the main session can
still use every skill. Write an agent only when a job needs several skills, several steps, and a
verification pass that would otherwise clutter the main conversation.

## Where agents live and how they install

Agents ship **inside the domain plugin whose skills they use**: `marketing/agents/cs-growth-marketer.md`,
`data-analytics/agents/cs-data-analyst.md`. Claude Code loads a plugin's `agents/` folder
automatically, so installing a domain plugin installs its agents too. The CLI installs an agent with
`npx @borghei/claude-skills add-agent <name>`, which also installs the skills it preloads and rewrites
`${CLAUDE_PLUGIN_ROOT}` to the skill install folder.

An agent may only use skills from its own domain **(checked)**. If a job needs another domain, say so
in **Out of scope** and name the agent or skill that covers it.

The old top-level `agents/<domain>/` files and the personas were retired in v5.0.0. The changelog has
the migration table. This folder now holds only this guide and the index in `README.md`.

## Frontmatter

```yaml
---
name: cs-data-analyst
description: Data analyst for CSV/JSON exports and SQL. Use proactively when the user shares a dataset, asks what the data says, or wants a query checked, before anyone draws conclusions from it.
tools: Read, Grep, Glob, Bash, Write, Edit
skills:
  - data-analyst
  - statistical-analyst
---
```

- `name`: `cs-` plus a role and the same as the file name **(checked)**. Do not reuse a skill's name.
- `description`: one or two sentences. Say what it does, then **when to use it**: "Use proactively
  when …" or "Use when …" **(checked)**. Claude Code delegates based on this line alone, so name the
  user's words and files that should trigger it. No examples, no marketing.
- `tools`: a comma-separated string **(checked)**. Grant only what the workflow uses. Never `Task` or
  `Agent`, because subagents cannot spawn subagents **(checked)**.
- `model`: leave it out so the agent runs on the user's model. Use `haiku` only for mechanical jobs.
  Never `opus` **(checked)**.
- `skills`: a YAML list of **bare skill names** (the `name:` in the skill's SKILL.md), at most four
  **(checked)**. Claude Code preloads each SKILL.md into the agent, so every name costs context.
- No other fields. Claude Code ignores unknown keys, so fields like `domain:` only mislead readers.

## Body template (at most 1,100 words **(checked)**)

```markdown
You are <role>. You <one-sentence job>. You work only from the user's files and the scripts below;
you never invent a number, a quote or a benchmark.

## Inputs
What you need, and where to find it (paths the user gave, files to Glob for). If a required input
is missing, stop and reply with the exact list of what is missing. Do not use sample data in its place.

## Workflow
1. Numbered steps. Each tool call is a real command:
   `python3 ${CLAUDE_PLUGIN_ROOT}/data-analyst/scripts/data_profiler.py --file <user file> --format json`
2. Say which output field drives the next decision.
3. When a script exits 2, report the input problem it printed. Do not retry with made-up input.

## Verify
Checks that run before you answer: re-run the gate after a fix, compare before and after, make sure
every number in the answer appears in a script's output or the user's data.

## Output
The exact shape of the final answer:
- **Verdict:** one line (PASS / FIX n issues / BLOCKED: reason)
- **Findings:** a table with the input quote, rule (threshold, source and year), and fix
- **Next actions:** at most three, ranked by impact
- **Artifact:** the paste-ready deliverable, or the path you wrote it to

## Out of scope
What this agent does not do, and who does (another cs-* agent or a skill).
```

## Rules

1. **Paths.** Refer to files only as `${CLAUDE_PLUGIN_ROOT}/<skill folder>/...`. Claude Code
   substitutes the plugin root when it loads the agent. Never use `../`, and never use a path inside
   this repo **(checked: every path must exist)**.
2. **Commands must run as written.** Use `python3`, never `python`. Every `--flag` must appear in the
   script's `--help` **(checked)**. Put user-supplied values in `<angle brackets>`.
3. **No canned numbers.** An agent never shows example metrics as findings. Every figure comes from a
   script run or the user's data, and everything else is labelled as an estimate with its basis.
4. **Verification is not optional.** An agent that writes or changes something re-runs the relevant
   check and reports the before/after result.
5. **One answer.** The final message follows **Output** exactly. It does not narrate the steps.
6. **Short.** Put domain knowledge in the skill's `references/`, not in the agent. The agent says
   which reference to read, when to read it, and what to take from it.

## Adding or changing an agent

1. Write `<domain>/agents/cs-<role>.md` from the template above.
2. `python3 scripts/agent_check.py <domain>/agents/cs-<role>.md` must print PASS.
3. Try it for real in Claude Code (`claude --plugin-dir <domain>`) on the skill's sample inputs.
   Check that it delegates from a plain request and that its answer follows **Output**.
4. Add it to `agents/README.md`, then run `python3 scripts/build_manifest.py` and
   `python3 scripts/generate_site.py`.
5. Commit as `feat(agents): add cs-<role>`.
