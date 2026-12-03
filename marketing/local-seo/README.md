# Local SEO

Audit a local business from exports you already have: the business profile, a listings (citations)
CSV and a reviews CSV. Three command-line tools, Python standard library only. The full guide is
[SKILL.md](SKILL.md).

**What it does not do:** it does not scrape Google, any directory or any review site, and it cannot see
rankings. You supply the files; the tools judge them. Missing data is reported as missing.

## Quick start

From this folder, on the bundled samples:

```bash
python3 scripts/nap_audit.py assets/sample_profile.json assets/flawed_citations.csv   # name, address, phone, hours across listings
python3 scripts/profile_audit.py assets/flawed_profile.json                           # category, hours, photos, stuffed name
python3 scripts/review_audit.py assets/flawed_reviews.csv --as-of 2026-12-03          # reply rate, latency, trend
```

Swap the samples for your own files in the same shape. Every tool takes `--format json` and `--help`.

## What you get

Real output of `python3 scripts/review_audit.py assets/flawed_reviews.csv` (excerpt, exit 1):

```
FIX 4 issues

Read assets/flawed_reviews.csv: reviews: 13, mean rating: 3.23, dated: 13

Findings:
  1. [reply-rate-low] reviews.replied: 6 of 13 reviews replied (46%)
     rule: at least 80% replied. Google's help pages advise replying to reviews but publish no reply-rate or latency target. Every number here is an internal heuristic; set your own.
     fix:  Reply to the 7 unanswered reviews, starting with the queue below.
```

| Tool | You hand it | You get |
|---|---|---|
| `nap_audit.py` | Profile JSON and a listings CSV | Name, address, suite, phone, website and hours mismatches per listing after normalising abbreviations and formats, duplicates, a paste-ready canonical block |
| `profile_audit.py` | Profile JSON | Missing primary category, missing or conflicting hours, thin photos and attributes, keyword-stuffed name with a suggested name |
| `review_audit.py` | Reviews CSV | Reply rate, reply latency, unanswered low ratings, rating trend, a reply queue |

## Exit codes

`0` clean, `1` findings to act on, `2` unusable input (one line on stderr, never a traceback). Each tool
has a sound, a flawed and a malformed sample; `assets/contract.json` lists the runs CI checks.

Rules from Google's Business Profile guidelines are cited by name; everything else is labelled
"internal heuristic" and lives in `references/local-seo-rules.json`. Check the current Google
guidelines before acting on a finding.

## Install

```bash
# Claude Code plugin (all marketing skills and agents)
/plugin marketplace add borghei/Claude-Skills
/plugin install marketing-skills@claude-code-skills

# or this skill alone
npx @borghei/claude-skills add local-seo
```
