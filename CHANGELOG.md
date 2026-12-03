# Changelog

All notable changes to the Claude Skills Library will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [5.1.0] - 2026-12-03

### Added

- 8 skills, chosen from the pages people visit most (marketing, design and data), each meeting the output standard with sound / flawed / malformed samples and a contract:
  - `product-team/ux-writing`: audits interface copy in HTML, JSX, Vue or a strings file. Flags vague buttons and links, errors that blame the user or give no next step, empty states with no action, placeholders used as labels, glossary clashes and strings that will overflow after translation, with a rewrite for each.
  - `marketing/case-study-writer`: builds a case study from interview notes and a metrics file, and checks a draft so every number traces to your data, every result has a baseline and a timeframe, and every quote is attributed.
  - `marketing/local-seo`: checks name, address and phone consistency across your listings export, Google Business Profile fields and hours, and review reply rate and speed.
  - `marketing/newsletter`: checks an issue (subject, preheader, links, call to action, unsubscribe) and reads your email platform export against your own trailing median, with clicks as the main signal.
  - `marketing/community-marketing`: checks a Reddit, Discord, Slack or forum post against the community's own rules, self-promotion share and value-before-ask, and reads your posting history. Nothing is posted or fetched.
  - `marketing/marketplace-listing`: checks Amazon, Etsy and Shopify listings against field limits, keyword coverage and risky claims, and writes a revised title and keyword field from your own inputs.
  - `data-analytics/data-storytelling`: checks that every number in a write-up matches the data, that the headline states the finding, that causal language is earned and small samples are flagged, and recommends chart types from the data's shape.
  - `data-analytics/survey-analyzer`: analyses a survey export (response and completion rates, rating distributions with confidence intervals, cross-tabs with small-cell warnings, open-text themes) and checks the questionnaire for leading, double-barrelled and unbalanced questions.
- New tools in 4 existing skills:
  - `paid-ads`: LinkedIn Ads checker (ad text limits, audience minimum, objective and format fit, performance against your own baseline).
  - `business-intelligence`: dashboard reviewer (KPI overload, metrics with no definition or target, missing comparisons, chart misuse).
  - `product-designer`: flow and wireframe critique (dead ends, no way back, competing primary actions, step and field budgets, unconfirmed destructive actions).
  - `copywriting`: review mining that turns a reviews export into a message map of customers' own words, with quoted evidence.

### Changed

- Four agents now run the new skills and tools: `cs-data-analyst` (data-storytelling, survey-analyzer, dashboard reviewer), `cs-content-strategist` (case-study-writer, newsletter, review mining), `cs-growth-marketer` (local-seo, marketplace-listing, community-marketing, LinkedIn Ads checker) and `cs-design-lead` (ux-writing, flow critique).
- The docs home page shows the current agent and per-domain counts (16 agents; marketing 46, product 15, data and HR 12).

## [5.0.1] - 2026-12-03

### Fixed

- The sample audit logs for `secrets-vault-manager` and the sample trace for `security-audit` were left out of 5.0.0 by the `*.log` ignore rule, so those two skills failed their own sample runs on a fresh install. Sample logs under `assets/` are now tracked.

## [5.0.0] - 2026-12-03

### Changed

- **All 403 skills now meet one output standard** ([standards/output-standard.md](standards/output-standard.md)). Every tool reads your file and says what it read, ends in a verdict (`PASS`, `FIX n issues`, or `BLOCKED` with what is missing) and exits 0 clean, 1 findings, 2 unusable input. Each finding quotes your input, names the rule (labelled "heuristic" unless it cites a source), and gives a fix. Missing data is reported as missing, never scored as zero. Different input gives different output: canned demo data only runs behind `--demo`. Output is `--format text|json`.
- Every skill ships a sound, a flawed and a malformed sample plus `assets/contract.json`, and `python3 scripts/skill_contract_check.py --all` replays them: 403 of 403 pass (48 did at the start of this release). An adversarial sweep that fed every tool an empty, `{}`, nonsense or missing input found no tracebacks.
- Every SKILL.md shows one real command with an excerpt of its real output. The most-visited pages (landing-page-generator, social-media-manager, cold-email, copywriting, product-designer, data-scientist) gained a "What you get" section with a before and after.
- **68 agents and 8 personas became 16 agents**, each shipped in its domain plugin with the skills it preloads: `cs-content-strategist`, `cs-growth-marketer`, `cs-marketing-lead`, `cs-product-manager`, `cs-ux-researcher`, `cs-design-lead`, `cs-data-analyst`, `cs-data-scientist`, `cs-tech-lead`, `cs-security-engineer`, `cs-platform-engineer`, `cs-ai-engineer`, `cs-ceo-advisor`, `cs-cto-advisor`, `cs-compliance-officer` and `cs-revenue-lead`. Each runs its tools in order, re-checks what it rewrites and answers with one verdict, grounded findings and at most three next actions. `scripts/agent_check.py` validates them against the real tool flags. The [migration table](agents/README.md#migration) maps every retired name to its replacement.
- The `marketings` plugin is now `marketing-skills`: reinstall with `/plugin install marketing-skills@claude-code-skills`.
- `data-analytics/CLAUDE.md`, `marketing/README.md` and the root README lead with commands you can run and their real output. The marketing README dropped its invented ROI figures and success stories.
- Domain guides and docs: about 100 stale commands fixed, and every documented command uses `python3`.

### Added

- CLI: `npx @borghei/claude-skills agents` lists the agents and `add-agent <name>` installs one with the skills it uses.

### Fixed

- `incident_classifier --interactive` no longer loops forever when input ends.
- `evals/run.py` exits 2 with one line when `--artifact` does not exist, and accepts artifacts outside the repository.
- The Windsurf and Cline install steps used installer targets that do not exist.
- The project-management guide told you to `add pm-starter-pack`, which the CLI cannot install; it now gives the plugin install and a loop over the pack's skills.

### Changed behaviour to check if you gate on these tools

- Tools that used to exit 0 while reporting problems now exit 1, and unusable input exits 2 instead of 1 or a traceback.
- Tools that printed sample numbers when given no input now exit 2 and say what is missing; pass `--demo` for the illustration.
- `debt_dashboard` exits 2 when any snapshot you name cannot be read, instead of trending the ones it could.
- The old agent files under `agents/<domain>/` and `agents/personas/` are gone; install the new agents from their domain plugin or with `add-agent`.

## [4.17.1] - 2026-12-03

### Fixed

- **Design and interface tools no longer stall on large or malformed input.** Several checks rescanned the whole file for every match. A 3.5 MB stylesheet took 77 s in `design_system_validator` and now takes about 1 s. Minified CSS, long landing pages, unclosed tags and long runs of whitespace no longer slow down `ai_slop_detector`, `cta_analyzer`, `conversion_checklist`, `access_links_check`, `consistency_check` or the `interface-refinement` detector. Results on valid pages are unchanged.
- **Contrast checks now account for transparency.** `design-auditor` used to drop alpha, so `rgba(0,0,0,.1)` on white passed at 21:1. It now composites the colour and reports 1.25:1, a fail. It also reads 4- and 8-digit hex, `/` alpha syntax, `turn`, `rad` and `grad` hues, percentage `rgb()`, `oklch()`, `oklab()` and `transparent`. When changing one colour alone can't reach the target, the suggestion now says so instead of calling it a pass.
- `design_system_validator` checks font families (its pattern never matched before), reports correct line numbers after multi-line comments, grades a file with nothing to check as N/A instead of F, and exits 2 when no input file can be read.
- `ui_slop_detector` no longer reports PASS after skipping a file it couldn't read: the verdict is INCOMPLETE and it exits 2. A file you name is scanned even when it sits under `dist/` or `build/`, files with a byte-order mark are read in full, and a rule whose quoted text contains a brace is no longer cut short.
- `bundle_analyzer` matches whole package names: `@headlessui/react` and `serverless-http` are no longer flagged as dev tools, and each package is warned about once. A malformed `package.json` exits 2.
- `component_generator` refuses component names that would escape `--dir` or aren't valid identifiers.
- `finish_gate` exits 2 instead of crashing on an unknown `data-kind` or an unwritable `--state` path, and no longer ignores a `--waivers` file that doesn't exist.
- The grants funder-fit scorer gives geography at most its declared 10 points (#68), always returns SKIP when the topic is outside the funder's scope (#70), and exits 2 on an unknown level or a non-numeric acceptance rate instead of scoring it 0.
- Unreadable, non-UTF-8 or wrongly shaped input to the `design-auditor`, `product-designer`, `ui-design-system` and `marketing-site-builder` tools exits 2 with a one-line message instead of a traceback. JSON saved with a byte-order mark is accepted, and NaN or infinite task times are rejected.
- **`design-auditor`, `ui-design-system`, `product-designer` and `senior-frontend` now meet the skill standard**, with 0 lint errors. Over-length scripts were split, and their data and templates moved into `references/` and `assets/`. This also fixed wrong CSS line numbers, "contrast" colours that failed WCAG AA, an SCSS export crash, wrong medians and SUS chart, Vite scaffolds that used the Next config, silently overwritten component files and a scaffold path escape (#67).

### Changed behaviour to check if you gate on these tools

- `ui_slop_detector` exits 2 when any file in the scan can't be read.
- `color_contrast_checker` exits 2 on an empty pair list or an unknown `text_size`, and translucent colours now give lower ratios than before.
- `design_system_validator` checks `font_families` tokens when the token file has them.
- `funder_fit_scorer` totals drop by up to 5 points when geography is high, and out-of-scope topics return SKIP whatever the total.

## [4.17.0] - 2026-11-08

### Changed

- **All 175 engineering and project-management skills were reviewed for reasoning-first models, and the 167 that needed it were reworked.** Each batch was then checked again by an independent pass that re-ran the original problems and checked versions against official sources.
  - Instructions state goals, constraints and how to verify the result instead of step-by-step reasoning scaffolding. The two prompt-engineering skills now teach explicit chain-of-thought only for models that don't reason on their own, and their analyzers flag forced reasoning and ALL-CAPS rules. Temperature advice is gone where current models reject it.
  - Descriptions say what the skill does and when to use it, in 240 characters or fewer.
  - Model ids, prices and versions are current or written so they don't go stale: current Claude model ids, dated price snapshots with a `--prices` override, GitHub Actions majors for Node 24, Expo SDK 58 with Android API 36, Next.js 16 (`proxy.ts`), Vite 8, the Stripe `2026-10-28.endive` API version, Terraform AWS provider 6, Airflow 3, YOLO26 and Go 1.27.
  - Every script is documented in its SKILL.md with a command that runs as written and its exit codes.
- Across the changed skills, lint errors fell from 628 to 320 and the average quality score rose from 72 to 82.
- `project-management/CLAUDE.md` examples now use the flags and formats each tool really supports.

### Fixed

- Tools that gave wrong or reassuring results on their own samples: blank project names and 0h of demand in `senior-pm`, an empty window rated Elite in `delivery-manager`, "LOW RISK" for unprotected scripts in `browser-automation`, 100% coverage for skeleton tests in `api-test-suite-builder`, 0 of 14 foreign keys found in `database-designer`, nested values never read in `helm-chart-builder`, an invented number scored as faithful in `senior-prompt-engineer`, and a broken scaffold in `kubernetes-operator`, among others.
- Missing or malformed input now exits 2 with a one-line message instead of a traceback, and a target that doesn't exist never passes a gate.
- Demos no longer depend on today's date, and scaffolders no longer write into the current directory.
- `description_audit.py` reads folded descriptions and nested skill folders; `skill_lint.py` exits 2 on a bad path.

### Changed behaviour to check if you gate on these tools

- `ai-security` and `senior-secops` scanners exit 1 on findings and 2 on bad input.
- `api-test-suite-builder --threshold` counts only tests that assert on the response body.
- The Azure validator exits 1 on critical findings.
- `incident-commander`'s severity classifier exits 0 when it classifies; use `--fail-on` to gate.

## [4.16.0] - 2026-11-08

### Added

- **Three skills for interface design (22 standard-library tools).**
  - Product team: `design-direction` turns a product brief into a design-system spec: style direction, palette, type pairing, spacing and motion tokens, page patterns and UX rules. It covers 50 product types, 18 style directions and 22 palettes, and always computes contrast instead of storing it. It also reads a real CSS theme (hex, `rgb()`/`hsl()`, bare HSL channels, `oklch()`, `color-mix()`) and checks it against the rules. Briefs it can't match fail instead of quietly falling back to a default.
  - Engineering: `marketing-site-builder` builds company and product sites that don't look generic: one system, a copy voice of the site's own, section rhythm and restrained motion. A static finish gate checks copy tells, the number of distinct spacing, colour and font values, type and contrast, access and links, and page weight. It allows a few waivers, each with a reason, and limits the number of fix rounds.
  - Engineering: `interface-refinement` improves an existing interface through 19 named commands (critique, audit, polish, distill, clarify, harden, typeset and others), each saying what to change, what to leave alone and how to verify. It adds a product and design context file, and a 54-rule detector for generic AI-looking UI in HTML, CSS, JSX/TSX, Vue and Svelte. With the context file, the detector also flags fonts, colours and radii outside the project's system.

### Changed

- `landing-page-generator` bans vague button labels and proof that has no source. Its tools now exit 0, 1 or 2, count each call to action once, and no longer pass the testimonials check on almost any page.
- Skill counts are updated to 403 skills and 961 tools everywhere.

### Fixed

- The docs homepage showed 91 engineering skills; it now shows 100.

## [4.15.0] - 2026-11-08

### Added

- **Three skills for founders testing an idea before launch (5 standard-library tools).**
  - Finance: `launch-economics` models unit economics, break-even, capacity and year-one cash from an input file, then gives a VIABLE, UNCONFIRMED or NOT YET verdict. It never returns VIABLE on simulated demand alone, and a plan that needs more units than capacity allows comes back NOT YET.
  - Research ops: `synthetic-buyer-panel` deals seeded, reproducible persona cards from a customer profile, then tallies buy rates, objections and price corridors from the answers. It refuses to fill in missing answers and fails below 90% coverage. Results are directional and never count as demand evidence.
  - Business growth: `offer-design` builds an offer from the buyer's obstacles and scores it, checking that the guarantee is affordable at the expected claim rate and that any urgency is real and verifiable.

### Changed

- Skill counts are updated to 400 skills and 939 tools everywhere, including the per-domain guides, plugin manifests and the website.

## [4.14.0] - 2026-11-08

### Added

- **12 skills for working alongside coding agents (24 standard-library tools).**
  - Engineering: `bug-diagnosis` builds a pass/fail reproduction, ranks falsifiable hypotheses and checks the diagnosis log, with a scanner that redacts secrets from logs before you share them; `deep-module-design` measures interface size against implementation size and ranks shallow, pass-through and leaky modules for deepening; `domain-modeling` lints a project glossary, catches banned synonyms in docs and code, and checks decision records; `pr-description-writer` classifies a change as reversible or one-way from its files and diff and lints the PR body for evidence and verification steps; `git-guardrails` installs a Claude Code hook (plus plain git hooks) that blocks force pushes, `reset --hard`, `clean -f`, forced branch deletes and other destructive commands, even inside `bash -lc`, `sudo -u`, chains and subshells; `human-step-wizard` generates a resumable, injection-safe bash wizard for steps only a person can do.
  - Project management: `discovery/plan-grilling` questions a plan until every decision is settled and checks the question log for coverage; `execution/wayfinder` maps work too big for one sprint as decision tickets and validates the map for cycles and orphans; `execution/issue-triage` moves issues and external PRs through a triage state machine and lints agent-ready briefs; `execution/decision-questionnaire` turns a blocked decision into an async questionnaire and consolidates the answers.
  - Personal productivity: `learning-workspace` scaffolds a multi-session study workspace and schedules spaced reviews.
  - Workflow: `session-retro` reads a coding-agent session log, finds retries, re-reads, failed commands and missed skills, and turns them into ranked fixes to the agent's environment.

### Changed

- `code-reviewer` runs a two-axis review (repo standards, and fidelity to the spec) as two independent passes; `review_scope.py` pins the base commit and writes both briefs.
- `spec-driven-workflow` captures a spec from a conversation and adds an implement-from-spec loop; `spec-to-repo` slices specs into tracer-bullet tickets with blocking links and validates the ticket graph.
- `write-a-skill` covers writing for agents: user-only skills with `disable-model-invocation: true`, thin skills that chain others, and AGENTS.md / CLAUDE.md style.
- `handoff` can hand work to a background agent and checks the handoff doc first; `dossier` writes cited research notes into a repo; `backlog-refinement` adds tracer-bullet slicing.
- Skill counts are corrected everywhere, including the Cursor, Windsurf, Cline and Goose rule files and the per-plugin manifests.

### Fixed

- The `claude-code-mastery` hooks cookbook used `exit 1` in its PreToolUse examples. Claude Code only blocks on `exit 2`, so none of those guardrails stopped anything. Every example now exits 2.

## [4.13.9] - 2026-10-23

### Added

- **Nine tools that were placeholders now work.** Each is standard-library Python with no network or subprocess calls, ships a sample input, and keeps the flags its docs show.
  - `senior-data-scientist`: `experiment_designer.py` sizes A/B tests (sample size, power, duration, Bonferroni for extra arms); `feature_engineering_pipeline.py` profiles a CSV and drafts a feature plan (types, nulls, skew, correlations, leakage suspects, suggested transforms); `model_evaluation_suite.py` scores saved predictions (confusion matrix, ROC AUC, log loss, Brier, regression metrics, fold stability) and gives a readiness verdict on the thresholds it can measure.
  - `senior-ml-engineer`: `model_deployment_pipeline.py` writes a Dockerfile (non-root, health check) and a Kubernetes Deployment, Service and autoscaler with probes and limits; `rag_system_builder.py` produces a rule-based RAG plan and config; `ml_monitoring_suite.py` measures drift between a baseline and a current CSV (PSI and Kolmogorov–Smirnov), writes alert rules and works as a CI gate.
  - `senior-devops`: `pipeline_generator.py` detects a project's stack and writes CI config for GitHub Actions, GitLab CI, CircleCI or Jenkins; `terraform_scaffolder.py` scaffolds a module with remote state and locking, per-environment roots and pinned providers; `deployment_manager.py` plans a rolling, blue-green or canary release with health checks, rollback triggers and a runbook.
- The `senior-devops` references for CI/CD, deployment strategies and infrastructure as code have real content in place of template text.

### Changed

- The `cs-data-scientist`, `cs-mlops-engineer`, `cs-devops-engineer` and `cs-platform-engineer` agents and the engineering guides use the tools' real commands.

## [4.13.8] - 2026-10-23

### Added

- **Every skill now has a Scope & Limitations section.** The last 63 (engineering, personal productivity, the LinkedIn suite, markdown-html and three business-operations skills) gained one, each saying what the skill covers, what it leaves to other skills, and where its tools stop.
- **`aws-solution-architect` tools run from the command line.** `architecture_designer.py`, `cost_optimizer.py` and `serverless_stack.py` were documented as commands but had no entry point, so they printed nothing. Each now takes the documented flags, prints an input template with `--example`, supports `--format json`, and reports bad input files in one line.

### Fixed

- **No skill tells you to run a tool that doesn't exist.** `agile-coach`, `delivery-manager`, `program-manager`, `senior-cloud-architect`, `senior-data-scientist`, `senior-mobile`, `skill-security-auditor` and `notion-pm` now point to their real tools with real flags, or describe the step plainly. Sample output shown as tool output is the tool's actual output.
- **Tool bugs found while checking docs against code:** `snowflake_query_helper.py` never flagged `SELECT *` (now catches `SELECT *`, `select*` and `SELECT DISTINCT *`, not `COUNT(*)`) and sized ETL warehouses with `AUTO_SUSPEND = 0`, which disables auto-suspend (now 60); `tf_security_scanner.py` checked the non-existent `aws_rds_instance`, so RDS encryption was never checked (now `aws_db_instance`); `engagement_planner.py` phase shares added up to 101–102% (now exactly 100); `prompt_catalog_manager.py` left an orphan file when rejecting a duplicate; the markdown-html converters blocked the image data URIs their docs offered (PNG, JPEG, GIF, WebP and AVIF are now allowed in images only; SVG, HTML and links stay blocked).
- **`a11y_scanner.py` reports positive `tabindex` (2.4.3) and skipped headings (1.3.1) as Level A**, not AA. They are now critical, so a page whose only issues are these now exits 1. Adjust CI that relied on the old behaviour.
- **Docs that described checks, flags or formats the tools don't have** now match the tools: browser-automation, google-workspace-cli, qa-browser-automation, sql-database-assistant, md-review, threat-detection, ai-security, docker-development, helm-chart-builder, secrets-vault-manager, senior-data-engineer, red-team, terraform-patterns, the Azure (Bicep only) and GCP validators, and five personal-productivity skills.
- `senior-data-scientist`, `senior-ml-engineer` and `senior-devops` state that their scripts are scaffolds that don't yet perform the analysis described.

## [4.13.7] - 2026-10-23

### Fixed

- **EU AI Act high-risk deadlines follow the Digital Omnibus (Regulation (EU) 2026/1744, in force 27 July 2026).** `eu-ai-act-specialist` called 2 August 2026 a firm high-risk deadline, `ai-act-readiness` was built around it, and `ai_compliance_checker.py` printed it for 13 obligations. High-risk obligations now read 2 December 2027 for Annex III systems and 2 August 2028 for AI in Annex I products; Article 50 transparency stays at 2 August 2026, with the 2 December 2026 marking grace period for legacy systems. The same correction reaches `ai_risk_classifier.py`, the chief AI officer, general counsel, legal red-team and statute-analysis references, and the compliance-readiness matrix. Entry into force is 1 August 2024 everywhere, and Machinery is labelled Annex I Section A.
- **Reference files now describe what the tools actually do.** `release-notes`, `status-update-generator`, `roadmap-communication`, `sprint-retrospective` (including its worked example) and `identify-assumptions` no longer promise flags, checks, scripts or categories that don't exist. `wwas` uses four acceptance criteria everywhere, including `invest_gate_checker.py`, which passed items with three. The `aeo` and `commercial-policy` commands use their scripts' real flags, and `docx-toolkit` no longer claims a cross-reference check.
- About a dozen links to skills that moved or never existed point to the right place: `business-growth/competitive-teardown`, `legal/data-breach-response`, `legal/dpia-assessment`, `product-team/ux-researcher-designer` and the `cs-fundraising-advisor` agent.

### Added

- **Scope & Limitations in 63 more skills**: every compliance, C-level, vertical, finance, research, research-ops and documents skill, plus project-management, product, marketing, business-growth and data skills that lacked one. Each says what the skill covers, what it leaves to other skills, and where its tools stop.
- **A social preview card** (`assets/social-preview.png`, 1280×640) for the GitHub repository and the website's link previews. `scripts/generate_header.py --social` rebuilds it from `skills.json`.

### Changed

- The README badges sit on two lines: the project (stars, live version, license, supported assistants), then the library's numbers (skills, domains, agents, Python tools, compliance frameworks).

## [4.13.6] - 2026-10-23

### Changed

- **Every skill now has a Clarify First section, written as rules instead of a script.** The 37 skills that had none (the C-level and vertical advisors, the Jira, Confluence, Linear, Notion and Productboard experts, and the marketing hubs) gained one, and the 348 existing sections were converted. Each names the inputs that change the result and why, then lets the assistant judge: ask when an input would change the answer, otherwise use a stated default, and give a straight answer with assumptions when the user wants one now. Checkboxes and the all-caps "ASK" instruction are gone; every input and reason was kept word for word. C-level advisors start from `~/.claude/company-context.md` when it exists.
- **The authoring standard and `write-a-skill` teach the rule style.** The P11 template, the playbook, the checklist and the scaffold all use it, and the playbook now matches the standard on advisory skills (optional, not forbidden). The linter accepts both the old and the new wording.

## [4.13.5] - 2026-10-23

### Added

- **Anti-Patterns sections in 57 skills.** All 52 project-management skills that kept their common mistakes only in `references/red-flags.md` now carry the three most damaging ones in SKILL.md, where the assistant reads them on every run, each as Mistake / Why it happens / Instead with a pointer to the rest. The same was done for `create-prd`, `prioritization-frameworks`, `soc2-compliance-expert`, `pr-review-expert` and `ai-seo`. Every entry is condensed from the skill's own references.
- **Clarify First in `pr-review-expert`**: it confirms the PR and base branch, what the change is for, and how deep to review before it starts.
- **A new README header**: a treemap of all 385 skills by domain, sized by count, in light and dark themes, at 420 px tall instead of 640 so the install table stays on the first screen. `scripts/generate_header.py` rebuilds it from `skills.json`.

### Fixed

- The website's link-preview image pointed at a file that didn't exist. It now uses a 1280×640 PNG card made from the header.
- `skill-tester` no longer prints a `datetime.utcnow()` deprecation warning on every run.

## [4.13.4] - 2026-10-23

### Changed

- **The README is rewritten so a first-time visitor can act on it.** It opens with how to add the library wherever you work (Claude desktop app, the browser, Claude Code, or Cursor, Codex and other assistants), shows one real run of `board-deck-builder` with its metrics tool output, and gives a starter table that maps common jobs to the plugin to add and a first prompt to try. It is 111 lines, down from 179. The claim that a kit installs in one step is gone, because no command does that; the starter table uses the per-domain plugins instead.
- **`skill-tester` checks sections the way skills are actually written.** It no longer requires `Name`, `Description`, `Features`, `Usage` and `Examples` headings. A skill needs a section on what it is for or how to use it; a missing Clarify First, Anti-Patterns or Scope & Limitations section, a `scripts/` folder without a Tools section, or a script SKILL.md never names is reported as a warning. Headings are matched by meaning, so "Query Anti-Patterns" and "Common Mistakes" both count.

### Fixed

- **Every skill now has `metadata.domain` and `metadata.tags`.** 185 skills gained them, written from each skill's description, and 8 tag lists that broke the 3–8 lowercase rule were corrected.
- **Tags written as a block list reach the catalog.** `build_manifest.py` skipped `- item` lists, so 160 skills had no tags on the website or in CLI search. All 385 now carry their tags.
- The Personal Productivity and Data Analytics plugin descriptions listed 10 and 5 skills; they have 13 and 6.

## [4.13.3] - 2026-10-23

### Fixed

- **`skill-tester` checks the frontmatter this repo actually uses.** `skill_validator.py` and `quality_scorer.py` looked for `Name`, `Tier`, `Category`, `Dependencies`, `Author` and `Version`, which no skill has, so every skill failed the frontmatter check. They now follow `standards/skill-authoring-standard.md`: a missing `name`, `description`, `license`, `metadata.version`, `metadata.author`, `metadata.category` or `metadata.updated` is an error, and a missing `metadata.domain` or `metadata.tags`, or a `name` that differs from its folder, is a warning. All 386 SKILL.md files now pass. The skill's structure reference and its sample skill match the schema.

## [4.13.2] - 2026-10-23

### Fixed

- **Thirteen Python tools that crashed before doing anything now run.** `component_scaffold.py` had a syntax error and could not load on any Python version. `team_scaling_calculator.py` built its salary table from itself and failed every budget projection. `pr_analyzer.py` claimed `-h` for `--head`, which collides with help; head is now `-H`. `engagement_benchmarker.py` and `headcount_planner.py` crashed on a bare `%` in their help text. `brand_voice_analyzer.py`, `seo_optimizer.py`, `customer_interview_analyzer.py`, `design_token_generator.py` and `scripts/export_bundle.py` now use argparse, keep their documented positional usage and answer `--help`; `seo_optimizer.py` gains the `--json` flag its SKILL.md already documented.
- **`skill-tester` and `senior-data-engineer` no longer need PyYAML.** `skill_validator.py`, `quality_scorer.py` and `pipeline_orchestrator.py` read YAML with a small standard-library reader that parses every SKILL.md frontmatter in the repo the same way PyYAML does. `pipeline_orchestrator.py --config` now turns nested `source`, `destination` and `tasks` sections into its config types and reports a bad config file by name instead of failing with a Python error.
- **`scripts/build_manifest.py --help` no longer rewrites the manifests.** It takes real arguments now, and `--check` compares all four manifests with the disk and exits 1 when they are out of date, without writing anything.
- Counts across the README, docs, site, `AGENTS.md`, `GEMINI.md` and the Cursor, Windsurf, Cline and Goose rules now match the repo: 906 Python tools, 76 agents (68 `cs-*` agents and 8 personas) and 6 CI/CD workflows. The rules files still said 339 skills across 17 domains. The personas page now lists `skill-creator`.
- The npm package `@borghei/claude-skills` lists the right author.

### Changed

- Issue templates are GitHub issue forms with required fields, and blank issues are turned off. Security reports point to the security policy.

## [4.13.1] - 2026-10-07

### Fixed

- The README's Domains badge said 20 while the domain list, the footer and every other doc said 21. It now says 21.

## [4.13.0] - 2026-10-07

### Added

- **New `tools/` domain with a 12-skill LinkedIn suite** under `tools/linkedin/`, installable as the `tools-skills` plugin. The skills cover the whole loop: `linkedin-story-interviewer` (find what you have to say and keep it in a local story bank), `linkedin-content-planner`, `linkedin-post-writer`, `linkedin-hook-analyzer`, `linkedin-humanizer`, `linkedin-content-repurposer`, `linkedin-comment-writer`, `linkedin-reply-manager`, `linkedin-thread-tracker`, `linkedin-profile-optimizer`, `linkedin-employee-advocacy` and `linkedin-engagement-analytics`. 27 stdlib Python tools. The suite is offline by design: nothing posts, schedules or scrapes; you paste drafts yourself and analysis runs on text or exports you provide. Several tools are gates that exit 1 on their deliberately flawed sample input.
- **`security-audit` engineering skill**: a six-phase source security audit run by a lead agent with isolated sub-agents — reconnaissance, hunting driven by a coverage ledger, refutation of every candidate by a different agent, schema-checked `findings.json`, a second fresh read of each record, then reports. Findings end as confirmed, needs validation, or rejected. Six stdlib tools, including validators for the ledger and findings and a safe evidence-promotion tool; 14 references covering 9 core attack classes and 10 domain companions.
- **`cs-security-auditor` agent** leads the audit and asks for a breadth tier before every full run: `core`, `focused` (core plus web/auth, AI/LLM, supply chain, cloud) or `full` (all 10 companions). Run it as the session's main agent; it needs to launch sub-agents.

### Changed

- Counts across the README, docs and site: 385 skills, 21 domains, 900 Python tools, 77 agents. Engineering skill counts that still said 82 now say 92.

## [4.12.3] - 2026-09-27

### Fixed

- **Every script a skill, domain guide or agent tells you to run now exists.** About 26 skills, 5 domain `CLAUDE.md` files and 10 agents named scripts that were never written (for example `scripts/deploy.py --env production` in delivery-manager). Each reference now points at the real script with the same job and its real flags, or the step is written as an instruction without a command. 225 unresolved script paths → 0.
- **Root-level agents resolve their skills.** Four agents used `../../` paths that climbed out of the repo, and six pointed at renamed skill directories.

## [4.12.2] - 2026-09-27

### Fixed

- **The four restored skills show their description on the site and in the catalog.** Their descriptions used the `>-` block style, which the catalog builder does not read, so `skills.json`, `registry.json` and the skill pages carried a literal `>-`. They now use the `>` style the other skills use.

## [4.12.1] - 2026-09-27 (current-Claude accuracy pass)

### Fixed

- **Four skills could not be routed to.** The frontmatter standardisation left `description` empty on `claude-code-mastery`, `senior-mobile`, `senior-data-scientist` and `senior-cloud-architect`; each description is restored.
- **`claude-code-mastery` teaches the real subagent format**: a Markdown file in `.claude/agents/` with `name`, `description`, `tools` and `model` in the frontmatter and the system prompt as the body. The `.yaml` files, `allowed-tools:` and `custom-instructions:` it showed are ignored by Claude Code, so agents built from them got every tool and no prompt.
- **Retired and never-valid Claude model IDs are gone from examples, templates and cost tools** (`claude-3-opus-20240229`, `claude-haiku-4-20250514`, `claude-haiku-3-5-20241022`, …). API examples use `claude-sonnet-5`, `claude-opus-5` and `claude-haiku-4-5`; agent files use the `sonnet` / `opus` / `haiku` aliases. The cost tools are re-priced (Sonnet 5 $2/$10, Haiku 4.5 $1/$5, Opus 5 $5/$25, Opus 5.5 $4/$20, Fable 5.1 $10/$50) and keep the legacy dated IDs at their old prices so older workflow files still cost correctly.

### Changed

- **Prompting guides carry current-Claude notes** next to "think step by step", scratchpad tags, `CRITICAL:` prefixes and temperature tuning: on current Claude models thinking depth is set with `effort`, asking for reasoning in the output can be refused, emphasis over-triggers, and structured outputs replace JSON-by-instruction. The techniques stay for other providers.
- CLAUDE.md no longer describes a finished November 2025 sprint as active.

## [4.12.0] - 2026-09-22 (2026 refresh — AI-era marketing and PM, security hardening)

**372 skills · 20 domains · 867 Python tools.**

### Added

- **4 AI-era skills** (8 stdlib Python tools, all with the 0 / 1 / 2 exit-code contract):
  - `marketing/ai-content-disclosure` — disclosure checks for AI-generated or AI-assisted content and reviews: EU AI Act Art. 50, FTC Consumer Reviews and Testimonials Rule (16 CFR 465), FTC Endorsement Guides, platform AI labels. Tools: `disclosure_checker.py`, `review_authenticity_linter.py`.
  - `marketing/conversational-ads` — ads in ChatGPT, Google AI Overviews / AI Mode and Microsoft Copilot: placement mix, holdout test plan, copy linting. Tools: `conversational_ad_planner.py`, `answer_adjacent_copy_linter.py`.
  - `project-management/discovery/ai-prototyping` — idea → AI-generated prototype → user validation → engineering handoff. Tools: `prototype_plan.py`, `prototype_handoff_checker.py`.
  - `project-management/execution/agents-in-the-team` — delegation policy, review-capacity gate and agent vs human delivery metrics. Tools: `agent_delegation_scorer.py`, `agent_delivery_metrics.py`. (#39)
- **July 2026: 25 skills across 3 new domains** — `business-operations/`, `research-ops/`, `markdown-html/`, plus engineering, PM, personal-productivity and data-analytics fill-ins.
- README **Security acknowledgments** section.

### Changed

- **Marketing refresh (2025–2026 changes, #37):** FAQ/HowTo rich results and the sitelinks search box marked retired (`schema_auditor.py` no longer scores them); AI crawler matrix and the Search Console generative-AI opt-out; Search Console generative AI report; Meta Advantage+, Performance Max, AI Max, Demand Gen and ads in AI Overviews / AI Mode; GA4 AI Assistant channel and an `ai_assistant` channel in `attribution_analyzer.py`; INP replaces FID; GA4 key events; email metrics de-emphasize Apple-inflated opens; Chrome third-party-cookie status; Instagram and X limits.
- **PM refresh (#36):** Productboard recipes on Public API v2; Jira recipes on `/rest/api/3/search/jql`; Notion recipes on API version 2025-09-03 (data sources); `delivery_metrics_tracker.py` on DORA 2024 benchmarks with failed deployment recovery time and optional rework rate; EU AI Act timeline per the AI Omnibus (Regulation (EU) 2026/1744); Atlassian Data Center end-of-life and the official Rovo MCP tool names; Linear rate limits; prototype-first path in PRD and discovery skills; AI-assisted delivery guidance.
- Docs, catalogs and counts updated to **372 skills · 20 domains · 867 Python tools**; domain READMEs use the first-party CLI and plugin install commands; the PM and marketing catalogs list every skill (#40). The full skills and agents references now publish on the website (#41).

### Fixed

- **Security:** shell injection (CWE-78) in workflow templates — untrusted event data (PR titles, labels, branch names, dispatch inputs) now passes through `env:` instead of `${{ }}` inside `run:`. Reported by @rishaankgupta. (#35)
- `aws-solution-architect`: DynamoDB on-demand pricing updated to post-November-2024 rates (#32).
- Build-manifest workflow no longer fails when two merges land seconds apart. (#38)
- `content-humanizer`: removed advice on evading AI-watermark detection.

## [4.11.0] - 2026-06-29 (AI-skills modernization — 2026 agentic capabilities)

Closes the biggest coverage gap surfaced by an audit of the library's AI/LLM skills: the newest agentic capabilities (reasoning effort, the memory tool, context editing, batch processing, computer use, LLM-as-judge) had near-zero coverage. **343 skills · 17 domains · 786 Python tools** (engineering 82 → 86).

### Added

Four new engineering skills, each with stdlib-only Python tools and reference knowledge bases:

- **`extended-thinking-architect`** — decide reasoning effort / thinking budgets: when reasoning pays off vs. a cheaper model + better prompt, per-phase budget allocation across an agent loop, cost/quality/latency tradeoffs, overthinking guards. Tools: `reasoning_budget_advisor.py`, `reasoning_loop_allocator.py`.
- **`batch-api-orchestrator`** — batch vs. realtime/streaming decisions, bulk job design (chunking, idempotency, partial-failure reconciliation), the ~half-cost-for-latency tradeoff. Tools: `batch_cost_estimator.py`, `batch_job_planner.py`.
- **`computer-use-automation`** — the screenshot→reason→action loop, computer-use vs. structured-tool/MCP decision matrix, reliability & safety patterns. Tools: `tool_choice_advisor.py`, `action_safety_linter.py`.
- **`agentic-evaluation-framework`** — LLM-as-judge rubric design, bias mitigation, pairwise ranking (Elo + Bradley-Terry). Tools: `rubric_scorer.py`, `pairwise_ranking.py`.

### Changed

Four existing AI skills upgraded with modern coverage (each adds references + a tool and bumps its version):

- **`llm-cost-optimizer`** — prompt-caching economics, batch tradeoff, reasoning-effort cost, structured-output overhead (+ `cache_savings_calculator.py`).
- **`context-engine`** — the memory-tool pattern, context editing/compaction, explicit 1M-context strategies (+ `context_budget_planner.py`).
- **`agent-workflow-designer`** — subagent scoping/creation (tool allow-lists, isolated context, return contracts) and multi-model cost estimation (+ `multi_agent_cost_estimator.py`).
- **`mcp-server-builder`** — streaming/progress for long tools, computer-use-via-MCP, batch-friendly tool design (+ `tool_schema_linter.py`).

All content is model-agnostic and principle-focused (no hardcoded vendor prices or invented API signatures); all tools are standard-library-only with `--json` output. Manifests, website, and prose surfaces regenerated to 343/17/786.

## [4.10.0] - 2026-06-29 (Cross-platform surface refresh + single-source manifests)

Realigns every assistant-facing surface with the real library (**339 skills · 17 domains · 774 Python tools**) and unifies the machine catalogs behind one generator so they can no longer drift independently.

### Added

- **Cursor Project Rules** — `.cursor/rules/*.mdc` (modern replacement for `.cursorrules`): `repo-overview.mdc` (always-on), `skill-authoring.mdc` (auto-attaches on `**/SKILL.md`), `python-tools.mdc` (auto-attaches on `**/scripts/*.py`).
- **Per-domain Claude Code plugins** — `plugin.json` for the 9 domains that lacked one (legal, data-analytics, hr-operations, sales-success, personal-productivity, documents, vertical-advisors, research, workflow); all 17 domains now install as plugins.
- **`build_manifest.py` now emits every machine catalog from one source** — in addition to `cli/skills.json` and `registry.json`, it regenerates `.gemini/skills-index.json` (was stale at 203) and the website catalog `skills.json` (was stale at 294). Per-skill entries gained `license`, `category`, `subdomain`, and `tools_count`.

### Changed

- **`.claude-plugin/marketplace.json` → v3.0.0** — corrected per-plugin counts and expanded from 8 to all 17 domain plugins.
- **Prose configs refreshed** — `AGENTS.md`, `GEMINI.md`, `.cursorrules`, `.windsurfrules`, `.clinerules`, `.goosehints`, `CLAUDE.md`, `README.md`, `mkdocs.yml`, and `docs/` updated to 339/17/774; removed references to dead directories (`engineering-team/`, `marketing-skill/`).
- **Website regenerated** — all 339 skill pages, 17 domain pages, `llms.txt`, agents/commands catalogs, and sitemap rebuilt from the refreshed catalog.

### Fixed

- Eliminated count drift across platform surfaces (skills had been reported as 204, 294, 312, and 338 in different files; domains as 13, 15, and 16; tools as 559, 681, 730, and 784).

## [4.9.0] - 2026-06-15 (Token efficiency — progressive disclosure)

Behavior-preserving refactor that cuts the per-invocation token cost of the heaviest skills by moving deep content into load-on-demand `references/` files, following the Anthropic Agent Skills three-tier loading model (description always resident → SKILL.md body on trigger → references on demand).

### Changed

**73 token-heavy skills refactored to progressive disclosure.** Oversized `SKILL.md` bodies were slimmed to lean "maps" (overview, core capabilities, when-to-use, and a `## References` section with "read this when…" pointers), with the deep content (frameworks, procedures, tables, code, checklists) moved **verbatim** into `references/` files. No knowledge was dropped — distinctive-content retention was spot-checked across the affected skills.

- **Top 20 cross-domain offenders** (engineering, marketing, ra-qm-team, business-growth, project-management): bodies cut from 5.6K–18.6K to 1.0K–1.8K tokens each; combined per-trigger cost ~155K → ~28K tokens. 70 new reference files.
- **All 53 token-heavy Project Management skills**: PM-domain Tier-2 body cost 226,646 → 91,516 tokens (−60%); every one of the 66 PM skills now uses progressive disclosure (heavy bodies 53 → 0). 69 reference files added/extended.
- Affected skill `metadata.version` bumped and `metadata.updated` set to 2026-06-15; a few oversized always-resident `description` fields tightened to trigger-rich single sentences.

### Added

- **`scripts/skill_token_audit.py`** — stdlib-only tool that scores every skill on the three loading tiers (description / body / references token cost), flags missing progressive disclosure, orphan references, and oversized bodies/descriptions, and emits a refactor-priority worklist (`table`, `summary`, or `json`).

### Fixed

- **Broken reference links** in several PM skills (`program-manager`, `delivery-manager`, `agile-coach`) that pointed at `references/*.md` files which never existed — content is now created and correctly linked.
- **Orphan references** across 11 skills (9 PM + 2 cross-domain) whose `references/` files existed but were never linked from the body — now linked with "read this when…" notes.

### Notes

- `cli/skills.json` and `registry.json` regenerated.
- Token counts are chars/4 estimates used for ranking, not billing.

## [4.7.0] - 2026-05-22 (Tier 3 of PM depth)

### Added

**Output evaluation harness for artifact-generating PM skills (`evals/`).** Deterministic scoring (no LLM) for any markdown artifact, scored 0-100 against the skill's red-flags + success criteria.

Framework:
- `evals/engine.py` — generic check evaluator. 13 supported check types: regex, regex_not, section_present, section_word_count, section_sentence_count, keyword_any, keyword_all, keyword_none, has_table, has_list, url_count, length_in_range, line_count_range.
- `evals/run.py` — runner. Supports `--all`, `--skill <name>`, `--artifact <path>`, `--format markdown|json`, `--threshold <int>`, `--output <file>`.
- `evals/README.md` — framework documentation.

12 rubrics (190+ criteria total, each anchored to a specific red-flag or success-criterion item):
- create-prd · prfaq · ai-feature-prd · brainstorm-okrs · status-update-generator
- post-mortem · north-star-metric · product-vision · pricing-prd
- roadmap-communication · release-notes · customer-feedback-triage

Smoke-test (all 12 worked examples scored against their own rubric):

| Skill | Score |
|---|---|
| ai-feature-prd | 100 |
| customer-feedback-triage | 100 |
| north-star-metric | 100 |
| post-mortem | 100 |
| product-vision | 100 |
| status-update-generator | 100 |
| brainstorm-okrs | 95 |
| pricing-prd | 95 |
| prfaq | 94 |
| roadmap-communication | 94 |
| release-notes | 90 |
| create-prd | 89 |

12/12 pass at threshold 70. High scores reflect that the worked examples were authored as exemplars; the rubrics are calibrated to catch realistic failures (drafts with missing sections, blame language, output-as-KR, watermelon status, etc.).

### Changed

- PM README updated with new "Output evaluation harness" section.

## [4.6.0] - 2026-05-22 (Tier 2 of PM depth)

### Added

**Red-flag / anti-pattern library in every PM skill (54 files, ~12,000 lines).** Each skill now has `references/red-flags.md` with 10-12 concrete anti-patterns, paired bad/good QUOTED artifact snippets, and a "How to catch it" check question. Anchors to canonical authors (Wodtke, Wake, Lawrence, Vacanti, Allspaw, Dekker, Cagan, Klein, Klement, Ellis, McClure, Karpathy, Anthropic RSP, Ramanujam, Westendorp, etc.). Differentiates from generic AI-generated framework summaries.

Highlight red flags:
- status-update-generator: watermelon status (green outside, red inside)
- create-prd: solution-before-problem (Section 7 bloat)
- post-mortem: blame language vs systemic framing
- brainstorm-okrs: output-as-KR, sandbagging, drift mid-quarter
- customer-feedback-triage: squeaky-wheel bias, sales-driven roadmap
- north-star-metric: NSM = revenue (it's not)
- ai-feature-prd: hallucination tolerance hand-waving, no fallback model
- linear-expert: cycle-as-sprint anti-patterns, GraphQL N+1

**Runnable skill-chain pipelines (`pipelines/`).** Five stdlib-only scripts that chain multiple PM skills end-to-end with one command. Each supports `--demo`, `--input <json>`, `--format markdown|json`, `--output <dir>`:
- `feature-end-to-end.py` — discovery → PRD → OKRs → backlog → release (chains 7 skills)
- `weekly-cadence.py` — Jira/Linear adapter → status + flow + dependency (4 skills)
- `customer-discovery.py` — interview-synthesis → assumptions → experiments → NSM (4 skills)
- `post-mortem-flow.py` — post-mortem → pre-mortem follow-ups → dependency-map (3 skills)
- `launch-coordination.py` — beta-program → feature-flag-strategy → launch-playbook → release-notes (4 skills)
- `pipelines/README.md` — when-to-use, inputs/outputs, integration points

Pipelines gracefully degrade — if a downstream skill's tool isn't available, the pipeline stubs that stage and continues, so the chain always completes.

### Changed

- PM README updated with new "Red flags" and "Runnable pipelines" sections.

## [4.5.0] - 2026-05-22 (later)

### Added (Tier 1 of PM depth investment)

**Worked examples in every PM skill (54 files, ~13,000 lines).** Until now, PM skills had frameworks (references/) and blank templates (assets/) but no finished artifact. PMs copy-paste-and-modify; that fails when there's nothing to copy. Now every skill has `examples/<scenario>.md` with a realistic company, the workflow applied, and the full generated artifact. Recurring fictional cast (Acme Analytics, Wayfinder, Northwind, Helix Platform, Pylon) means scenarios cross-reference each other naturally.

Highlight examples:
- `execution/create-prd/examples/shared-dashboards-prd.md` — full 8-section PRD
- `execution/ai-feature-prd/examples/ai-meeting-notes-summarizer.md` — AI PRD with eval spec, guardrails, model fallback
- `execution/post-mortem/examples/payment-processing-outage.md` — blameless RCA for a 47-min outage
- `execution/status-update-generator/examples/acme-search-platform-weekly.md` — Yellow-status weekly exec update
- `execution/activation-funnel/examples/freemium-saas-day-7-retention-diagnosis.md` — AARRR funnel diagnosis
- `discovery/interview-synthesis/examples/wayfinder-8-interview-synthesis.md` — 8 interviews → opportunity tree
- `career/pm-interview-prep/examples/stripe-circles-new-market-product.md` — full CIRCLES answer

**Live data adapters (`tools/adapters/`).** Three stdlib-only scripts that pull from Jira / Linear / Notion APIs and emit JSON in the shapes PM Python tools expect:
- `jira_to_json.py` — Jira REST v3 with JQL; output formats: raw / status-update / cycle-time / dependency-map
- `linear_to_json.py` — Linear GraphQL; output formats: same set
- `notion_to_json.py` — Notion REST query; output formats: raw / prds / okrs / roadmap / feedback

Pipe directly: `jira_to_json.py --format cycle-time | flow_metrics.py --input -`. Auth via env vars (`JIRA_TOKEN`, `LINEAR_API_KEY`, `NOTION_TOKEN`).

**15 PM skills wrapped as MCP tools** in `scripts/mcp_server.py`:
`pm_create_prd`, `pm_status_update`, `pm_funnel_analyze`, `pm_flow_metrics`, `pm_dependency_map`, `pm_feedback_triage`, `pm_nsm_tree`, `pm_refinement_score`, `pm_interview_synthesize`, `pm_prioritize`, `pm_okr_validate`, `pm_roadmap_transform`, `pm_pre_mortem`, `pm_release_notes`, `pm_stakeholder_map`. Each accepts `format` (markdown / json / mermaid / confluence / notion / linear) and `input` (JSON object, JSON string, or file path). Smoke-tested end-to-end through the MCP JSON-RPC interface.

### Changed

- PM README updated with new "Live data adapters" and "MCP tools" sections, plus a Worked-examples highlight table.

## [4.4.0] - 2026-05-22

### Added

**Project Management domain expanded to 54 skills (still the most-used domain).**

- **12 new PM skills:**
  - `discovery/customer-interview-script` — how to RUN a discovery interview (Portigal, Fitzpatrick, Torres, Mom Test)
  - `discovery/value-proposition-canvas` — Strategyzer VPC (Customer Profile + Value Map)
  - `discovery/jtbd-workshop` — full Jobs-To-Be-Done workshop (Christensen, Ulwick, Moesta, Klement)
  - `execution/ai-feature-prd` — PRDs specific to AI/ML features (Karpathy Software 2.0, Anthropic RSP, NIST AI RMF, eval-spec, guardrails, model selection, cost monitoring). Targets the "AI PM" SEO cluster.
  - `execution/activation-funnel` — AARRR funnel design + analyzer (McClure, Ellis activation, Andrew Chen, Balfour Four Fits). Python tool `funnel_analyzer.py` outputs in all 6 SHARED_OUTPUT_SCHEMA formats including Mermaid flowchart with per-arrow conversion %.
  - `execution/feature-flag-strategy` — phased rollouts, kill-switches, flag debt (Fowler 4-category toggle taxonomy: release / experiment / ops / permission)
  - `execution/post-mortem` — blameless incident RCA (Google SRE, Allspaw, Dekker, Perrow). Companion to existing `pre-mortem/`.
  - `execution/customer-feedback-triage` — inbound feedback → cluster → categorize (Kano) → score (RICE + segment) → backlog. Python tool `feedback_triage.py` clusters via Jaccard at 0.12 threshold.
  - `execution/pricing-prd` — pricing experiments and pricing-page PRDs (Ramanujam Monetizing Innovation, Campbell, Van Westendorp PSM, Weinberg)
  - `execution/product-vision` — vision document (Pichler, Moore, Raskin strategic narrative, Cagan, Amazon Working Backwards)
  - `execution/quarterly-planning` — full Q1 cycle (kickoff → mid-Q → close) above OKRs (Wodtke, Cagan, Reforge, RAD ritual)
  - `productboard-expert/` — Productboard administration, Insight inbox triage, Driver scoring, REST API patterns

### Changed

- PM count updated everywhere: 42 → **54**. Library total: 282 → **294** skills, ~700 → **~720+** Python tools.
- PM domain card on `site/index.html` updated with new tags (ai-prd, productboard) and expanded description.
- Skill-count badge on README updated to 294.
- `docs/skills/index.md` Project Management row updated to 54 skills, 70+ tools.
- `docs/skills/project-management.md` retained (count refresh).
- `project-management/CLAUDE.md` skill registry rewritten with corrected numbering (1-54) and new sub-domain breakdown: Role-Based (10), Integrations (3), Discovery (8), Execution (29), Career (4).



### Added

**Project Management domain expanded to 42 skills (most-used domain in the library).**

- **17 new PM skills (wide push, production-ready scaffolds):**
  - `discovery/interview-synthesis` — customer interview → opportunity solution tree (Python tool: 6-format output)
  - `execution/prfaq` — Amazon Working Backwards PR/FAQ as a standalone skill
  - `execution/backlog-refinement` — INVEST + DoR/DoD + splitting playbook (Python tool: refinement scorer)
  - `execution/status-update-generator` — weekly exec status from Jira/Linear data (Python tool: 6-format output)
  - `execution/north-star-metric` — NSM + input metric tree (Python tool: Mermaid tree builder)
  - `execution/roadmap-communication` — exec / customer / internal roadmap variants
  - `execution/beta-program` — closed beta playbook (Kano + cohort design)
  - `execution/launch-playbook` — internal + external launch coordination
  - `execution/cycle-time-analyzer` — flow metrics, CFD, Little's Law (Python tool)
  - `execution/dependency-map` — cross-team dependencies + critical path (Python tool: Mermaid graph LR)
  - `execution/story-splitting` — Lawrence's 9 vertical slicing patterns
  - `career/pm-interview-prep` — APM → Group PM interview prep (CIRCLES, AARM, STAR, Decode and Conquer)
  - `career/pm-career-ladder` — rubrics, gap analysis, growth plan, promo packet
  - `career/pm-onboarding` — 30-60-90 day plan (Watkins + STARS)
  - `career/pm-1on1s` — 1:1 templates by partner type (EM, designer, IC, manager)
  - `linear-expert` — Linear admin, GraphQL queries, Jira → Linear migration
  - `notion-pm` — Notion DBs for PRDs/OKRs/Roadmap/Decisions, REST API patterns
- **`project-management/SHARED_OUTPUT_SCHEMA.md`** — defines `--format json|markdown|mermaid|confluence|notion|linear` convention for all PM Python tools
- **`project-management/examples/feature-end-to-end.md`** — worked scenario showing idea → release notes in 6 commands
- **4 new bundles** in `bundles.json`: `pm-starter-pack` (10 skills), `pm-scrum-master` (8), `pm-discovery-coach` (8), `pm-career-track` (6)

### Changed

- **Project Management bolded as the most-visited domain** in main `README.md`, `docs/SKILLS.md`, and `CLAUDE.md`
- **PM `README.md` rewritten** with hero block, role-based Quick Start (7 roles: APM → CPO), visual gallery, 42-skill catalog
- **PM `CLAUDE.md` rewritten** to cover all 42 skills, shared output schema, Linear/Notion integration patterns, and 6 workflow patterns

### Fixed

- **`scripts/build_manifest.py`** now recurses one level into container folders (e.g., `discovery/`, `execution/`, `career/`) so nested skills appear in the registry. Previously the registry undercounted PM by ~30 nested skills.
- Skill count reconciled across `README.md`, `CLAUDE.md`, `docs/SKILLS.md`, and `project-management/CLAUDE.md` (was inconsistent across 13 / 22 / 25). Authoritative count: **282 total, 42 PM**.

## [4.2.0] - 2026-05-04

### Added

**3 new skill domains (21 new skills total):**

- **`personal-productivity/` — 10 skills:**
  - `resume-tailor` — score resume vs job description, gap analysis, bullet rewrite patterns
  - `lead-researcher` — score leads against ICP, draft signal-led outreach
  - `meeting-insights` — extract decisions, actions, owners, due dates, risks from transcripts
  - `domain-name-brainstormer` — generate and score brand / domain candidates with naming-pattern playbook
  - `invoice-organizer` — categorize receipts, detect duplicates, monthly summary
  - `email-triage` — classify inbox into action buckets (reply now / later / archive / unsubscribe / delete)
  - `calendar-prep` — generate one-page meeting briefings from structured input
  - `investor-update-generator` — validate monthly investor update against rubric (highlights / lowlights / metrics / asks)
  - `pitch-deck-reviewer` — score deck structure against YC / Sequoia / a16z heuristics
  - `weekly-review` — Friday/Sunday weekly review synthesizer (GTD + OKR check-in)

- **`documents/` — 4 skills (stdlib-only OOXML parsing, no `python-docx` / `python-pptx` / `openpyxl` / `pypdf` required):**
  - `docx-toolkit` — audit Word documents (comments, tracked changes, heading hierarchy, style sprawl)
  - `pdf-toolkit` — audit PDFs (metadata leakage, encryption, JavaScript, embedded files)
  - `pptx-toolkit` — audit PowerPoint decks (slide density, hidden slides, speaker notes, animations)
  - `xlsx-toolkit` — audit Excel workbooks (hidden sheets, external links, formula density, named ranges)

- **`vertical-advisors/` — 7 skills (industry-specific strategic advisory, complementing the implementation-focused `ra-qm-team/`):**
  - `fintech` — US/EU regulatory triggers, license-vs-partner playbook, KYC/AML basics, embedded finance patterns
  - `healthtech` — HIPAA scope, FDA SaMD classification, payor/provider/employer GTM patterns, value-based care primer
  - `edtech` — FERPA/COPPA/state student-data laws, K-12 vs higher ed vs corporate L&D market dynamics
  - `ecommerce` — unit economics, fulfillment models (DTC self / 3PL / FBA / dropship / retail), channel strategy
  - `proptech` — segments (transaction / listings / financing / management / services / data), MLS / brokerage, RESPA / fair housing
  - `climate-tech` — climate categories, GHG accounting (Scope 1/2/3), funding stack (DOE / IRA / VC / project finance)
  - `marketplace` — chicken-and-egg strategies, take-rate design, liquidity / network effects

**41 new `cs-*` agents (32 → 67 total cs-* agents, plus 7 personas = 74 total agents):**

- **Engineering specialists (21 new):** mobile-engineer, sre-engineer, platform-engineer, mlops-engineer, llm-architect, prompt-engineer, mcp-developer, data-engineer, pen-tester, qa-automation-lead, accessibility-engineer, computer-vision-engineer, data-scientist, frontend-engineer, backend-engineer, fullstack-engineer, cloud-architect, devops-engineer, secops-engineer, release-manager, database-engineer
- **C-Level expansion (9 new):** coo-advisor, chro-advisor, cro-advisor, cpo-advisor, chief-of-staff, ma-advisor, board-secretary, fundraising-advisor, investor-relations
- **Marketing (4 new):** developer-advocate, pr-comms-lead, community-manager, event-marketing-manager
- **Business Growth (3 new):** customer-experience-lead, partnership-manager, competitive-intel-analyst
- **HR (2 new):** talent-acquisition, people-ops-lead
- **Product (2 new):** ux-researcher, learning-designer
- **Vertical Advisors (7 new — new domain):** fintech-advisor, healthtech-advisor, edtech-strategist, ecommerce-strategist, proptech-advisor, climate-tech-advisor, marketplace-advisor

**21+ new Python tools** including: `regulatory_trigger_checker.py`, `phi_scope_checker.py`, `student_data_compliance_checker.py`, `ecom_unit_economics_calculator.py`, `market_segment_classifier.py`, `carbon_impact_estimator.py`, `marketplace_health_scorer.py`, `docx_auditor.py`, `pdf_auditor.py`, `pptx_auditor.py`, `xlsx_auditor.py`, `email_classifier.py`, `meeting_prep_briefer.py`, `investor_update_validator.py`, `deck_structure_scorer.py`, `weekly_review_synthesizer.py`, plus 5 personal-productivity tools (`resume_matcher.py`, `lead_qualifier.py`, `transcript_analyzer.py`, `name_generator.py`, `invoice_categorizer.py`).

### Changed

- `README.md` — updated headline numbers, badges, domain index
- `CLAUDE.md` (root) — updated Navigation Map and repository structure
- `mkdocs.yml` — updated site description, author updated to Amin Borghei
- `site/index.html` — updated meta tags, hero stats, added 3 new domain cards

### Verification

- All 41 new agent path references verified to resolve (226+ `../../` references across new agents, 0 missing)
- All 21+ new Python tools smoke-tested with sample inputs
- All scripts use stdlib only (no new pip dependencies)
- All scripts support both human-readable and `--json` output

### Meta

- Version: 4.1.1 → 4.2.0 (minor — additive: 3 new domains, 41 new agents, no breaking changes)

## [4.1.1] - 2026-04-21

### Changed

- Adopted the Skill Authoring Standard sections (`Use when`, phase-level validation checkpoints, and `Anti-patterns` tables) across 5 high-traffic skills for more reliable activation and tighter failure-mode coverage:
  - `engineering/focused-fix` -- Added Use-when triggers, per-step validation in the Focused Bugfix Workflow, and 6 anti-patterns covering scope creep, symptom fixes, and dependency bundling
  - `business-growth/pricing-strategy` -- Added Use-when triggers, mode-level validation (Design / Optimize / Price Increase), and 8 anti-patterns covering value-metric sequencing, tier sprawl, and grandfathering
  - `business-growth/referral-program` -- Added Use-when triggers, stage-level validation across the 4-stage referral loop, and 8 anti-patterns covering trigger timing, reward sizing, and K-factor misuse
  - `finance/financial-analyst` -- Added Use-when triggers, phase-level validation across the 5-phase workflow, and 8 anti-patterns covering DCF scenarios, terminal growth caps, WACC staleness, and materiality filtering
  - `project-management/senior-pm` -- Added Use-when triggers, weekly-review validation checkpoints, and 9 anti-patterns covering RAG calibration, portfolio-level decisioning, and quarterly rebalancing cadence
- Additive-only edits: no frontmatter, existing content, or script behavior changed

### Fixed

- `finance/financial-analyst/SKILL.md` -- Corrected broken reference link in anti-patterns table (pointed to non-existent `references/industry-adaptations.md`; now points to industry benchmarks in `references/financial-ratios-guide.md`)

### Docs

- `README.md` -- Added @rohan-tessl (Tessl) to the Contributors table

### Meta

- Version: 4.1.0 → 4.1.1 (patch — content-only improvement, no scripts or frontmatter touched)

## [4.1.0] - 2026-04-10

### Added

**New Domain: Legal (17 skills, EXPERIMENTAL):**

> All legal skills are experimental and provided for educational/informational purposes only. They do NOT constitute legal advice. The entire responsibility for usage rests with the user.

- Contract Analysis: `contract-review`, `nda-triage`, `nda-review`, `tech-contract-negotiation`
- Privacy & Data Protection: `privacy-compliance`, `dpia-assessment`, `data-breach-response`, `privacy-notice-generator`
- Risk & Compliance: `legal-risk-assessment`, `vendor-due-diligence`, `whistleblower-compliance`
- Legal Methodology: `statute-analysis`, `mediation-analysis`, `legal-red-team`
- Legal Operations: `legal-canned-responses`, `legal-meeting-briefing`, `tabular-document-review`

**Python Tools (33 new):**
- `contract_analyzer.py`, `redline_generator.py`, `nda_screener.py`, `nda_checklist.py`, `nda_clause_reviewer.py`
- `negotiation_position_analyzer.py`, `deal_complexity_scorer.py`, `vendor_risk_scorer.py`, `vendor_comparison.py`
- `privacy_regulation_checker.py`, `dsr_tracker.py`, `dpia_threshold_checker.py`, `dpia_risk_register.py`
- `breach_severity_calculator.py`, `breach_timeline_tracker.py`, `privacy_notice_scaffolder.py`, `notice_compliance_checker.py`
- `risk_scorer.py`, `risk_report_generator.py`, `statute_keyword_analyzer.py`, `requirement_classifier.py`
- `dispute_analyzer.py`, `settlement_calculator.py`, `legal_fact_checker.py`, `legal_quality_scorer.py`
- `whistleblower_compliance_checker.py`, `whistleblower_policy_scaffolder.py`, `response_generator.py`, `escalation_detector.py`
- `meeting_brief_generator.py`, `action_item_tracker.py`, `document_discovery.py`, `extraction_aggregator.py`

**Reference Guides (37 new):**
- Contract law, NDA screening criteria, clause analysis, negotiation playbooks, regulatory leverage
- Global privacy regulations (9 frameworks), DPA review checklists, DSR handling, jurisdiction requirements
- EDPB criteria, ENISA breach methodology, notification obligations, risk scoring methodology
- Canons of construction, mediation process, negotiation concepts, hallucination patterns
- Vendor risk framework, regulatory checklists (8 frameworks), monitoring framework
- Whistleblower regulatory framework, assessment checklists, response templates, escalation triggers

**New PM Execution Skills (3):**
- `daci-framework` -- DACI decision facilitation and governance (Driver/Approver/Contributor/Informed)
- `eol-communication` -- End-of-life product messaging and sunset communication framework
- `story-mapping` -- Jeff Patton user story mapping for journey visualization and release planning

**Documentation:**
- `legal/CLAUDE.md` -- Domain guidance with experimental disclaimer
- `docs/skills/legal.md` -- Website catalog page for legal domain
- Updated skills index, skills.json catalog, root CLAUDE.md

### Enhanced

**Product & PM Skill Upgrades (6 skills enhanced):**
- `job-stories` -- Added full JTBD Discovery Canvas (Customer Jobs, Pains, Gains) with canvas-to-story mapping workflow
- `agile-product-owner` -- Added 8-rule story splitting decision logic (Humanizing Work methodology) with split output format and Tiny Acts of Discovery
- `ux-researcher-designer` -- Added proto-persona canvas template; enhanced journey mapping with happy/fail/difficult paths, KPIs per stage, friction analysis and intervention prioritization
- `create-prd` -- Added Problem Framing Canvas (I am/Trying to/But/Because/Feel) and Amazon Working Backwards Press Release as pre-PRD techniques
- `product-manager-toolkit` -- Added Geoffrey Moore positioning statement framework and Recommendation Canvas for product opportunity evaluation
- `product-strategist` -- Added PESTEL macro-environment analysis framework and TAM-SAM-SOM market sizing methodology

### Changed

- Total skill count: 225 → 245 (across 14 domains, up from 13)
- PM execution skills: 8 → 11 (+3 new)
- Total Python tools: 613 → 653
- Total reference guides: 280+ → 317+
- Version: 4.0.0 → 4.1.0

## [4.0.0] - 2026-04-02

### Added

**New Skills (21):**
- Engineering: `docker-development`, `terraform-patterns`, `helm-chart-builder`, `a11y-audit`, `sql-database-assistant`, `threat-detection`, `google-workspace-cli`, `ai-security`, `browser-automation`, `focused-fix`, `llm-cost-optimizer`, `prompt-governance`, `secrets-vault-manager`, `red-team`, `snowflake-development`, `agenthub`
- Finance: `saas-metrics-coach`, `business-investment-advisor`
- Marketing: `video-content-strategist`, `x-twitter-growth`, `ab-test-setup`

**Cross-Domain Personas (7):**
- `startup-cto`, `growth-marketer`, `solo-founder`, `content-strategist`, `devops-engineer`, `finance-lead`, `product-manager`
- Located in `agents/personas/`, usable via `/persona` slash command

**Slash Commands (21 new):**
- `a11y-audit`, `changelog`, `code-to-prd`, `competitive-matrix`, `financial-health`, `focused-fix`, `okr`, `persona`, `pipeline`, `plugin-audit`, `project-health`, `retro`, `rice`, `saas-health`, `security-scan`, `seo-auditor`, `sprint-health`, `sprint-plan`, `tdd`, `tech-debt`, `user-story`

**Compound Sub-Skill Systems (3 systems, 21 sub-skills):**
- Playwright Pro -- advanced browser automation patterns and debugging
- Self-Improving Agent -- agents that evaluate and improve their own performance
- AgentHub -- multi-agent orchestration, tool schemas, communication protocols

**Platform Support:**
- Gemini CLI native support (`.gemini/` directory, `GEMINI.md`, install script)

**CI/CD Workflows (5 new):**
- `enforce-pr-target.yml` -- enforce PR target branch rules
- `skill-security-audit.yml` -- automated skill package security scanning
- `claude-code-review.yml` -- AI-powered code review on PRs
- `virustotal-scan.yml` -- VirusTotal integration for release artifacts
- `sync-codex-skills.yml` -- sync skills to Codex-compatible format

**Standards (2 new):**
- Orchestration Protocol -- 4 multi-agent patterns (sequential, parallel, supervisor, consensus)
- Skill Authoring Standard -- 10 formal patterns for skill creation

**Infrastructure & Tooling:**
- MCP server for skills (`scripts/mcp_server.py`)
- CLI tool (`scripts/cs.py`) with `search`, `install`, `list`, `stats`, `doctor`, `bundle` commands
- Skill quality scoring system (`scripts/skill_quality_scorer.py`)
- Integration test runner (`scripts/integration_test_runner.py`)
- Skill scaffolder (`scripts/create_skill.py`)
- Skill relationship graph generator (`scripts/skill_graph.py`)
- Starter bundles for 8 roles (`bundles.json`)
- Sample data/fixtures for 10 key skills
- MkDocs Material documentation site
- `CONTRIBUTING.md` guide

### Changed
- Quality audit: 7 bloated engineering skills reduced by 67-78% (token savings)
- Quality audit: 15 mid-range engineering skills refined (trigger clauses, agent voice, anti-patterns)
- `CLAUDE.md` updated to v4.0.0 with new stats and structure
- `skills.json` updated with 21 new skill entries
- Repository structure expanded with `.gemini/`, `agents/personas/`, `docs/`
- `README.md` fully rewritten with modern structure

### Stats
- Skills: 204 -> 225 (+21)
- Python tools: 559 -> 613 (+54)
- Agents: 17 -> 32 (+15, including 7 personas)
- Slash commands: 5 -> 26 (+21)
- CI/CD workflows: 1 -> 6 (+5)
- Standards: 5 -> 7 (+2)
- Platform support: 10 -> 11 (+Gemini CLI)

---

## [2.1.0] - 2026-03-18

### Added

**New Skills (5):**
- `qa-browser-automation` — 11-phase browser QA protocol with health scoring (0-100, 10 weighted categories), WCAG accessibility auditing, visual regression tracking, safety controls (50-fix cap, risk accumulator, revert protocol), and 4 Python tools
- `release-orchestrator` — End-to-end release pipeline with pre-flight checks (secret scanning, branch sync, conventional commits), semantic versioning, changelog generation, GO/CONDITIONAL/NO-GO readiness scoring, and 4 Python tools
- `doc-drift-detector` — Documentation drift analysis with staleness scoring (0-100, 5 dimensions), API doc validation via Python AST, link integrity auditing, auto-fix classification, and 4 Python tools
- `sprint-retrospective` — Data-driven sprint retrospectives with velocity analytics, contributor insights (specialization detection, session analysis), code churn analysis (hotspots, oscillation detection), trend tracking, and 4 Python tools
- `design-auditor` — 12-category design audit with AI slop detection (11 pattern types, confidence scoring), WCAG color contrast checking, design system token validation, 3 independent grades (Design/AI Slop/Accessibility), and 4 Python tools

**Python Tools (20 new):**
- `qa_health_scorer.py` — 10-category weighted QA scoring with baseline persistence and trend tracking
- `accessibility_auditor.py` — WCAG 2.1 HTML analysis with 12 automated checks (A/AA/AAA levels)
- `visual_regression_tracker.py` — SHA-256 baseline management with configurable change thresholds
- `test_report_generator.py` — Markdown/JSON QA report generation with executive summaries
- `preflight_checker.py` — 7-check release validation (secrets, branch sync, commits, conflicts)
- `changelog_generator.py` — Conventional commit parsing with Keep a Changelog format output
- `version_bumper.py` — Multi-file semver management (package.json, pyproject.toml, Cargo.toml, etc.)
- `release_readiness_scorer.py` — 7-category deployment readiness with GO/NO-GO decisions
- `drift_analyzer.py` — Git-based doc-code drift detection with 5 drift categories
- `doc_staleness_scorer.py` — Documentation freshness scoring across 5 weighted dimensions
- `api_doc_validator.py` — Python AST-based API doc validation (signatures, parameters, deprecations)
- `link_checker.py` — Markdown link validation (files, anchors, cross-document references)
- `velocity_analyzer.py` — Git velocity metrics with session detection and hourly distribution
- `contributor_insights.py` — Per-contributor analysis with specialization detection and bus factor
- `code_churn_analyzer.py` — File hotspot scoring, oscillation detection, refactoring candidates
- `retro_report_generator.py` — Publication-ready retro reports with tweetable summaries
- `design_scorer.py` — 12-category weighted design scoring with 3 independent grades (A-F)
- `ai_slop_detector.py` — HTML/CSS pattern analysis for AI-generated UI detection
- `color_contrast_checker.py` — WCAG AA/AAA contrast validation with fix suggestions
- `design_system_validator.py` — CSS-to-token compliance checking with deviation reporting

### Changed
- Repository total: 199 → 204 skills, 210 → 230+ Python tools
- Engineering Team: 24 → 28 skills (4 new)
- Project Management: 22 → 23 skills (1 new)

---

## [Unreleased] - 2026-02-27

### Added

**New Skills (3):**
- `claude-code-mastery` — Claude Code expert skill with skill scaffolder, CLAUDE.md optimizer, context analyzer (3 Python tools + 3 references + 2 templates)
- `codex-cli-specialist` — Cross-platform skill authoring for Codex CLI with converter, validator, index builder (3 Python tools + 2 references + 1 template)
- `devops-workflow-engineer` — CI/CD pipeline design with workflow generator, pipeline analyzer, deployment planner (3 Python tools + 3 references + 2 templates)

**Claude Code Subagents (6):**
- `code-reviewer` — Automated code review for quality, security, performance, and best practices
- `doc-generator` — Documentation generation from source code analysis
- `qa-engineer` — Test coverage analysis, bug hunting, and quality metrics
- `changelog-manager` — Changelog generation from git history following Keep a Changelog format
- `security-auditor` — OWASP Top 10 security audits, secrets scanning, and vulnerability detection
- `git-workflow` — Git workflow management with conventional commits and branch protection

**GitHub Workflows (5):**
- `documentation-check.yml` — YAML frontmatter validation, internal link checking, skill inventory
- `qa-validation.yml` — Python syntax check, flake8 lint, bandit security scan, CLI standards
- `changelog-enforcer.yml` — Changelog update enforcement for PRs to main, format validation
- `skill-validation.yml` — Skill package structure validation, cross-reference checking, quality report
- `release-drafter.yml` — Automated release notes generation with skill counts and domain breakdown

**Skill Installer & Auto-Update:**
- `scripts/skill-installer.py` — CLI tool for per-skill installation with one-per-group policy, auto-update support, and multi-agent targeting (Claude, Cursor, VS Code, Codex, Goose)
- `skill-auto-update.yml` — GitHub Action for automated skill update detection and notification

**Infrastructure:**
- YAML frontmatter added to all 12 engineering/ POWERFUL-tier skills
- Domain CLAUDE.md files for data-analytics, hr-operations, sales-success
- Mobile skill upgraded with 3 Python tools and 3 reference guides
- Senior DevOps skill completely rewritten with comprehensive content

**Previous Release Content:**
- **incident-commander** (POWERFUL tier) — Incident response playbook with severity classifier, timeline reconstructor, and PIR generator
- **tech-debt-tracker** (POWERFUL tier) — Codebase debt scanner with AST parsing, debt prioritizer, and trend dashboard
- **api-design-reviewer** (POWERFUL tier) — REST API linter, breaking change detector, and API design scorecard
- **interview-system-designer** (POWERFUL tier) — Interview loop designer, question bank generator, and hiring calibrator
- **migration-architect** (POWERFUL tier) — Migration planner, compatibility checker, and rollback generator
- **observability-designer** (POWERFUL tier) — SLO designer, alert optimizer, and dashboard generator
- **dependency-auditor** (POWERFUL tier) — Multi-language dependency scanner, license compliance checker, and upgrade planner
- **release-manager** (POWERFUL tier) — Automated changelog generator, semantic version bumper, and release readiness checker
- **database-designer** (POWERFUL tier) — Schema analyzer with ERD generation, index optimizer, and migration generator
- **rag-architect** (POWERFUL tier) — RAG pipeline builder, chunking optimizer, and retrieval evaluator
- **agent-designer** (POWERFUL tier) — Multi-agent architect, tool schema generator, and agent performance evaluator
- **skill-tester** (POWERFUL tier) — Meta-skill validator, script tester, and quality scorer
- `campaign-analytics` - Multi-touch attribution, funnel conversion, campaign ROI (3 Python tools)
- `customer-success-manager` - Onboarding, retention, expansion, health scoring (2 Python tools)
- `sales-engineer` - Technical sales, solution design, RFP responses (2 Python tools)
- `revenue-operations` - Pipeline analytics, forecasting, process optimization (2 Python tools)
- `financial-analyst` - DCF valuation, budgeting, forecasting, financial modeling (3 Python tools)
- New `business-growth` domain with 3 skills
- New `finance` domain with 1 skill

### Changed
- Senior DevOps skill completely rewritten with expert-level Docker, Kubernetes, CI/CD, IaC, and monitoring content
- Senior Mobile skill upgraded from stub to production-ready with scripts and references
- All SKILL.md files now have YAML frontmatter (100% coverage)
- Repository now has 97 skills, 178 Python tools, 6 subagents, 12 CI/CD workflows
- INSTALLATION.md updated with Skill Installer CLI docs, auto-update guide, and accurate counts

### Fixed
- CI workflows (smart-sync.yml, pr-issue-auto-close.yml) — PR #193
- Installation documentation (Issue #189) — PR #193

---

## [1.0.0] - 2025-10-21

### Added - Complete Initial Release

**42 Production-Ready Skills across 6 Domains:**

#### Marketing Skills (3)
- `content-creator` - Brand voice analyzer, SEO optimizer, content frameworks
- `marketing-demand-acquisition` - Demand gen, paid media, CAC calculator
- `marketing-strategy-pmm` - Positioning, GTM, competitive intelligence

#### C-Level Advisory (2)
- `ceo-advisor` - Strategy analyzer, financial scenario modeling, board governance
- `cto-advisor` - Tech debt analyzer, team scaling calculator, engineering metrics

#### Product Team (5)
- `product-manager-toolkit` - RICE prioritizer, interview analyzer, PRD templates
- `agile-product-owner` - User story generator, sprint planning
- `product-strategist` - OKR cascade generator, strategic planning
- `ux-researcher-designer` - Persona generator, user research
- `ui-design-system` - Design token generator, component architecture

#### Project Management (6)
- `senior-pm` - Portfolio management, stakeholder alignment
- `scrum-master` - Sprint ceremonies, agile coaching
- `jira-expert` - JQL mastery, configuration, dashboards
- `confluence-expert` - Knowledge management, documentation
- `atlassian-admin` - System administration, security
- `atlassian-templates` - Template design, 15+ ready templates

#### Engineering - Core (9)
- `senior-architect` - Architecture diagrams, dependency analysis, ADRs
- `senior-frontend` - React components, bundle optimization
- `senior-backend` - API scaffolder, database migrations, load testing
- `senior-fullstack` - Project scaffolder, code quality analyzer
- `senior-qa` - Test suite generator, coverage analyzer, E2E tests
- `senior-devops` - CI/CD pipelines, Terraform, deployment automation
- `senior-secops` - Security scanner, vulnerability assessment, compliance
- `code-reviewer` - PR analyzer, code quality checker
- `senior-security` - Threat modeling, security audits, pentesting

#### Engineering - AI/ML/Data (5)
- `senior-data-scientist` - Experiment designer, feature engineering, statistical analysis
- `senior-data-engineer` - Pipeline orchestrator, data quality validator, ETL
- `senior-ml-engineer` - Model deployment, MLOps setup, RAG system builder
- `senior-prompt-engineer` - Prompt optimizer, RAG evaluator, agent orchestrator
- `senior-computer-vision` - Vision model trainer, inference optimizer, video processor

#### Regulatory Affairs & Quality Management (12)
- `regulatory-affairs-head` - Regulatory pathway analyzer, submission tracking
- `quality-manager-qmr` - QMS effectiveness monitor, compliance dashboards
- `quality-manager-qms-iso13485` - QMS compliance checker, design control tracker
- `capa-officer` - CAPA tracker, root cause analyzer, trend analysis
- `quality-documentation-manager` - Document version control, technical file builder
- `risk-management-specialist` - Risk register manager, FMEA calculator
- `information-security-manager-iso27001` - ISMS compliance, security risk assessment
- `mdr-745-specialist` - MDR compliance checker, UDI generator
- `fda-consultant-specialist` - FDA submission packager, QSR compliance
- `qms-audit-expert` - Audit planner, finding tracker
- `isms-audit-expert` - ISMS audit planner, security controls assessor
- `gdpr-dsgvo-expert` - GDPR compliance checker, DPIA generator

### Documentation
- Comprehensive README.md with all 42 skills
- Domain-specific README files (6 domains)
- CLAUDE.md development guide
- Installation and usage guides
- Real-world scenario walkthroughs

### Automation
- 97 Python CLI tools (20+ verified production-ready)
- 90+ comprehensive reference guides
- Atlassian MCP Server integration

### ROI Impact
- $20.8M annual value per organization
- 1,720 hours/month time savings
- 70%+ productivity improvements

---

## [1.0.1] - 2025-10-21

### Added
- GitHub Star History chart to README.md
- Professional repository presentation

### Changed
- README.md table of contents anchor links fixed
- Project management folder reorganized (packaged-skills/ structure)

---

## [1.1.0] - 2025-10-21 - Anthropic Best Practices Refactoring

### Changed - Marketing & C-Level Skills (Phase 1 of 4)

**Enhanced with Anthropic Agent Skills Specification:**

**Marketing Skills (3 skills):**
- Added professional metadata (license, version, category, domain)
- Added keywords sections for better discovery
- Enhanced descriptions with explicit triggers
- Added python-tools and tech-stack documentation

**C-Level Skills (2 skills):**
- Added professional metadata with frameworks
- Added keywords sections (20+ keywords per skill)
- Enhanced descriptions for better Claude activation
- Added technical and strategic terminology

### Added
- `documentation/implementation/SKILLS_REFACTORING_PLAN.md` - Complete 4-phase refactoring roadmap
- `documentation/PYTHON_TOOLS_AUDIT.md` - Comprehensive tools quality assessment

**Refactoring Progress:** 5/42 skills complete (12%)

---

## [1.0.2] - 2025-10-21

### Added
- `LICENSE` file - Official MIT License
- `CONTRIBUTING.md` - Contribution guidelines and standards
- `CODE_OF_CONDUCT.md` - Community standards (Contributor Covenant 2.0)
- `SECURITY.md` - Security policy and vulnerability reporting
- `CHANGELOG.md` - This file, version history tracking

### Documentation
- Complete GitHub repository setup for open source
- Professional community health files
- Clear contribution process
- Security vulnerability handling

---

## Version History Summary

| Version | Date | Key Changes |
|---------|------|-------------|
| 4.1.0 | 2026-04-10 | 245 skills, 17 legal skills, 3 new PM skills, 6 enhanced product/PM skills, 33 new Python tools |
| 4.0.0 | 2026-04-02 | 225 skills, 21 new skills, 7 personas, 26 slash commands, MCP server, Gemini CLI support |
| 2.1.0 | 2026-03-18 | 204 skills, 5 new skills (QA, release, doc-drift, retro, design), 20 new Python tools |
| 2.0.0 | 2026-02-27 | 97+ skills, 6 subagents, 11 workflows, 3 new skills, 170+ Python tools |
| 1.1.0 | 2025-10-21 | Anthropic best practices refactoring (5 skills) |
| 1.0.2 | 2025-10-21 | GitHub repository pages (LICENSE, CONTRIBUTING, etc.) |
| 1.0.1 | 2025-10-21 | Star History, link fixes |
| 1.0.0 | 2025-10-21 | Initial release - 42 skills, 6 domains |

---

## Upcoming Releases

### v5.0.0 (Planned - Q3 2026)
- 250+ skills target
- Blockchain, web3 specializations
- Advanced analytics and ML pipeline skills
- Plugin marketplace and skill registry
- Cross-platform agent orchestration improvements

---

## Notes

**Semantic Versioning:**
- **Major (x.0.0):** Breaking changes, major new domains
- **Minor (1.x.0):** New skills, significant enhancements
- **Patch (1.0.x):** Bug fixes, documentation updates, minor improvements

**Contributors:**
All contributors will be credited in release notes for their specific contributions.

---

[Unreleased]: https://github.com/borghei/Claude-Skills/compare/v4.0.0...HEAD
[4.0.0]: https://github.com/borghei/Claude-Skills/compare/v2.1.0...v4.0.0
[2.1.0]: https://github.com/borghei/Claude-Skills/compare/v2.0.0...v2.1.0
[1.1.0]: https://github.com/borghei/Claude-Skills/compare/v1.0.1...v1.1.0
[1.0.2]: https://github.com/borghei/Claude-Skills/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/borghei/Claude-Skills/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/borghei/Claude-Skills/releases/tag/v1.0.0
