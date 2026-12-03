# Proof rules

What `proof_checker.py` checks, the threshold, and where the rule comes from. Rules marked internal
heuristic are working rules of this skill, not law or platform policy. Legal and platform sources change:
check the current text before relying on them. This is not legal advice.

| Rule | What it flags | Threshold | Source |
|---|---|---|---|
| `number-not-in-metrics` | A number in the draft that matches no before, after, change, percentage change, ratio, fact or period in the metrics file | Rounding to the precision written: "38%" matches 37.5 to 38.49; "2.8x" matches 2.75 to 2.85 | Internal heuristic |
| `result-no-baseline` | A result sentence with no "from / before / compared with / was" wording and no baseline number within one sentence either side | One sentence either side, same paragraph | Internal heuristic |
| `result-no-timeframe` | A result sentence with no period wording (over, within, Q2, 90 days, a month or year) within one sentence either side; the result's own "18 days" does not count as a timeframe | Same window | Internal heuristic |
| `superlative-no-evidence` | best, best-in-class, leading, fastest, only platform, first to, world-class, game-changing, state-of-the-art, "most + adjective" with no source in the sentence. Inside an attributed quote it is the customer's opinion and is not flagged | Evidence = a link, "according to", a named survey or study, a citation | FTC Policy Statement Regarding Advertising Substantiation (1984): a reasonable basis before making a claim. Word list: internal heuristic |
| `quote-attribution` | A quote without name, role and company | All three | Internal heuristic |
| `quote-not-in-notes` / `quote-altered` | With `--notes`: a quote that is not in the interview notes, or that differs from it (similarity 0.85 or more is "altered") | Word for word; `...` marks an omission | Internal heuristic |
| `quote-approval-missing` / `quote-not-approved` / `quote-approval-conflict` | No recorded approval, a pending or declined one, or a draft that says approved where the notes say otherwise | A recorded `approved` | Internal heuristic; endorsements must reflect the endorser's honest opinion and real experience: FTC Guides Concerning the Use of Endorsements and Testimonials in Advertising, 16 CFR Part 255 (2023 revision) |
| `table-no-baseline` / `table-no-timeframe` | A results table with numbers and no Before or Period column | Column present | Internal heuristic |
| `metric-*` | A metric the draft relies on lacks before, after, period or source | All present | Internal heuristic |
| `no-proof` | No number in the draft traces to a result in the metrics file | One | Internal heuristic |

## Limits of the check

- It reads wording, not meaning. A sentence can contain "from" and still lack a real baseline; read the
  results out loud.
- Word numbers ("three weeks", "one in four") are not read, except doubled, tripled, quadrupled, halved.
  Check them by hand.
- Numbers inside quotes are checked like any other number.
- Customer name, role and company are checked for presence, not truth. With `--notes` they are compared to
  the notes only through the quote match.
- A claim about a competitor, a ranking or a market share needs its own source. The tool only flags the
  superlative wording.

## Number reading note

A lowercase `m` or `b` suffix is read as millions or billions only after a currency sign (`$1.2m`); without one (`5m`) it is skipped, since it may mean metres or minutes. Write `1.2 million` or `$1.2m` for money.
