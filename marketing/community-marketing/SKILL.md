---
name: community-marketing
description: >
  Post in Reddit, Discord, Slack and forum communities without removal: check a
  draft against the community's pasted rules and audit your promotion share and cadence.
  Use when drafting a community post, after a removal, or before a launch.
license: MIT
metadata:
  version: 1.0.0
  author: borghei
  category: marketing
  domain: community
  updated: 2026-12-03
  tags:
    - community
    - reddit
    - discord
    - slack
    - self-promotion
    - moderation
---
# Community Marketing

Get a post past the moderators and the readers. Paste the community's rules and your draft; get every
conflict quoted with the rule it breaks and a fix. Export your own activity and see whether you are
promoting more than the community tolerates.

**Nothing posts or fetches.** The tools read only the files you pass them. They do not log in, scrape,
read an API or look up rules; you paste the rules and export your history.

## What you get

Paste a draft and the rules; get a verdict and one grounded finding per problem.

```bash
python3 scripts/draft_checker.py assets/flawed_draft.md --rules assets/sample_rules.txt --own-domain brightleaf.example
```

Real output (excerpt, exit 1):

```
FIX 11 issues

Read assets/flawed_draft.md: title "CHECK THIS OUT!! Game changer invoicing app", 55 words, 4 links; assets/sample_rules.txt: 10 rules (8 matched to checks, 2 to check by hand)
Offline: nothing is posted, fetched or logged in to; only the files you passed were read.

Findings:
  1. [rule-promo] body: promotional wording or own link: "discount", "use code", "sign up", "free trial"
     rule: community rule 1 - "No self-promotion, advertising or spam in posts."
     fix:  Remove the pitch and the link, or post it only where the rules allow it. Lead with what you learned or built, not what you sell.
  2. [rule-link-limit] body: 4 links, limit 1
     rule: community rule 2 - "No more than one link per post."
     fix:  Cut to 1 link(s); keep the one the reader needs most.
  3. [rule-title-caps] title: "CHECK THIS OUT!! Game changer invoicing app"
     rule: community rule 3 - "Titles must be descriptive and must not use ALL CAPS or clickbait wording."
     fix:  Rewrite in sentence case: "Check this out! Game changer invoicing app".
  4. [rule-clickbait] title: "CHECK THIS OUT!! Game changer invoicing app"
  ...
```

And for your account history (`python3 scripts/account_history.py assets/flawed_history.csv`, excerpt, exit 1):

```
FIX 7 issues

Read assets/flawed_history.csv: 17 rows, 3 communities, 12 posts
Offline: nothing is posted, fetched or logged in to; only the files you passed were read.

Findings:
  1. [promo-share] all communities: 9 of 17 items promotional (53%); limit 10%
     rule: internal heuristic
     fix:  Add 73 genuine non-promotional comments or posts in all communities before the next promotional one (need 90 items for 9 promotional at 10%).
  2. [lurk-first] Acme Discord: first activity on 2026-10-02 was promotional (post)
     rule: internal heuristic
     fix:  For new communities, comment helpfully for a couple of weeks before any promotional post; for Acme Discord, start with answers to other people's questions.
  ...
```

The sound sample (`assets/sample_draft.md` with the same rules) prints `PASS`, exit 0.

## When to Use

- Drafting a post for a community with written rules, and you want it checked before you submit
- A post was removed, or got no traction, and you want to know why
- Planning a launch across communities and you need to know how much promotion your account can carry [RECOMMENDED]

## Clarify First

Ask about the two or three inputs that change the result; if the user wants an answer now, state the
assumption you used.

- **The community's rules, verbatim.** Without them only the internal heuristics run; the tool refuses to run without `--rules`. Ask the user to paste the sidebar or pinned rules, and any ratio the community states.
- **What the user is promoting and who owns it.** Drives `--own-domain` and the disclosure line.
- **Platform.** Reddit and forums need a title; Discord and Slack do not. Sets length limits.
- **Account history.** Date, community, post or comment, promotional or not, score. Without it, only the draft can be checked.

## Quick Start

```bash
python3 scripts/draft_checker.py draft.md --rules rules.txt --platform reddit --own-domain acme.example
python3 scripts/account_history.py history.csv --max-promo-share 0.1
```

Both print a verdict (`PASS`, `FIX n issues`), what they read, findings that quote your input, at most
three next actions, and add `--format json` for the same report. Exit codes: `0` clean, `1` findings,
`2` unusable input (one `BLOCKED:` line on stderr). Samples: `assets/sample_*`, `flawed_*`,
`malformed_*`; `assets/contract.json` lists the runs.

## Workflows

### 1. Before posting

1. Get the rules verbatim and the draft. Run `draft_checker.py` with `--own-domain` for every site you own.
2. Fix every `rule-*` finding first (a pasted rule is broken), then the heuristics.
3. Read "Check by hand": conditional rules (weekly threads, ratios, flair, AI-content) are yours to judge.
4. Re-run until it prints `PASS`, then post it yourself. The tool never posts.

### 2. Audit your account

1. Export or write down your activity as the CSV. Mark promotional honestly: anything that links to or names your product, or is for your benefit.
2. Run `account_history.py`. Use the community's own ratio for `--max-promo-share` when it states one.
3. Fix `lurk-first` and `promo-share` before anything else: add the comments it counts, then post.
4. Compare engagement: a community whose median is under half your own median is not worth more promotion yet.

### 3. After a removal

Paste the rules and the removed post into the checker. The finding that quotes a rule is the likely
reason; ask the moderators in the community's own modmail or thread, politely, before reposting.

## Anti-Patterns: the most damaging mistakes

### Posting the pitch first

**Mistake:** Posting the pitch first. A link or a sales phrase in the opening lines is removed on sight, and a new account whose first activity is promotional is treated as a spammer. Comment helpfully first; the tool flags `lurk-first`.

### Hiding the affiliation

**Mistake:** Hiding the affiliation. Linking your own product without saying so gets the post removed and your reputation with it. Say it in the first lines.

### Reading "allowed on Fridays" as "allowed"

**Mistake:** Reading "allowed on Fridays" as "allowed". Conditional rules are never auto-passed here; the tool lists them under "Check by hand". Check them.

### Copying one post into many communities

**Mistake:** Copying one post into many communities. Each community has its own rules; run the checker per community with its own rules.

### Trusting a ratio you made up

**Mistake:** Trusting a ratio you made up. The default 10% is an internal heuristic [EXPERIMENTAL]. Use the community's stated ratio, or ask a moderator.

### Pasting tracking links

**Mistake:** Pasting tracking links. `?ref=` and `utm_` parameters read as affiliate spam where affiliate links are banned.


## Scope & Limitations

**In scope:** checking a draft against rules you paste; link, promotion, value-before-ask, title and disclosure checks; promotional share, cadence and engagement from your own history CSV.

**Out of scope:** posting, scheduling, logging in, fetching rules or history from a platform, scraping, monitoring mentions, buying upvotes or engagement, anything that evades moderation, legal advice on disclosure law, and non-English rules or drafts (the tools check English text only).

**Limits:** rule matching is by wording, so a rule phrased unusually lands in "Check by hand". Thresholds are internal heuristics and labelled so; platform limits are in `references/platform-limits.json` with sources to check against current guidelines. A PASS means no checked rule was broken, not that moderators will approve.

## References

- [references/community-playbook.md](references/community-playbook.md): which rule wordings map to checks, what stays manual, and every configurable threshold.
- [references/platform-limits.json](references/platform-limits.json): Reddit and Discord length limits with sources to check; Slack and forum figures are left for you to set.
