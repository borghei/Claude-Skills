---
title: Architecture
---

# Repository Architecture

## Directory Layout

```
Claude-Skills/
├── .claude/                  # Claude Code configuration
│   ├── agents/               # 6 subagents (code-reviewer, qa, docs, etc.)
│   └── commands/             # 26 slash commands
├── agents/                   # guide + index only; the 16 agents live in each domain's agents/ folder
├── engineering/              # 86 engineering skills + 245 tools
├── marketing/                # 38 marketing skills + 115 tools
├── c-level-advisor/          # 26 C-level skills + 73 tools
├── product-team/             # 8 product skills + 15 tools
├── project-management/       # 22 PM skills + 53 tools
│   ├── discovery/            # Brainstorming, assumption mapping
│   └── execution/            # PRDs, OKRs, roadmaps, release notes
├── ra-qm-team/              # 21 compliance skills + 38 tools
├── business-growth/          # 16 growth skills + 48 tools
├── finance/                  # 4 finance skills + 12 tools
├── data-analytics/           # 8 analytics skills + 35 tools
├── sales-success/            # 5 sales skills + 15 tools
├── hr-operations/            # 4 HR skills + 12 tools
├── standards/                # Best practices library
├── templates/                # Templates + 12 sample GitHub workflows
├── scripts/                  # Skill installer + utilities
├── docs/                     # MkDocs documentation site
├── skills.json               # Machine-readable skill catalog
├── CLAUDE.md                 # Claude Code config
├── AGENTS.md                 # Codex/Jules config
├── .cursorrules              # Cursor config
├── .windsurfrules            # Windsurf config
├── .clinerules               # Cline config
├── .goosehints               # Goose config
└── GEMINI.md                 # Gemini config
```

## Skill Package Pattern

Each skill is a self-contained folder:

```
skill-name/
├── SKILL.md              # Master documentation
├── scripts/              # Python CLI tools (no ML/LLM calls)
├── references/           # Expert knowledge bases
└── assets/               # User templates
```

**Knowledge flow:** `references/` (expert knowledge) feeds into `SKILL.md` (workflows), which are executed via `scripts/` (automation), and applied using `assets/` (templates).

## Agent Architecture

### Subagents (.claude/agents/)

Subagents run autonomously within Claude Code. They have full tool access and can read/write files, run commands, and interact with git.

### Agents (`<domain>/agents/`)

Sixteen `cs-*` Claude Code agents ship inside the domain plugin whose skills they preload, for example `marketing/agents/cs-growth-marketer.md`. Claude delegates to them from their description. See `agents/README.md` for the index and `agents/CLAUDE.md` for the authoring guide. The old personas were retired.

## Data Files

| File | Purpose |
|---|---|
| `skills.json` | Machine-readable catalog of all 411 skills with metadata |
| `CHANGELOG.md` | Version history and release notes |
| `CONTRIBUTING.md` | Contribution guidelines |
| `LICENSE` | MIT + Commons Clause license |

## Configuration Files

Each AI platform reads a different config file at the project root:

| File | Platform |
|---|---|
| `CLAUDE.md` | Claude Code |
| `AGENTS.md` | OpenAI Codex, Jules |
| `.cursorrules` | Cursor |
| `.github/copilot-instructions.md` | GitHub Copilot |
| `GEMINI.md` | Google Gemini |
| `.windsurfrules` | Windsurf |
| `.clinerules` | Cline |
| `.goosehints` | Goose |

## Design Principles

1. **Skills are products** -- Each skill is deployable as a standalone package
2. **Algorithm over AI** -- Deterministic analysis (Python scripts) over LLM calls
3. **Standard library only** -- No pip dependencies for maximum portability
4. **Self-contained** -- No inter-skill dependencies
5. **Template-heavy** -- Ready-to-use templates that users customize
