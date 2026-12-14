# Metric Owner Map and Reconciliation Ladder

Reference for `data-analytics/source-cited-metrics`. Load it when a metric is not in the
SKILL.md summary table, when two systems disagree and the ladder needs detail, or when a metric
definition has to be written down for a team.

## 1. Who owns which question

A metric has one owner for one question. The same word can have two owners for two different
questions; name the question before naming the owner.

| Question the user is asking | Owner system kind | Typical tools | What the other tools show |
|---|---|---|---|
| What did we bill this month? | billing | Stripe, Chargebee, Paddle | Accounting shows revenue after recognition; a sheet shows last week's export |
| What revenue do we recognise? | accounting | QuickBooks, Xero, NetSuite | Billing shows cash collected or invoiced; margin calculations mix in COGS |
| What did customers commit to? | CRM | HubSpot, Salesforce | Billing shows only what has been paid or invoiced |
| What did we spend on ads? | the ad platform report | Google Ads, Meta Ads, LinkedIn Ads | The invoice includes taxes and fees; the dashboard may sample |
| How many people visited? | analytics | GA4, Plausible | The product database counts signed-in accounts |
| How many accounts signed up? | product database | Postgres / MySQL | Analytics overcounts unverified or duplicate signups |
| How many accounts pay? | billing | Stripe | The CRM counts deals marked Closed Won before payment |
| How many support tickets? | helpdesk | Zendesk, Intercom | The CRM copy is stale and excludes reopened tickets |

Two rules follow from the table:

1. A dashboard or spreadsheet is a view, never an owner. Cite the system it copies from, and put
   the `source_kind` of that system in the claim.
2. If the question crosses two owners ("revenue recognised" vs "revenue collected"), ask which one
   the reader needs. Both numbers are correct for their own question; quoting one against the
   other's definition is where reports go wrong.

## 2. Required citation fields

Every claim object in `claims.json` carries:

| Field | What it is | Example |
|---|---|---|
| `metric` | The metric name as the reader knows it | `MRR` |
| `value` | The number returned by the source | `48200` |
| `unit` | Currency or count | `USD` |
| `period_start`, `period_end` | The exact dates covered (ISO) | `2026-11-01`, `2026-11-30` |
| `source_system` | The system queried | `Stripe` |
| `source_kind` | One of `billing`, `accounting`, `crm`, `ads`, `analytics`, `app_database`, `helpdesk` (or `spreadsheet`/`dashboard` when that is all you have) | `billing` |
| `retrieved_at` | ISO UTC timestamp of the pull | `2026-12-14T09:12:00Z` |
| `query` | The filter or formula, short but exact | `active subscriptions as of 2026-11-30` |
| `derived` / `basis` | `true` and the list of basis metric names for a rate or ratio | `["Activated users", "Signups"]` |

Optional: `definition_id` (a short name for the written definition), `owner` (the team that owns
the definition), `notes`.

## 3. Definition checklist for common metrics

Write this sentence for the metric before quoting it; the exclusions matter more than the
formula.

- **MRR / ARR.** Monthly recurring revenue: active subscriptions, monthly plans at their billed
  price (state whether discounts apply), annual plans divided by 12 or divided by 365 times 30.
  Exclude trials, one-off services, usage overages unless the plan is a subscription. State the
  currency and whether it is at list price or net of discounts.
- **Revenue.** Collected (cash received) or recognised (earned under accrual), gross of refunds
  or net, excluding tax or including it. The answer is one of the four; write which.
- **Net revenue.** Revenue minus refunds, chargebacks, and taxes collected. State whether
  discounts are applied before or after the subtraction.
- **Signups.** Accounts created, users created, or accounts verified. Always state the exclusion:
  `is_test`, internal accounts, duplicates by email, and the time zone of the creation timestamp.
- **Churn.** Accounts cancelled in the period divided by those active at the start; state whether
  a downgrade counts, whether cancellations pending at period end count, and which "start"
  population is the denominator.
- **Activation.** Define the event and the window: for example, an account that connects a data
  source within 7 days of creation. A rate is derived; list both basis metrics.
- **Ad spend.** Platform-reported spend for the period, excluding or including taxes and fees;
  compare to the invoice only when the invoice is the question.

## 4. The reconciliation ladder, with examples

Walk in order. Stop at the first rung that fully explains the gap. Each rung is a candidate
bridge item; if the item is real, it needs the report or query that proves its amount.

1. **Definition mismatch.** Billing reports invoiced MRR of 48,200; accounting recognises 51,200
   because an annual plan is recognised in a different schedule. The bridge item is the timing
   difference in annual-plan recognition, with the deferred-revenue schedule as evidence.
2. **Period mismatch.** One side is a calendar month in UTC, the other a fiscal month ending a
   day earlier. Do not bridge this: re-pull both sides over the same start and end dates. The
   tool flags `PERIOD_MISMATCH` and no bridge item can fix it.
3. **Scope mismatch.** One side includes test accounts, the other excludes them; or one side
   counts accounts with a failed payment as active. Both sides must be filtered by the same rule
   before any residual is meaningful.
4. **Timing cut-off.** A payment settled on the 1st is in the accounting month, not the billing
   month; a refunded payment is included in billing revenue and subtracted in accounting. Bridge
   with the settlement report and the refund report.
5. **Genuine gap.** After 1 to 4, a residual above tolerance is real. Report it as an open item:
   the two numbers, the bridge, and the residual. Name the team that owns the definition (finance
   for revenue, growth for signups) and the question they need to answer. Do not average.

## 5. Reading the tool output

`citation_audit.py` findings, by rule:

| Rule | Severity | Meaning |
|---|---|---|
| `MISSING_CITATION_FIELD` | high | A required field is empty; the claim cannot be cited as it stands |
| `PRIMARY_SOURCE_REQUIRED` | high | The source is a sheet, dashboard or warehouse for a metric with a system owner |
| `CONFLICTING_VALUES` | high | Same metric and period from two sources differ above tolerance |
| `PERIOD_MISMATCH` | high | Same metric quoted over different periods; re-pull before comparing |
| `DERIVED_WITHOUT_BASIS` | high | A derived claim lists no basis metric names |
| `STALE_RETRIEVAL` | medium | Retrieved more than `--max-age-days` (default 30) before `--as-of` |
| `PERIOD_OPEN` | medium | `period_end` is after `--as-of`; the period has not closed |
| `UNGROUNDED_BASIS` | medium | A basis metric name does not appear as a claim in the file |
| `VALUE_NOT_NUMBER`, `BAD_DATE`, `BAD_RETRIEVED_AT`, `PERIOD_INVERTED`, `FUTURE_RETRIEVAL` | high | Malformed or impossible fields |

`reconcile_bridge.py` findings: `RESIDUAL_UNEXPLAINED` (high), `BRIDGE_ITEM_NO_EVIDENCE` (high),
`BRIDGE_ITEM_UNLABELLED` (medium), `PERIOD_MISMATCH` (high).

Exit codes for both tools: `0` clean, `1` findings to act on, `2` unusable input (a `BLOCKED:`
line on stderr).

## 6. Extending the owner map

The keyword table in `citation_audit.py` (`FAMILY_KEYWORDS`) is a heuristic. When a metric name
does not map to a family, add its keyword to the right family in your own copy, or add a family
for an organisation-specific system. Do not add an exception for one report: fix the source or
the definition, then re-run the audit.
