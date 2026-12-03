# Cold Email Playbook

Long-form reference for the `cold-email` skill. Numbers here are working heuristics unless a source and year is given next to them.

## Voice Calibration by Audience

| Audience | Length | Tone | Subject Style | What Works |
|----------|--------|------|---------------|------------|
| C-suite (CEO, CRO, CMO) | 3-4 sentences | Ultra-brief, peer-level, strategic | Short, vague, internal-looking | Big problem > relevant proof > one question |
| VP / Director | 5-7 sentences | Direct, metrics-conscious | Slightly more specific | Specific observation + clear business angle |
| Manager | 7-10 sentences | Practical, shows homework | Can be descriptive | Specific problem + practical value + easy CTA |
| Technical (Engineer, Architect) | 7-10 sentences | Precise, no fluff | Technical specificity | Exact problem > precise solution > low-friction ask |
| Founder / Solo | 5-7 sentences | Empathetic, peer-to-peer | Casual, human | Shared experience + relevant proof + conversational ask |

Rule: The higher up the org chart, the shorter your email needs to be.

## Personalization Framework

### Three Tiers of Personalization

**Tier 1: Segment-Level (Minimum)**
- Industry-specific pain points
- Company size-specific challenges
- Role-specific language and priorities

**Tier 2: Company-Level (Standard)**
- Recent company news (funding, hiring, product launch)
- Tech stack signals (what tools they use)
- Growth signals (job postings, office expansion)

**Tier 3: Individual-Level (Premium)**
- Content they have published (posts, articles, talks)
- Career moves (new role, promotion)
- Shared connections or experiences
- Specific project or initiative they are leading

### Personalization Sources

| Source | What You Find | How to Use |
|--------|--------------|-----------|
| LinkedIn profile | Role, tenure, content they share | Role-specific opener, reference their posts |
| Company blog | Priorities, culture, technology choices | Connect your solution to their stated priorities |
| Job postings | Growth areas, pain points, tech stack | "You're hiring for X, which usually means..." |
| Press/news | Funding, partnerships, launches | Trigger-based openers |
| GitHub/tech blogs | Technical decisions, stack choices | Technical relevance and credibility |
| Podcast/talks | Opinions, expertise areas | "Your point about X in [talk] resonated..." |

## Deliverability Setup

### Infrastructure Requirements

| Component | What | Why |
|-----------|------|-----|
| Dedicated sending domain | mail.yourdomain.com or outreach.yourdomain.com | Protects primary domain reputation |
| SPF record | DNS TXT record authorizing sending servers | Proves you are authorized to send |
| DKIM signing | Cryptographic signature on emails | Proves emails were not modified in transit |
| DMARC policy | DNS record specifying SPF/DKIM enforcement | Tells receiving servers how to handle failures |
| Domain warmup | 4-6 weeks of gradually increasing volume (heuristic) | Builds sender reputation with mailbox providers |

### Warmup Schedule

Heuristic ramp; no mailbox provider publishes one.

| Week | Daily Volume | Notes |
|------|-------------|-------|
| 1 | 10-20 | Send to engaged contacts only |
| 2 | 20-40 | Mix of warm and cold contacts |
| 3 | 40-70 | Begin cold outreach at low volume |
| 4 | 70-100 | Monitor bounce rates closely |
| 5-6 | 100-150 | Increase if bounce rate < 3% |
| 7+ | 150-200 max | Steady state for cold outreach |

### Deliverability Monitoring

- Bounce rate: keep under 3% per step (heuristic; `sequence_optimizer.py` flags 3% and treats 5% as hard)
- Spam complaint rate: keep under 0.10% and never reach 0.30% (Gmail Email sender guidelines, 2024)
- Verify email addresses before sending (use verification services)
- Monitor blacklists monthly (MXToolbox, Google Postmaster)
- Use mail-tester.com to check deliverability score before campaigns

### Email Format Rules

- Plain text or minimal HTML (no logos, images, or heavy formatting)
- No tracking pixels if possible (they trigger spam filters)
- Limit links to 1-2 maximum
- Avoid spam trigger words: "free," "guarantee," "act now," "limited time"
- Keep emails under 200 words
- Include a physical address (CAN-SPAM requirement)
- Include an unsubscribe mechanism

## Compliance Requirements

### CAN-SPAM (United States)

Required for all commercial email to US recipients:
- [ ] Sender identity is clear and not misleading
- [ ] Subject line is not deceptive (15 U.S.C. 7704(a)(2)); a fake Re:/Fwd: counts
- [ ] Physical postal address included (15 U.S.C. 7704(a)(5))
- [ ] Opt-out mechanism present and functional
- [ ] Opt-out requests honored within 10 business days (CAN-SPAM, 15 U.S.C. 7704(a)(4))
- [ ] Message identified as an advertisement (if applicable)

### GDPR (European Union)

Required for email to EU/EEA residents:
- [ ] Legitimate interest basis documented for B2B outreach
- [ ] Prospect data collected from lawful sources
- [ ] Privacy notice accessible
- [ ] Data processing records maintained
- [ ] Right to erasure honored promptly
- [ ] Data minimization: only collect what you need
- [ ] No consent required for B2B if legitimate interest applies, but this must be documented and defensible

### CASL (Canada)

Required for commercial electronic messages to Canadian recipients:
- [ ] Express or implied consent documented
- [ ] Sender identification clear
- [ ] Unsubscribe mechanism functional
- [ ] Implied consent valid for 2 years from last transaction or 6 months from inquiry

### Best Practice Regardless of Jurisdiction

- Always include an easy unsubscribe option
- Honor opt-outs immediately (do not wait the legal maximum)
- Do not buy email lists (poor quality, compliance risk)
- Document your legal basis for outreach
- Keep records of consent and opt-out requests

## Anti-Patterns

| Pattern | Why It Fails |
|---------|-------------|
| "I hope this email finds you well" | Instant signal that this is templated mass outreach |
| "I wanted to reach out because..." | Three words of nothing before saying anything |
| Opening with "My name is X and I work at Y" | They can see your name. Start with something useful. |
| Feature dump in email 1 | Nobody cares about features when they do not trust you yet |
| HTML templates with logos and colors | Looks like marketing, gets spam-filtered |
| Fake Re:/Fwd: subject lines | Deceptive, destroys trust |
| "Just checking in" follow-ups | Adds no value, removes credibility |
| Social proof without context | "We work with 500 companies" means nothing without relevance |
| Long-form case study in email 1 | Save it for follow-up |
| Passive CTAs ("Let me know if you're interested") | Weak. Ask a direct question or propose a specific step. |
| Multiple CTAs in one email | Creates decision paralysis. One ask per email. |
| Sending from your primary domain | Risks your entire domain reputation |

## Best Practices

1. **Send from a real person, not a company alias** — a person's name reads as 1:1 mail; a role alias reads as marketing (heuristic).

2. **Read the email aloud before sending** — If you hear yourself droning, cut. If it sounds like a brochure, rewrite.

3. **Time your sends** — test send windows on your own list; mid-week mornings in the prospect's timezone are a common starting point (heuristic, not a measured benchmark).

4. **Verify emails before campaigns** — high bounce rates damage domain reputation (heuristic threshold: 3% per step). Verify every address.

5. **Track reply rate, not open rate** — Apple Mail Privacy Protection (iOS 15, September 2021) pre-loads tracking pixels, so opens over-count. Reply rate is the metric that matters.

6. **Build sequences, not individual emails** — Most replies come from follow-ups, not the first email. Plan the full sequence before writing.

7. **Document your playbook** — Every winning email, subject line, and angle should be documented for the team. Build institutional knowledge.

8. **Respect opt-outs immediately** — Not just legally required, but professionally essential. Process within 24 hours.

9. **Rotate sending domains** — Use 2-3 sending domains to distribute volume and protect reputation.

10. **Segment relentlessly** — A generic template sent to 1,000 people will underperform a personalized email sent to 50 who match your ideal profile.

## Bulk-sender requirements (sourced)

| Requirement | Applies to | Source |
|---|---|---|
| SPF or DKIM on every message | all senders to Gmail | Gmail Email sender guidelines, 2024 |
| SPF **and** DKIM **and** DMARC (p=none minimum), aligned From | senders of ~5,000+ messages/day to Gmail | Gmail Email sender guidelines, Feb 2024; Yahoo sender requirements, Feb 2024 |
| One-click unsubscribe (`List-Unsubscribe` + `List-Unsubscribe-Post: List-Unsubscribe=One-Click`), honoured within 2 days | bulk marketing/subscribed mail to Gmail and Yahoo | Gmail and Yahoo, Feb 2024; RFC 8058 (2017) |
| User-reported spam rate below 0.10%, never 0.30% | all senders to Gmail | Gmail Email sender guidelines, 2024 |
| SPF, DKIM and DMARC (p=none minimum) | senders of 5,000+ messages/day to Outlook.com, Hotmail, Live | Microsoft Outlook.com requirements, enforced May 2025 |

Verify these against the providers' current pages before relying on them; they change.
