# What the tools check, and where each rule comes from

The tools judge a business profile, a listings export and a reviews export that you supply. They do
not fetch anything from Google or from any directory. Each rule below is either **published** (it
comes from Google's own help pages, named here) or an **internal heuristic** (a rule of thumb the
author uses; Google does not publish it). Findings carry the same label. Google changes these pages,
so check the current text before you act on a finding that cites them.

## Published sources

| Short name | Where it lives |
|---|---|
| GBP guidelines | Google Business Profile Help, "Guidelines for representing your business on Google" (sections on business name, address, hours, categories) |
| GBP reviews | Google Business Profile Help, "Read and reply to reviews", and the Maps user-contributed content policy |

## Rules by check

| Check (tool) | Rule | Basis |
|---|---|---|
| Name should be the real-world name (`profile_audit`, `nap_audit`) | The name should reflect how the business presents itself in the real world: signage, stationery, what customers call it. No extra keywords, taglines, location descriptors, phone numbers or URLs. | Published: GBP guidelines |
| Name stuffing signals (`profile_audit`) | Which signals (promo words, separator tails, city in name, two category words, repeated word) count as stuffing, and that two soft signals flag a name | Internal heuristic |
| Name length (`profile_audit`) | `name.max_chars` in `local-seo-rules.json` | Verify: the author could not re-confirm the figure; edit it if the editor shows another limit |
| Primary category present (`profile_audit`) | One primary category that describes what the business is | Published: GBP guidelines (categories) |
| Additional category count (`profile_audit`) | `categories.max_additional` | Verify, as above |
| Hours for every day (`profile_audit`) | Regular hours stated for each day, closed days stated as closed | Published: GBP guidelines (hours); "an unlisted day is not closed" is this tool's reading |
| Overlapping or zero-length ranges (`profile_audit`) | A day's ranges should not overlap | Internal heuristic |
| Photo count, attributes (`profile_audit`) | Google publishes no minimum | Internal heuristic |
| Listings match the profile (`nap_audit`) | Name, address, suite, phone, website and hours agree after normalising abbreviations, punctuation and formats | Internal heuristic: citation consistency is a long-standing local SEO convention, not a documented Google ranking rule |
| Duplicate listing on one source (`nap_audit`) | One listing per source and location | Internal heuristic; Google's guidelines ask owners to remove or merge duplicates of the same profile |
| Reply rate, reply latency, unanswered low ratings, rating trend, stale profile (`review_audit`) | Thresholds in `reviews` of the rules file | Internal heuristic: Google advises replying to reviews but publishes no target |

## Changing a threshold

Everything numeric lives in `references/local-seo-rules.json`. Copy it, edit the figure and pass
`--rules my_rules.json` to `profile_audit.py` or `review_audit.py`. If you know a figure is out of
date, change it there rather than working around the finding.

## What no tool here can see

Ranking position, the actual search or Maps results, review authenticity, whether a listing is claimed,
photos' content, special and holiday hours, and anything on a page you did not export.
