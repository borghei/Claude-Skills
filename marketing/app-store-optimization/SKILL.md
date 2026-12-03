---
name: app-store-optimization
description: >
  App Store Optimization toolkit for researching keywords, optimizing metadata,
  and tracking mobile app performance on Apple App Store and Google Play Store.
license: MIT + Commons Clause
metadata:
  version: 1.1.0
  author: borghei
  category: marketing
  domain: aso
  updated: 2026-06-15
  tags: [aso, app-store, google-play, keywords, ratings]
---
# App Store Optimization (ASO)

ASO tools for researching keywords, optimizing metadata, analyzing competitors, and improving app store visibility on Apple App Store and Google Play Store. This file is a lean map — execute a task by loading the matching reference below.

## Core Capabilities

- **Keyword research** — seed/expand/score keywords by relevance, volume, competition, and conversion intent; map to metadata placements
- **Metadata optimization** — title, subtitle/short description, iOS keyword field, and full description against platform character limits and density targets
- **Competitor analysis** — keyword matrices, gap analysis, visual and ratings benchmarking across the top 10 competitors
- **Launch & A/B testing** — structured launch checklists, timing, and conversion experiments with sample-size and significance math
- **Reviews & localization** — sentiment/theme/issue extraction and multi-market metadata adaptation
- **8 Python command-line tools** — `keyword_analyzer`, `metadata_optimizer`, `competitor_analyzer`, `aso_scorer`, `ab_test_planner`, `review_analyzer`, `launch_checklist`, `localization_helper` (stdlib only, analyze data you provide; shared CLI plumbing in `scripts/aso_cli.py`)

## When to Use

- Researching or scoring keywords for an app store listing
- Optimizing a title/subtitle/description/keyword field for ranking and conversion
- Auditing competitors for keyword gaps and positioning opportunities
- Planning an app launch or running a store-listing A/B test
- Analyzing reviews or planning multi-market localization

## Clarify First

Before generating, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Platform:** Apple App Store vs Google Play (different character limits, keyword field vs description indexing, ranking factors).
- **App category + seed keywords:** the app's space and starting terms (drives keyword research + scoring).
- **Primary goal:** ranking visibility vs conversion rate (shapes metadata, title/subtitle, and screenshot priorities).
- **Target market/locale:** which storefronts (drives localization + keyword volume estimates).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Quick Start

Every tool reads a file you supply (JSON, or CSV where noted), prints a verdict line (`PASS` or
`FIX N issues`), what it read and could not read, findings that quote your input with a fix each,
at most three next actions, and a paste-ready artifact. Add `--format json` for the same report as JSON.

```bash
python3 scripts/keyword_analyzer.py assets/sample_keywords.csv        # rank your keywords (CSV or JSON)
python3 scripts/metadata_optimizer.py assets/flawed_listing.json      # limits, keyword field, coverage
python3 scripts/competitor_analyzer.py assets/sample_competitors.json # keyword, rating, content gaps
python3 scripts/aso_scorer.py assets/sample_metrics.json              # health score from your metrics
python3 scripts/ab_test_planner.py assets/sample_ab_test.json         # sample size, duration, significance
python3 scripts/ab_test_planner.py --cvr 0.05 --lift 0.10 --daily-visitors 1500
python3 scripts/review_analyzer.py assets/sample_reviews.csv          # issues, requests, trend, replies
python3 scripts/launch_checklist.py assets/sample_launch.json         # submission check, checklist, timeline
python3 scripts/localization_helper.py assets/sample_locales.json     # per-locale limits, translator brief
```

**Exit codes (all eight tools):** `0` clean, `1` findings to act on, `2` unusable input (missing or
empty file, invalid JSON/CSV, wrong shape), printed as one `BLOCKED:` line on stderr.

Each tool ships a sound (`assets/sample_*`), a flawed (`assets/flawed_*`) and a malformed
(`assets/malformed_*`) input; `assets/contract.json` lists the expected exit code of each run.
Scoring weights and thresholds in these scripts are internal heuristics and are labelled as such in
the output; volumes, rankings and ratings come only from your input.

Real output (`python3 scripts/metadata_optimizer.py assets/flawed_listing.json`, excerpt):

```
FIX 5 issues

Read assets/flawed_listing.json: platform: apple, fields: 4, target keywords: 3

Findings:
  1. [over-limit] metadata.title: 45 chars: "TaskFlow - The Best Task Manager and Todo App"
     rule: apple limit for title is 30 characters
     fix:  Replace title with "TaskFlow - task manager" (23 chars), or rewrite it under 30.
  2. [keyword-field-waste] metadata.keywords: "task, tasks, manager, todo, todo, planner, planners" (...)
     rule: Apple keyword field: 100 chars, comma-separated without spaces; title/subtitle words are already indexed; singular covers plural
     fix:  Replace the keyword field with "planner,team,habit,tracker" (26/100 chars).
```

The analysis classes stay importable (`from keyword_analyzer import KeywordAnalyzer`); see the Tool
Reference for input formats, classes and methods.

## References

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/aso-workflows.md](references/aso-workflows.md)** — step-by-step procedures, scoring criteria, placement tables, structure diagrams, templates, and before/after examples for all five workflows. Read when executing keyword research, metadata optimization, competitor analysis, launch, or A/B testing.
- **[references/tool-reference.md](references/tool-reference.md)** — command lines, input formats and exit codes for the 8 tools, plus classes, methods, parameters, returns and convenience functions. Read before invoking a tool.
- **[references/operations-and-benchmarks.md](references/operations-and-benchmarks.md)** — troubleshooting table, success criteria/targets, platform limitations, proactive triggers, output artifacts, communication standards, related skills, and the full integration matrix. Read when diagnosing issues, setting targets, or wiring into other tools.
- **[references/keyword-research-guide.md](references/keyword-research-guide.md)** — research methodology, evaluation framework, and tracking. Read for deep keyword discovery and selection.
- **[references/platform-requirements.md](references/platform-requirements.md)** — iOS and Android metadata specs and visual asset requirements. Read when validating fields against platform rules.
- **[references/aso-best-practices.md](references/aso-best-practices.md)** — optimization strategies, rating management, and launch tactics. Read for proven tactics and playbooks.

## Scope & Limitations

**In scope:** keyword research, metadata optimization and character-limit validation, competitor ASO analysis (public data), A/B test planning with significance math, launch/seasonal/localization planning, and review sentiment analysis for Apple App Store and Google Play Store.

**Out of scope:** real-time store data fetching (scripts analyze static data you provide), Apple Ads (formerly Apple Search Ads) / Google Ads campaign management, creative asset design, cross-device attribution (use an MMP), in-app analytics/retention, and revenue/subscription pricing.

**Data constraints:** no official search-volume API exists for either store (estimates use third-party tools or heuristics); competitor and review data are limited to public info; historical ranking data needs external tools (AppTweak, Sensor Tower, data.ai); Apple's June 2025 update indexes screenshot text, which these scripts do not yet analyze. See [references/operations-and-benchmarks.md](references/operations-and-benchmarks.md) for details.

## Integration Points

Connects to **Apple App Store Connect** and **Google Play Console** (metadata submission, Product Page Optimization / Store Listing Experiments), **Apple Ads** (formerly Apple Search Ads; keyword discovery), **ASO tools** (AppTweak, Sensor Tower, data.ai for volume/ranking data), **analytics** (Firebase/Mixpanel/Amplitude for engagement signals), and the **campaign-analytics** and **content-creator** skills. Full connection details and data flows: [references/operations-and-benchmarks.md](references/operations-and-benchmarks.md).
