# Community Marketing

Check a draft post against a community's pasted rules before you post it, and read your own activity
history for promotional share, cadence and engagement. Two command-line tools, Python standard library
only. The full guide is [SKILL.md](SKILL.md).

**What it does not do:** it does not post, log in, fetch rules, scrape a community or read an API. You
paste the rules and export your history; the tools judge what you gave them.

## Quick start

From this folder, on the bundled samples:

```bash
python3 scripts/draft_checker.py assets/flawed_draft.md --rules assets/sample_rules.txt --own-domain brightleaf.example
python3 scripts/draft_checker.py assets/sample_draft.md --rules assets/sample_rules.json --platform reddit
python3 scripts/account_history.py assets/flawed_history.csv
python3 scripts/account_history.py assets/sample_history.csv --max-promo-share 0.2
```

Every tool takes `--format json` and `--help`. Exit codes: `0` clean, `1` findings, `2` unusable input
(one `BLOCKED:` line on stderr). `assets/contract.json` lists the sound, flawed and malformed runs CI checks.

| Tool | You hand it | You get |
|---|---|---|
| `draft_checker.py` | Draft (markdown/text) and the community's rules (text or JSON) | Rule conflicts quoting the rule and your text, link and promotion density, value-before-ask, title clarity, disclosure, a list of rules to check by hand |
| `account_history.py` | CSV: date, community, type, promotional, score | Promotional share vs your ratio, cadence per community, engagement vs your own median |

Thresholds marked "internal heuristic" are rules of thumb, not community rules. Platform limits are in
`references/platform-limits.json` with sources; check the current guidelines.

## Install

```bash
/plugin marketplace add borghei/Claude-Skills
/plugin install marketing-skills@claude-code-skills

# or this skill alone
npx @borghei/claude-skills add community-marketing
```
