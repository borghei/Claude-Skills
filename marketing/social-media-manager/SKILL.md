---
name: social-media-manager
description: >
  Social media strategy for B2B SaaS (platform selection, content pillars,
  community engagement, crisis response) plus three tools that read your own
  data: a profile and posts audit, a posting calendar built from your post
  history, and a weekly growth tracker. Use when auditing a social account,
  planning a content calendar from past performance, or checking follower and
  engagement trends from an analytics export.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: marketing
  domain: social-media
  updated: 2026-03-09
  frameworks: content-pillars, community-management, social-audit, crisis-response
  tags:
    - social-media
    - editorial-calendar
    - community
    - b2b-saas
    - crisis-response
---
# Social Media Manager

## What you get

Paste your profile and 30-day numbers; get each failed check quoted from your own data with one specific fix.

**Before** (`assets/flawed_audit.json`, excerpt):

```json
"content": {
  "posts_last_30_days": 6,
  "avg_engagement_rate": 1.2,
  "pillar_mix": { "educational": 30, "promotional": 50, "behind_the_scenes": 20 }
}
```

**After running `social_audit_scorer.py`** (exit 1, bio cell trimmed with `…`):

```
FIX 12 issues  social audit (linkedin): 2 of 14 checks passed
Engagement rate: 1.2% (engagements ÷ impressions, reported average)

| 3 | profile.bio_length | VP Operations at Northwind. Coffee, … | Bio is 247 characters; the linkedin field holds 220. | Cut to 220 characters: keep the first clause and the CTA, drop the rest. |
| 6 | content.frequency | 6 posts in 30 days | Below 12/month for linkedin (internal heuristic, not a published benchmark). | Add 6 posts a month: 2 more per week, … |
| 9 | content.promo_share | promotional 50% | Promotional share above 20% (internal heuristic, not a published benchmark). | Convert 2 of this month's promotional posts into customer-result posts (social proof) to get under 20%. |
```

Make those changes and the same tool on `assets/sample_audit.json` prints `PASS  social audit (linkedin): 13 of 13 checks passed`.

**Quick start** (from this skill folder):

```bash
python3 scripts/social_audit_scorer.py assets/flawed_audit.json
python3 scripts/content_calendar_generator.py assets/sample_posts.csv --weeks 4
python3 scripts/growth_tracker.py assets/sample_weekly.json
```

For the whole job end to end, use the `cs-content-strategist` agent (installed with the plugin, or `npx @borghei/claude-skills add-agent cs-content-strategist`).

---

**Category:** Marketing
**Tags:** social media strategy, content calendar, community management, engagement, growth, social audit

## Overview

Social Media Manager provides the strategic layer for building a sustainable social media presence that drives measurable business results. It covers platform selection, content architecture, community engagement, growth tactics, crisis response, and performance measurement. The emphasis is on doing 1-2 platforms exceptionally well rather than spreading thin across five.

This skill handles strategy and management. For writing individual social posts, use content-creator. For analyzing social performance data, use campaign-analytics.

---

## Clarify First

Before building the strategy, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Operating mode:** build from scratch, audit & optimize, or scale & systematize — sets the workflow and deliverables.
- **Business type & audience:** B2B SaaS, developer tools, or consumer/SMB — drives platform selection and content pillars.
- **Platforms in scope:** which 1-2 platforms (and current presence) — focuses the strategy and cadence.
- **Primary business goal:** awareness, leads, recruiting, or community — sets the metrics and pillar mix.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Operating Modes

### Mode 1: Build From Scratch
No social presence or starting a new platform. Define platform selection, content pillars, posting cadence, and 90-day growth plan.

### Mode 2: Audit & Optimize
Active presence that is underperforming. Analyze what is working, identify gaps, and rebuild the approach with data.

### Mode 3: Scale & Systematize
Growing presence that needs structure. Create content calendars, team workflows, approval processes, and measurement frameworks.

---

## Platform Selection Framework

### Decision Matrix

Choose platforms based on where your audience already is, not where you think you should be.

| Platform | Best For | Content Style | Cadence | Organic Reach |
|----------|----------|---------------|---------|---------------|
| **LinkedIn** | B2B, thought leadership, recruiting | Long-form posts, carousels, documents, video | 3-5x/week | High for personal, low for company pages |
| **X (Twitter)** | Tech, developer audiences, real-time | Short takes, threads, engagement, links | 1-3x/day | Low organic, high for threads |
| **YouTube** | Education, tutorials, long-form value | Videos (8-15 min), Shorts (<60s) | 1-2x/week | High (search-driven, evergreen) |
| **Instagram** | B2C, visual brands, lifestyle, recruiting | Reels, Stories, carousels | 4-7x/week | Medium (Reels preferred) |
| **TikTok** | Young audiences, viral, brand awareness | Short video, trends, authentic | 1-3x/day | Highest organic potential |

Cadence and reach in this table are starting points (internal heuristic), not published benchmarks.
`social_audit_scorer.py` flags only the floors it enforces: fewer than 12 posts a month on LinkedIn,
20 on X or 12 on Instagram; engagement below 2.0% (LinkedIn), 0.7% (X) or 1.5% (Instagram); and a
promotional share above 20%. It audits LinkedIn, X and Instagram only; YouTube and TikTok are not scored.

### Selection Rules

1. **Start with 1-2 platforms.** Do them exceptionally well before adding a third
2. **B2B SaaS default:** LinkedIn (company + founder personal) + X/Twitter
3. **Developer tools default:** X/Twitter + YouTube + GitHub community
4. **Consumer/SMB default:** Instagram/TikTok + YouTube
5. **Never** maintain a platform where you post less than 3x/week -- dormant accounts hurt brand perception

### Platform-Specific Optimization

**LinkedIn (B2B Priority)**
- Personal accounts usually out-reach company pages (practitioner observation; measure it on your own accounts)
- Founder/CEO posting drives more business than company page
- Carousels and document posts often lead on engagement; confirm with `content_calendar_generator.py` on your own posts
- Common starting slot: weekday mornings, local time; after 6+ posts, let your own data pick the days and hours
- First comment within 30 minutes matters for algorithm
- No external links in post body (kills reach) -- put links in first comment

**X/Twitter (Tech/Developer)**
- Threads outperform single tweets for depth
- Quote tweets with genuine commentary > retweets
- Engagement in first hour determines viral potential
- Lists are underused for audience building
- Spaces (live audio) drive rapid follower growth

**YouTube (Evergreen)**
- Thumbnail quality drives click-through more than any other packaging choice
- First 30 seconds determine if viewers stay
- Shorts feed subscribers into long-form
- SEO titles and descriptions drive long-term discovery
- Consistency matters more than production quality

---

## Content Pillar Framework

### The 5-Pillar Model

Every social strategy needs 3-5 content pillars that balance value delivery with business outcomes.

| Pillar | Purpose | Starting mix (heuristic) | Examples |
|--------|---------|------------|---------|
| **Educational** | Teach audience something useful | 40% | How-tos, frameworks, tips, tutorials |
| **Behind the Scenes** | Build trust through transparency | 20% | Process, team stories, building in public |
| **Social Proof** | Demonstrate results and credibility | 15% | Case studies, testimonials, milestones |
| **Engagement** | Start conversations, build community | 15% | Questions, polls, hot takes, debates |
| **Promotional** | Drive business outcomes | 10% | Product features, launches, offers |

**Start promotional at 10%.** If your feed feels like an ad channel, people unfollow. The tools flag a promotional share above 20% (internal heuristic, not a published benchmark), and `content_calendar_generator.py` caps promotional slots at 20%.

### Content Repurposing Chain

One piece of content can feed 5-10 social posts:

```
Blog Post (1,500 words)
  ├── LinkedIn long-form post (key insight + personal take)
  ├── X/Twitter thread (5-7 tweets breaking down the framework)
  ├── LinkedIn carousel (visual summary of key points)
  ├── Instagram Reel / TikTok (30-second key takeaway)
  ├── YouTube Short (60-second explainer)
  ├── Quote graphics (2-3 pull quotes as images)
  └── Newsletter excerpt (with link to full post)
```

---

## Content Calendar System

### Weekly Template (B2B SaaS)

| Day | Pillar | Format | Platform Focus |
|-----|--------|--------|---------------|
| Monday | Educational | Long post or thread | LinkedIn, X |
| Tuesday | Engagement | Question or poll | LinkedIn, X |
| Wednesday | Behind the Scenes | Photo, video, or story | LinkedIn, Instagram |
| Thursday | Educational | How-to or framework | LinkedIn, X, YouTube |
| Friday | Social Proof / Promo | Case study or feature | LinkedIn |

### Batch Creation Workflow

```
Week -1 (Friday, 30 min):
  Plan next week's topics, assign to pillars

Week 0 (Monday, 2 hours):
  Batch-create all 5 posts for the week
  Schedule in tool (Buffer, Hootsuite, native scheduler)

Daily (15 min):
  Reply to comments on own posts
  Engage on 5-10 relevant posts from others
  Monitor mentions and DMs

Week +1 (Friday, 30 min):
  Review last week's analytics
  Identify top performer, understand why
  Adjust next week's plan based on data
```

### Content Idea Generation

When you run out of ideas, mine these sources:

| Source | Method | Example Output |
|--------|--------|---------------|
| Customer questions | Export support/sales FAQ | "The 5 questions every new customer asks" |
| Industry news | React to trends with your take | "Here's what [news] means for [your audience]" |
| Internal discussions | Turn Slack debates into content | "Our team disagreed on X. Here's what we learned" |
| Competitor content | Improve or counter their takes | "Everyone says X. Here's why that's wrong" |
| Analytics data | Share interesting findings | "We analyzed 10K [events]. Here's what surprised us" |
| Personal experience | Founder/team stories | "The mistake that almost killed our launch" |

---

## Community Engagement Framework

### The 1:1 Rule

For every post you publish, spend equal time engaging with others' content. Social media is bilateral -- broadcasting without engaging is advertising, not community.

### Response Framework

| Scenario | Response Time | Approach |
|----------|-------------|----------|
| Product question | Under 2 hours (business hours) | Answer directly, link to docs if complex |
| Complaint (public) | Under 1 hour | Acknowledge publicly, resolve privately, follow up publicly |
| Praise | Within 4 hours | Thank them, amplify with reshare/quote |
| Feature request | Within 24 hours | Acknowledge, route to product team, set expectations |
| Troll | Ignore | Never engage unless spreading factually dangerous misinformation |
| Industry discussion | Within 4 hours | Add genuine value, share perspective, never self-promote |
| Influencer mention | Within 1 hour | Engage authentically, explore collaboration |

### Community Building Beyond Posts

| Tactic | Platform | Effort | Impact |
|--------|----------|--------|--------|
| Host weekly X Spaces | X/Twitter | 1 hr/week | High (rapid follower growth) |
| Create a Discord/Slack community | Cross-platform | 5 hrs/week | Very High (owned audience) |
| Run a LinkedIn newsletter | LinkedIn | 2 hrs/week | High (email-like engagement) |
| Collaborate on content | Any | 2 hrs/piece | High (audience crossover) |
| Comment on industry leaders' posts | Any | 15 min/day | Medium (visibility) |

---

## Crisis Response Protocol

### Definition of Crisis

A social media crisis is any event that threatens your brand reputation and is spreading (or will spread) on social platforms. Examples: public customer complaint going viral, employee controversy, security breach, product failure affecting many users.

### The 4-Hour Rule

Communicate internally within 4 hours of a crisis becoming public. Employees should never learn about company news from social media.

### Response Sequence

**Hour 0-1: Assess and Contain**
```
1. Identify the scope: How many people are discussing this? Is it growing?
2. Stop scheduled posts (pause all scheduled content immediately)
3. Draft initial response (acknowledge, do not deflect)
4. Get approval from appropriate leader (CEO for major, CMO for minor)
```

**Hour 1-4: Respond**
```
5. Post initial response on the platform where the crisis is most visible
6. Communicate internally (all-hands email or Slack)
7. Brief customer support team on response guidelines
8. Monitor all channels for spread
```

**Hour 4-24: Manage**
```
9. Provide updates as new information becomes available
10. Respond to individual comments/questions
11. Prepare detailed response or blog post if needed
12. Document everything for post-mortem
```

**What NOT to do:**
- Delete comments (makes it worse, people screenshot)
- Go silent (vacuum fills with speculation)
- Get defensive (always empathize first)
- Blame others (take responsibility for your part)
- Use humor (read the room)

---

## Social Media Audit

### Profile Audit Checklist

- [ ] Profile photo: high-quality, consistent across platforms
- [ ] Banner image: current, on-brand, communicates value
- [ ] Bio: clear value proposition, not a job title listing, includes CTA
- [ ] Link: drives to relevant landing page (not generic homepage)
- [ ] Pinned post: best-performing or most strategically important content
- [ ] Contact info: accurate and monitored

### Content Audit

- [ ] Posting consistency: regular cadence or sporadic gaps?
- [ ] Content mix: balanced across pillars or predominantly promotional?
- [ ] Format variety: text, images, video, carousels, or all one format?
- [ ] Voice consistency: brand voice matches across all posts?
- [ ] Engagement quality: genuine comments or "great post!" spam?
- [ ] Top 5 posts: what do they have in common? (format, topic, timing)
- [ ] Bottom 5 posts: what patterns emerge? (wrong time, wrong format, too promotional)

### Engagement Audit

- [ ] Response time: within 2 hours or days later?
- [ ] Response quality: genuine replies or template responses?
- [ ] Outbound engagement: actively commenting on others' content?
- [ ] Community participation: present in relevant conversations?
- [ ] DM handling: monitored and responded to?

---

## Metrics That Matter

### Primary Metrics

| Metric | What It Measures | Target | Source |
|--------|-----------------|--------|--------|
| Engagement rate (engagements ÷ impressions, or ÷ reach; always state which) | Content resonance | Floor 2.0% LinkedIn, 0.7% X, 1.5% Instagram (internal heuristic) | Platform analytics |
| Follower growth rate | Audience building momentum | Positive every week; compare with your own trailing median | Week-over-week tracking |
| Click-through rate | Content driving action | Compare with your own trailing median | UTM tracking |
| Share/save rate | Content worth keeping/spreading | Rising month-over-month | Platform analytics |
| Conversion rate | Social leading to business outcome | Depends on funnel | Attribution in GA4 |

### Metrics to Deprioritize

- **Raw follower count** without engagement context (vanity)
- **Impressions** without engagement (reach without resonance)
- **Likes** as primary metric (lowest-effort engagement)
- **Post volume** as KPI (consistency matters, not volume)

### Monthly Reporting Template

```
SOCIAL MEDIA MONTHLY REPORT: [Month Year]

Audience Growth:
  LinkedIn: [X] followers (+Y%)
  X/Twitter: [X] followers (+Y%)
  Total reach: [X] impressions

Content Performance:
  Posts published: [X]
  Average engagement rate: [X]%
  Top performing post: [link] ([X] engagements)
  Content pillar breakdown: Educational [X]%, BTS [X]%, Proof [X]%, Engagement [X]%, Promo [X]%

Business Impact:
  Website clicks from social: [X]
  Leads attributed to social: [X]
  Notable conversations/DMs: [summary]

Next Month Focus:
  - [Priority 1]
  - [Priority 2]
  - [Experiment to run]
```

---

## Growth Tactics

### Organic Growth Levers (Ranked by Impact)

1. **Consistency** -- Post on schedule. Algorithms reward reliability over bursts.
2. **Founder-led content** -- Personal accounts usually out-reach brand accounts on LinkedIn (practitioner observation, not a measured multiple).
3. **Engagement bait done right** -- Genuine questions, polls, hot takes. Not "like if you agree."
4. **Collaboration** -- Co-create content with complementary accounts. Audience crossover is the fastest growth lever.
5. **Trend riding** -- Jump on relevant trends fast, but only if authentic to your brand.
6. **Repurposing** -- One blog post becomes 5-10 social posts. Never create for a single channel.
7. **Community spaces** -- Own your audience (Discord, Slack) rather than renting it from platforms.

### Content Formats by Engagement (B2B)

No multiplier is given here on purpose: published "Nx a text post" figures vary by account and year. Measure your own with `content_calendar_generator.py`, which prints the median rate per format from your posts.

| Format | Best Platform | Why it tends to work |
|--------|---------------|----------------------|
| Carousel / Document | LinkedIn | Swipeable, high dwell time |
| Thread | X/Twitter | Shows depth, bookmarkable |
| Short video (<60s) | All | Reels/Shorts feeds favour it |
| Poll | LinkedIn, X | Low-effort engagement |
| Personal story | LinkedIn | Authenticity drives shares |

---

## Proactive Triggers

- Posting frequency dropped below 3x/week: consistency matters more than perfection. Batch-create to maintain cadence.
- Engagement rate below platform average: audit last 20 posts for patterns. Which got engagement? Which did not?
- 100% promotional content: audience fatigue incoming. Shift to 90/10 value/promo split immediately.
- No outbound engagement: spend 15 min/day commenting on relevant posts. Social media is bilateral.
- Same format every post: algorithm fatigue. Mix formats weekly.
- Growing followers but flat engagement: content is attracting but not resonating. Audit content pillars.

---

## Related Skills

| Skill | Use When |
|-------|----------|
| **content-creator** | Writing individual social posts and brand voice |
| **campaign-analytics** | Analyzing social media performance data in depth |
| **launch-strategy** | Coordinating social media around product launches |
| **email-sequence** | Converting social followers to email subscribers |
| **analytics-tracking** | Setting up social media UTM tracking and attribution |

---

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|-------------|-----|
| Engagement rate below platform average | Content not resonating or weak hooks | Audit last 20 posts for patterns. Run `social_audit_scorer.py`. |
| Posting dropped below 3x/week | No batching system or content calendar | Use `content_calendar_generator.py` and batch-create weekly. |
| Promotional share above 20% | No pillar system | Let `content_calendar_generator.py` cap promotional slots; convert the excess into customer-result posts. |
| No outbound engagement | Broadcasting without participating | Spend 15 min/day commenting on relevant posts. Social is bilateral. |
| Same format every post | Algorithm fatigue | Mix text, carousel, video, poll formats weekly. |
| Growing followers but flat engagement | Attracting but not resonating | Audit content pillars. Narrow topics to build deeper engagement. |
| Crisis going viral on social | No crisis protocol in place | Use the 4-hour rule: assess, pause scheduled posts, draft response, get approval. |

---

## Success Criteria

- Engagement rate (engagements ÷ impressions) above the internal heuristic floors: 2.0% LinkedIn, 0.7% X, 1.5% Instagram
- Net follower growth positive every week, no silent weeks (`growth_tracker.py` exits 0)
- Posting consistency: minimum 3x/week with no gaps longer than 3 days
- Content pillar balance: educational 30-40%, promotional at or under 20% (internal heuristic)
- Response time: under 2 hours for all comments and mentions
- Outbound engagement: 15+ comments on others' content per week
- Monthly reporting delivered with actionable insights (not just metrics)

---

## Scope & Limitations

**In Scope:** Social media strategy, platform selection, content pillar design, editorial calendars, community engagement, crisis response, social audits, growth tactics, performance measurement.

**Out of Scope:** Writing individual posts (use social-content), paid social campaigns (use paid-ads), influencer management, social media tool administration.

---

## Python Automation Tools

All three tools read your own data, print a verdict line (`PASS` or `FIX n issues`), quote the value behind every finding with a concrete fix, and accept `--format text|json` (`--json` is an alias). Samples live in `assets/` (`sample_*` sound, `flawed_*`, `malformed_*`).

**Engagement rate definition:** engagements ÷ reach when every row has reach, otherwise engagements ÷ impressions. The basis is printed with every rate. Thresholds are internal heuristics and are labelled as such in the output.

### 1. Social audit (`scripts/social_audit_scorer.py`)
Checks profile fields, bio text (against the platform's own bio character limit), posting frequency, engagement rate, format mix, pillar mix and engagement habits. Give a `posts` list and the counts, mixes and rate are computed from it; or give a `content` summary with `engagement_rate_basis`. Fields you leave out are listed as "not supplied" and are not scored. There is no overall grade: the output is checks passed and findings.

```bash
python3 scripts/social_audit_scorer.py assets/flawed_audit.json
python3 scripts/social_audit_scorer.py assets/sample_audit.json --format json
```

### 2. Content calendar (`scripts/content_calendar_generator.py`)
Reads a posts export (CSV or JSON: `date`, `engagements`, `impressions` and/or `reach`, optional `format`, `pillar`, `text`), ranks your weekdays, hours, formats and pillars by median engagement rate, and fills the next weeks. Pillar slots are weighted by your own rates with promotional capped at 20%; topic ideas come from your top posts; every row carries its evidence.

```bash
python3 scripts/content_calendar_generator.py assets/sample_posts.csv --weeks 4
python3 scripts/content_calendar_generator.py assets/sample_posts.csv --posts-per-week 3 --start 2026-12-07 --format json
```

### 3. Growth tracker (`scripts/growth_tracker.py`)
Reads weekly rows (`week`, `followers`, optional `posts`, `impressions`, `reach`, `engagements`) from JSON or CSV. Flags missing weeks, follower drops, engagement decline (>20% early vs recent median), cadence drops (>25%), silent weeks and impossible numbers. The projection is a labelled straight line.

```bash
python3 scripts/growth_tracker.py assets/flawed_weekly.json
python3 scripts/growth_tracker.py assets/sample_weekly.json --format json
```

### Real output

```
$ python3 scripts/growth_tracker.py assets/flawed_weekly.json
FIX 7 issues  growth tracker (linkedin): 9 weeks, 2026-09-07 to 2026-11-09
Followers 5300 → 5335 (+35, +4.4/week)
Engagement rate = engagements ÷ impressions: median 3.45% early → 1.85% recent
...
5. [engagement.decline] median 3.45% (first 4 weeks) → 1.85% (last 4 weeks): Engagement rate fell
   more than 20% (engagements ÷ impressions; internal heuristic, not a published benchmark).
   Fix: Re-run the formats from your best weeks: 2026-09-07 (3.6%), 2026-09-14 (3.5%), 2026-09-21 (3.4%); ...
```

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Clean: every supplied check passes (the calendar is still printed) |
| 1 | Findings to act on (the calendar or report is still printed) |
| 2 | Unusable input: missing or empty file, `{}`, wrong shape, non-numeric metrics, too few rows. One line on stderr starting `BLOCKED:` |
