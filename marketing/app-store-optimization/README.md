# App Store Optimization (ASO)

Check an App Store or Google Play listing against the store limits and your target keywords, rank
keywords, compare competitors, plan an A/B test, read reviews, and run a launch and localization
check. Eight command-line tools, Python standard library only. The full guide is [SKILL.md](SKILL.md).

**What it does not do:** it does not fetch store pages, rankings or search volumes. You paste or export
the data (App Store Connect, Play Console, your ASO tool's CSV) and the tools judge it. Missing figures
are reported as missing, never filled in.

## Quick start

From this folder, on the bundled samples:

```bash
python3 scripts/metadata_optimizer.py assets/flawed_listing.json      # limits, keyword field, coverage
python3 scripts/keyword_analyzer.py assets/sample_keywords.csv        # rank your keywords (CSV or JSON)
python3 scripts/competitor_analyzer.py assets/sample_competitors.json # keyword, rating, content gaps
python3 scripts/aso_scorer.py assets/sample_metrics.json              # health score from your metrics
python3 scripts/ab_test_planner.py --cvr 0.05 --lift 0.10 --daily-visitors 1500
python3 scripts/review_analyzer.py assets/sample_reviews.csv          # issues, requests, trend, replies
python3 scripts/launch_checklist.py assets/sample_launch.json         # submission check, checklist, timeline
python3 scripts/localization_helper.py assets/sample_locales.json     # per-locale limits, translator brief
```

Swap the sample for your own file in the same shape. Every tool takes `--format json` and `--help`.

## What you get

Real output of `python3 scripts/metadata_optimizer.py assets/flawed_listing.json` (excerpt, exit 1):

```
FIX 5 issues

Read assets/flawed_listing.json: platform: apple, fields: 4, target keywords: 3

Findings:
  1. [over-limit] metadata.title: 45 chars: "TaskFlow - The Best Task Manager and Todo App"
     rule: apple limit for title is 30 characters
     fix:  Replace title with "TaskFlow - task manager" (23 chars), or rewrite it under 30.
  ...
  5. [keyword-stuffing] metadata.description: 'task manager' appears 5 times in 18 words (27.78%)
     rule: per-keyword density above 2.5% reads as stuffing (internal heuristic)
     fix:  Cut 'task manager' to at most 1 use in the description; replace the rest with the feature it describes.

Suggested keyword field (paste-ready, 26/100):
  planner,team,habit,tracker
```

And `ab_test_planner.py --cvr 0.05 --lift 0.10 --daily-visitors 1500` tells you the test needs 24,575
visitors per variant and 33 days, then how much bolder the change must be to finish in 30.

| Tool | You hand it | You get |
|---|---|---|
| `metadata_optimizer.py` | Title, subtitle, keyword field, description, target keywords | Limit breaches, wasted keyword-field characters, unindexed targets, stuffing, a paste-ready keyword field and title options |
| `keyword_analyzer.py` | Keywords with your own volume, competition and relevance figures | A ranked, paste-ready keyword table |
| `competitor_analyzer.py` | Your listing and competitors' titles, ratings and descriptions | Shared title keywords, rating and content gaps |
| `aso_scorer.py` | Your metadata, ratings, keyword and conversion metrics | A 0-100 score per component, with the metrics it could not read listed |
| `ab_test_planner.py` | Baseline conversion, lift and daily traffic, or results counts | Sample size, duration and significance |
| `review_analyzer.py` | A reviews CSV (text, rating, date) | Sentiment, top issues, feature requests, monthly trend, reply drafts |
| `launch_checklist.py` | Platform, app fields, launch date, tasks done | Submission problems, the open checklist and a timeline |
| `localization_helper.py` | Source metadata and per-locale translations | Per-locale limit breaches and a translator brief |

## Exit codes

`0` clean, `1` findings to act on, `2` unusable input (one line on stderr, never a traceback). Each
sample set has a sound, a flawed and a malformed file; `assets/contract.json` lists the runs CI checks.

Thresholds marked "internal heuristic" are rules of thumb, not store policy. Store character limits
are Apple's and Google's published limits; check the current store guidelines before you submit.

## Install

```bash
# Claude Code plugin (all marketing skills and agents)
/plugin marketplace add borghei/Claude-Skills
/plugin install marketing-skills@claude-code-skills

# or this skill alone
npx @borghei/claude-skills add app-store-optimization
```

See [HOW_TO_USE.md](HOW_TO_USE.md) for example requests.
