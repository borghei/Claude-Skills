# UX Writing

Audit interface microcopy in your own files: HTML, JSX/TSX, Vue, or a strings JSON/YAML file. Every
finding quotes the string with `file:line`, names the rule and proposes a rewrite. A second tool writes
a terminology and voice sheet from your glossary and checks it for contradictions. Python standard
library only. The full guide is [SKILL.md](SKILL.md).

**What it does not do:** it does not read dynamic strings (`{t('key')}`), judge translation quality or
test with screen readers. Point it at the strings file as well as the markup.

## Quick start

From this folder, on the bundled samples:

```bash
python3 scripts/copy_audit.py assets/flawed_checkout.html --glossary assets/sample_glossary.json
python3 scripts/copy_audit.py assets/flawed_strings.json --glossary assets/sample_glossary.json
python3 scripts/copy_audit.py assets/sample_strings.json assets/sample_checkout.html
python3 scripts/copy_audit.py assets/flawed_strings.yml --budget button=24 --format json
python3 scripts/voice_sheet.py assets/sample_glossary.json --output voice-sheet.md
```

Swap a sample for your own file in the same shape. Every tool takes `--format json` and `--help`.

| Tool | You hand it | You get |
|---|---|---|
| `copy_audit.py` | UI files or strings files, optional glossary | Vague labels, blaming or dead-end errors, empty states without action, banned terms, case and punctuation drift, translation overflow, placeholder-as-label, plus a rewrite table |
| `voice_sheet.py` | A glossary JSON (with an optional `_voice` object) | A markdown terminology and voice sheet, and a list of glossary contradictions |

## Exit codes

`0` clean, `1` findings to act on, `2` unusable input (one `BLOCKED:` line on stderr, never a traceback).
Each input has a sound, a flawed and a malformed sample; `assets/contract.json` lists the runs CI checks.

Rules marked "internal heuristic" are rules of thumb. Translation ratios and slot budgets are planning
figures in `references/ux-writing-limits.json`: check them against current guidance and your own measurements.

## Install

```bash
# Claude Code plugin (all product-team skills and agents)
/plugin marketplace add borghei/Claude-Skills
/plugin install product-team-skills@claude-code-skills

# or this skill alone
npx @borghei/claude-skills add ux-writing
```
