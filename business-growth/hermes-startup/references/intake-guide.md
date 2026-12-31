# Intake Guide — Ten Questions

One question per turn. Ask it in the person's own register, not verbatim if
the wording does not fit, but do not merge or reorder questions: each one
feeds a different part of the match.

## The ten questions

| # | id | Question |
|---|----|----------|
| 1 | `outcome_urgency` | What outcome do you want most right now, and why now rather than later? What have you spent time or money on lately just because you wanted to? Be specific about what would actually change for you. |
| 2 | `first_proof` | What specific, small result would make you believe this is worth pursuing? What would it look like, and how would you know it happened? |
| 3 | `constraints` | What real time, cash and risk limits apply to you this month? What would your honest weekly availability and budget look like? |
| 4 | `assets` | What proven skills, real access or assets could you use today — things you are genuinely good at or already have? Whose work do you keep coming back to, and what do you do in your free time that makes time disappear? |
| 5 | `past_attempts` | What have you already tried toward this, what actually happened, and why did it stop? What was the hardest part? |
| 6 | `boundaries` | What legal, ethical, employer, privacy or identity boundaries must any path respect? What are you not willing to do? |
| 7 | `reachable_buyers` | Who could you realistically help or learn from first, without using private or employer data? Name the real people or groups you can already reach. |
| 8 | `work_preferences` | What kind of work are you genuinely willing to do day to day, and what do you want to avoid? What repetitive task would you happily hand to software? |
| 9 | `market_tolerance` | Are you willing to face real market response — including rejection and silence — to learn what works? How will you handle it? |
| 10 | `accountability` | How will you stay accountable for one small next step? What makes you follow through rather than drift? |

## Follow-ups for vague answers

- **"Not much time"** → "Roughly how many hours in a normal week, and is that
  a hard ceiling or a guess?"
- **"No budget"** → "Zero for tools and ads, or a small amount if a test looks
  promising?"
- **"I'm good at lots of things"** → "Which of those have other people
  actually asked you for help with, even unpaid?"
- **"I could reach anyone"** → "Name three people or one group you could
  message this week without scraping, buying a list or using work contacts."
- **"I don't mind anything"** on boundaries → read back the two most likely
  limits (calls, cold outreach, employer name, regulated topics) and ask
  which are off the table.

## Recording answers

Keep an `intake.json` shaped like `assets/sample_intake.json`:

- `answers` — all ten ids, plain text, no credentials, no employer secrets.
- `signals` — `weekly_hours`, `budget_usd`, `calls_ok`, `cold_outreach_ok`.
  Derive them from the answers, then confirm the numbers with the person.

If a question is skipped, store an empty string, say the match will be
thinner, and run the matcher anyway; it reports which directions lack support.
