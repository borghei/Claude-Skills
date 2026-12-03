<p align="center">
  <img src="assets/header.svg" alt="Claude Skills" width="100%"/>
</p>

<h1 align="center">Claude Skills</h1>
<p align="center"><b>411 skills that turn your AI assistant into a specialist: board prep, product planning, compliance audits, code review, marketing and the rest of the business.</b></p>

<p align="center">
  <a href="https://github.com/borghei/Claude-Skills/stargazers"><img src="https://img.shields.io/github/stars/borghei/Claude-Skills?style=social" alt="GitHub Stars"></a>
  <a href="https://github.com/borghei/Claude-Skills/tags"><img src="https://img.shields.io/github/v/tag/borghei/Claude-Skills?sort=semver&label=version&color=blue" alt="Latest version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT_+_Commons_Clause-yellow.svg" alt="License: MIT + Commons Clause"></a>
  <img src="https://img.shields.io/badge/Works_with-11_AI_assistants-orange.svg" alt="Works with 11 AI assistants">
</p>
<p align="center">
  <img src="https://img.shields.io/badge/Skills-411-brightgreen.svg" alt="411 Skills">
  <img src="https://img.shields.io/badge/Domains-21-blue.svg" alt="21 Domains">
  <img src="https://img.shields.io/badge/Agents-16-purple.svg" alt="16 Agents">
  <img src="https://img.shields.io/badge/Python_Tools-1,099-informational.svg" alt="1,099 Python Tools">
  <img src="https://img.shields.io/badge/Compliance_Frameworks-18-red.svg" alt="18 Compliance Frameworks">
</p>

## Add it to your assistant

Pick the place you already work. The first two need no terminal.

| Where you work | How to add it |
|---|---|
| **Claude desktop app** | Open **Customize** (bottom-left) → **Browse plugins** → enter `borghei/Claude-Skills`. Every skill is then available in your conversations. |
| **Claude.ai, ChatGPT or Gemini in the browser** | Open the [skill library](https://borghei.github.io/Claude-Skills), pick a skill and click **Try it now** to copy its prompt, or **Save to my AI** to keep it as a Claude Project or Custom GPT. |
| **Claude Code** | `/plugin marketplace add borghei/Claude-Skills`, then install the set you need, e.g. `/plugin install c-level-skills@claude-code-skills` |
| **Cursor, Codex, Gemini CLI, Copilot, Windsurf, Cline, Goose, Aider** | `npx @borghei/claude-skills add board-deck-builder` puts one skill in the right folder for your assistant. Find skills with `npx @borghei/claude-skills search "board"`. Needs Node 18+. |

Manual install, the MCP server and per-tool details: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## See one run

A founder with a board meeting on Thursday asks:

> *"Board meeting Thursday. Here are this quarter's numbers. Build the metrics page and tell me what the board will push on."*

The `board-deck-builder` skill first asks the questions that change the deck: which kind of meeting this is, what the headline is, and what you need the board to decide. Then it runs its own tool on your numbers:

```text
$ python3 scripts/metrics_dashboard_generator.py assets/sample_metrics.json

Read 5 metric(s)
Summary: 4G / 1Y / 0R / 0 no-status

Metric                     Actual     Target       Prev     Var%  RAG Trend  Owner
ARR                         $2.4M      $2.3M     $1.97M    +4.3%  [G] Up     CRO
NRR                          112%       110%       108%    +1.8%  [G] Up     CRO
Burn Multiple                1.8x         2x       2.1x   -10.0%  [G] Down   CFO
Headcount                      24         25         21    -4.0%  [G] Up     CHRO
Runway                      16 mo      18 mo      19 mo   -11.1%  [Y] Down   CFO
```

Runway is the one yellow, so that's where the board will push. The skill frames it with its bad-news structure (state it, own it, show you understand it, present the fix) and drafts the deck section by section, from the executive summary to the asks. The numbers come from the tool, not the model, so they are the same every time you run it.

The same holds across the library: every tool reads your file, says what it read, and ends in a
verdict (`PASS`, `FIX n issues`, or `BLOCKED` with what is missing) and an exit code you can gate CI
on. A cold email with unrendered merge tags, from the bundled sample:

```text
$ python3 marketing/cold-email/scripts/deliverability_checker.py marketing/cold-email/assets/flawed_email.txt --first-name Dana --company Ledgerline

FIX 13 issue(s) (3 hard)
Read: 93 body words, 7 sentences, 2 link(s), subject present, 0 header(s).
Not checked: headers (plain-text input): one-click unsubscribe and SPF/DKIM/DMARC; pass a raw .eml to check them

1. [hard] merge-tag: "Hi {{first_name}},"
   unrendered token {{first_name}}. rule: an unrendered token tells the reader this is a mail merge
   Fix: "Hi Dana,"
...
```

It then prints the rewritten email. Missing input is reported as not checked, never scored as zero.

## Pick your starting point

In the Claude desktop app everything is already included; just ask. In Claude Code, add the set that matches the work:

| What you want to do | Add | Agent that runs it end to end | Try asking |
|---|---|---|---|
| Fix a landing page, cold email or ad that isn't converting | `marketing-skills` | `cs-growth-marketer` | "Why isn't `landing.html` converting? Fix the copy." |
| Audit copy, SEO and social profiles | `marketing-skills` | `cs-content-strategist` | "Audit this page's copy and on-page SEO" |
| Trust a data export, read an A/B test | `data-analytics-skills` | `cs-data-analyst`, `cs-data-scientist` | "Can I trust `orders.csv`? Did the pro plan convert better?" |
| Critique a design, check contrast and accessibility | `product-skills` | `cs-design-lead` | "Critique this signup flow against usability heuristics" |
| Prepare a board meeting, runway or fundraise | `c-level-skills` | `cs-ceo-advisor` | "Build the metrics page for Thursday's board meeting" |
| Plan and ship product work: specs, priorities, roadmaps | `pm-skills`, `product-skills` | `cs-product-manager` | "Write a PRD for bulk export, then RICE-score these five requests" |
| Get ready for an audit: SOC 2, ISO 27001, GDPR, EU AI Act | `ra-qm-skills` | `cs-compliance-officer` | "Where are we short for SOC 2 Type II?" |
| Review and ship code | `engineering-advanced-skills` | `cs-tech-lead`, `cs-security-engineer` | "Review this branch and tell me what else it could break" |
| Pipeline, pricing and churn | `business-growth-skills` | `cs-revenue-lead` | "Which deals in this CRM export are at risk?" |

Install any of them with `/plugin install <name>@claude-code-skills`; the plugin brings its agents. Claude hands work to an agent when your request matches it, or you can name one.

## What's inside

**Leadership and business:** [C-Level Advisory (31)](c-level-advisor/) · [Business & Growth (21)](business-growth/) · [Business Operations (6)](business-operations/) · [Finance (4)](finance/) · [Sales (5)](sales-success/) · [HR (4)](hr-operations/) · [Vertical Advisors (7)](vertical-advisors/)

**Product and engineering:** [Project Management (74)](project-management/) · [Product Team (15)](product-team/) · [Engineering (100)](engineering/) · [Data (8)](data-analytics/)

**Compliance and legal:** [Compliance & Quality (27)](ra-qm-team/) · [Legal (17)](legal/)

**Content and everyday work:** [Marketing (46)](marketing/) · [LinkedIn tools (12)](tools/) · [Personal Productivity (14)](personal-productivity/) · [Documents (4)](documents/) · [Markdown to HTML (4)](markdown-html/) · [Research (4)](research/) · [Research Ops (5)](research-ops/) · [Workflow (3)](workflow/)

[Every skill, with descriptions →](https://borghei.github.io/Claude-Skills/skills/)

What sets it apart:

- **Regulated work, not just code.** SOC 2, ISO 13485, MDR, FDA, EU AI Act, NIS2, DORA, HIPAA and GDPR, with gap analyses and audit-ready output.
- **Tools that compute.** 1,099 Python tools do the scoring, sizing and checking, using only the standard library, so you can also run them in CI.
- **Asks before it writes.** Skills that produce a deliverable confirm the two or three inputs that change it, so you don't get a polished document built on a guess.

## More ways to use it

- **16 agents** run several skills end to end and answer with one verdict, findings with a fix each and at most three next actions. They never fill a gap with sample data. List them with `npx @borghei/claude-skills agents`, add one with `npx @borghei/claude-skills add-agent cs-growth-marketer`. [All 16, and what replaced the v4 agents and personas →](agents/README.md)
- **26 slash commands** for common jobs: `/prd`, `/rice`, `/retro`, `/sprint-plan`, `/tech-debt`, `/security-scan`, `/changelog` and more. See [docs/commands/](docs/commands/).

Docs: [website](https://borghei.github.io/Claude-Skills) · [skills reference](docs/skills-reference.md) · [agents reference](docs/agents-reference.md) · [usage guide](docs/USAGE.md) · [installation](docs/INSTALLATION.md) · [standards](standards/)

## Contributing

Contributions are welcome. Fork the repo, write a skill that follows the [Skill Authoring Standard](standards/skill-authoring-standard.md), include its Python tools and frontmatter, and open a PR. See [CONTRIBUTING.md](CONTRIBUTING.md).

| Contributor | GitHub |
|-------------|--------|
| Alan Pope | [@popey](https://github.com/popey) |
| Izzy | [@weemax](https://github.com/weemax) |
| Rohan (Tessl) | [@rohan-tessl](https://github.com/rohan-tessl) |

Thanks to [@rishaankgupta](https://github.com/rishaankgupta) for responsibly disclosing a shell-injection vulnerability (CWE-78) in the `claude-code-review.yml` workflow template. The fix hardened every workflow template against the same pattern.

## License

**MIT + Commons Clause.** Free for open-source, personal, education and internal business use. It can't be sold or repackaged as a paid product. See [LICENSE](LICENSE).
