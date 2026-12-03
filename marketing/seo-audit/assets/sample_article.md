---
title: "How to Reconcile Stripe Payouts: A 3-Step Month-End Guide"
author: "Dana Reyes"
date: 2026-10-02
description: "Reconcile Stripe payouts against your bank feed in three steps: export the payout report, split fees and refunds, then match each deposit to the ledger."
---

# How to reconcile Stripe payouts at month-end

If you reconcile Stripe payouts by hand, you already know the problem. One bank deposit hides dozens of charges, fees, refunds and disputes. The deposit never matches a single invoice, so the ledger drifts and close slips by days.

This guide shows the three-step routine our finance team uses. In our experience about 4% of payout lines need a manual look, which matches what the [Stripe payout reconciliation guide](https://stripe.com/docs/reports/payout-reconciliation) describes for itemised reports. It takes about an hour for a business with a few thousand charges a month.

![Stripe payout report export screen](/img/payout-report-export.png)

## Step 1: Export the payout reconciliation report

In the Stripe dashboard, open Reports and choose the payout reconciliation report for the month. Download the itemised CSV, not the summary. The itemised file lists every balance transaction that rolled into each payout, with its payout ID.

Keep the file next to your bank statement for the same dates. You will match on the payout ID and the arrival date.

## Step 2: Split fees, refunds and disputes

Group the rows by reporting category. Charges go to revenue, fees go to a payment processing expense account, and refunds reduce revenue. Disputes and their fees deserve their own account, because they reverse later and you will want to see them.

Sum each group per payout. The total of the groups must equal the net amount Stripe deposited. If it does not, look for currency conversions or a reserve held back on the account.

## Step 3: Match each deposit to the ledger

Post one journal entry per payout: debit the bank for the net deposit, debit fees, credit revenue for gross charges and adjust for refunds. Then tick off the bank line.

Anything left unmatched at the end is usually a payout that arrived after the month closed. Note it as in transit and carry it to next month.

## What to automate first

Start with the fee split, because it is the same every month and easy to script. Our [month-end close checklist](/guides/month-end-close-checklist) lists the next steps, and the [Stripe documentation on payout reconciliation](https://stripe.com/docs/reports/payout-reconciliation) explains each report column.

Once the routine is steady, the whole close of Stripe activity fits in a single morning, and the numbers your auditor sees will match the bank to the cent.
