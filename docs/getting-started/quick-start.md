---
title: Quick Start
---

# Quick Start: Your First Skill in 5 Minutes

This guide walks you through using a Claude Skill from clone to first result.

## Step 1: Clone the Repository

```bash
git clone https://github.com/borghei/Claude-Skills.git
cd Claude-Skills
```

## Step 2: Pick a Skill

Browse the catalog and pick something relevant to your work.

| If you want to... | Try this skill |
|---|---|
| Review code quality | `engineering/code-reviewer` |
| Optimize your CLAUDE.md | `engineering/claude-code-mastery` |
| Analyze campaign ROI | `marketing/campaign-analytics` |
| Run a compliance audit | `ra-qm-team/soc2-compliance-expert` |
| Score features with RICE | `product-team/product-manager-toolkit` |

## Step 3: Run a Tool

Every skill includes Python CLI tools in its `scripts/` folder. Run one directly:

```bash
python3 engineering/code-reviewer/scripts/code_quality_checker.py engineering/code-reviewer/assets/sample_src   # or your own project directory
```

Output looks like:

```
Code Quality Report
  Overall Score: 78/100
  Files Analyzed: 42
  Issues: 3 critical, 7 warnings
  Top Issue: Missing error handling in api/routes.py:142
```

## Step 4: Use the SKILL.md with Your AI Assistant

=== "Claude Code"

    Reference the skill in your `CLAUDE.md`:
    ```markdown
    ## Skills
    - See engineering/code-reviewer/SKILL.md for code review workflows
    ```

    Or invoke directly:
    ```
    > Review this PR using engineering/code-reviewer/SKILL.md guidelines
    ```

=== "Cursor"

    Add to `.cursorrules`:
    ```
    When reviewing code, follow the frameworks in engineering/code-reviewer/SKILL.md
    ```

=== "Copilot"

    Reference in `.github/copilot-instructions.md`:
    ```markdown
    For code reviews, apply engineering/code-reviewer/SKILL.md standards
    ```

## Step 5: Explore Agents (Optional)

Agents are specialists that Claude Code delegates whole jobs to. Install a domain plugin (agents come with it), then ask in plain words:

```
> Review the architecture of this project
```

Claude hands the job to `cs-tech-lead`, which runs the skills' scripts on your files and returns one answer. See [agents/README.md](https://github.com/borghei/Claude-Skills/blob/main/agents/README.md) for the list.

## What's Next

- Browse the full [Skill Catalog](../skills/index.md) to find skills for your domain
- Read [Authoring Guide](../guides/authoring.md) to create custom skills
- Check [Starter Bundles](../guides/bundles.md) for pre-selected skill sets by role
