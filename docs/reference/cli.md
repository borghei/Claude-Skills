---
title: CLI Reference
---

# CLI Reference

## Skill Installer

The skill installer is a Python CLI tool for managing skill installation and updates.

**Location:** `scripts/skill-installer.py`

### Commands

#### install

Install a skill into your project.

```bash
python3 scripts/skill-installer.py install <skill-name> [options]
```

| Option | Description | Default |
|---|---|---|
| `--agent`, `-a` | Target agent: `claude`, `cursor`, `vscode`, `copilot`, `codex`, `goose`, `project` | `project` |
| `--auto-update` | Enable automatic updates for this skill | off |
| `--force`, `-f` | Allow multiple skills from the same group | off |
| `--json` | Output JSON | off |

**Examples:**

```bash
# Install one skill for Claude Code
python3 scripts/skill-installer.py install senior-fullstack --agent claude

# Install a skill for Cursor
python3 scripts/skill-installer.py install code-reviewer --agent cursor

# Install a second skill from the same group
python3 scripts/skill-installer.py install senior-qa --agent claude --force
```

#### list

List all available skills with metadata.

```bash
python3 scripts/skill-installer.py list --group engineering
```

| Option | Description |
|---|---|
| `--group`, `-g` | Filter by domain group (e.g., `engineering`, `marketing`) |
| `--json` | Output JSON |

#### update

Update installed skills to the latest version (all of them when no name is given).

```bash
python3 scripts/skill-installer.py update senior-fullstack --agent claude
```

#### status and uninstall

```bash
python3 scripts/skill-installer.py status --agent claude
python3 scripts/skill-installer.py uninstall senior-fullstack --agent claude
```

## Python Tool Conventions

All Python tools in `scripts/` folders follow these conventions:

```bash
python3 path/to/tool.py <input> [options]
```

### Common Options

Most tools support these flags:

| Flag | Description |
|---|---|
| `--format json` | Output as JSON (default: human-readable text) |
| `--format text` | Output as human-readable text |
| `-h`, `--help` | Show help message |
| `--verbose` | Verbose output |

### Exit Codes

| Code | Meaning |
|---|---|
| `0` | Clean: nothing to report |
| `1` | Findings: the tool ran and found something (a gate failed) |
| `2` | Bad input: missing or malformed file, invalid arguments; one-line message, no traceback |

### Examples

```bash
# Code quality analysis
python3 engineering/code-reviewer/scripts/code_quality_checker.py engineering/code-reviewer/assets/sample_src

# CLAUDE.md optimization
python3 engineering/claude-code-mastery/scripts/claudemd_optimizer.py CLAUDE.md

# Financial analysis
python3 finance/financial-analyst/scripts/dcf_valuation.py finance/financial-analyst/assets/sample_dcf.json

# Security scanning
python3 engineering/senior-security/scripts/secret_scanner.py engineering/senior-fullstack/assets/flawed_project --format json   # exit 1: secrets found
```
