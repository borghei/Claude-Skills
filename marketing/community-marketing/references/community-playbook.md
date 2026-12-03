# Community playbook

Reference for the `community-marketing` skill. Thresholds named here are internal heuristics, not
community rules. A community's own written rules and its moderators always outrank them.

## How the draft checker reads rules

Each pasted rule line is matched by wording. Matched rules become checks on your draft; a rule it does
not recognise, or one that is conditional, is listed under "Check by hand".

| Rule wording (examples) | What the tool checks |
|---|---|
| "No self-promotion / advertising / spam" | Sales phrases in the draft, links to a domain you pass with `--own-domain` |
| "No links", "no more than two links" | Link count |
| "No affiliate / referral / tracking links" | `?ref=`, `utm_` parameters, "use code", "referral code" |
| "No link shorteners" | bit.ly, tinyurl.com, t.co and similar |
| "No ALL CAPS", "no clickbait", "no exclamation marks" | The title |
| "Titles must start with [Tag]" | The title carries one of the tags |
| "At least 40 words", "no more than 500 words" | Body length |
| "No DMs / private messages" | "DM me", "message me" and similar in the draft |
| "No emoji", "no vote requests", "no invites", "no job posts" | Matching words in the draft |
| "Disclose your affiliation" | A relationship statement when the draft promotes or links your own thing |

Always by hand: "allowed on Fridays", "once a month", "approved by mods", 9:1 style ratios (use the
history analyzer), flair chosen at submit time, AI-content rules, topic and quality rules, duplicates.

## Value before the ask

Internal heuristic: at least 60 words of substance (the problem, what you tried, what you found) before
the first link or call to action. Change it with `--min-value-words`.

## Disclosure

If the draft links to or promotes something you own, work on, or are paid for, say so in the first
lines in your own words. Where a rule or a law requires it (advertising and endorsement rules differ by
country), the wording is yours to get right; this skill does not give legal advice.

## Platform limits

`references/platform-limits.json` holds Reddit's title and post length, and Discord's message length, with
the sources to check. Slack and forum figures are not built in: pass `--max-title-chars` and `--max-chars`.
Platforms change these figures; check the current help pages.

## Account-history thresholds

| Setting | Default | Why it is configurable |
|---|---|---|
| `--max-promo-share` | 0.10 | Many communities state their own ratio; use theirs |
| `--min-items` | 10 | Below this a share is too noisy to judge; it is reported as too few |
| `--max-promo-per-week` | 2 | Promotional items in any 7 days |
| `--max-posts-per-week` | 3 | Posts in any 7 days |
| `--low-engagement` | 0.5 | A median below half of your own comparison median is flagged |
