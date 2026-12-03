# SEO Optimization Example

A real run of `scripts/seo_optimizer.py` on `assets/flawed_page.html` (output copied verbatim).

```bash
python3 scripts/seo_optimizer.py assets/flawed_page.html "reconcile stripe payouts"
```

```
FIX 6 issues
Read assets/flawed_page.html (html): 65 body words, 2 headings (2 H1), 1 images, 1 links (0 internal)
Title: 'Stripe payouts' (14 chars)
Meta description: 'Payout help.' (12 chars)
Keyword 'reconcile stripe payouts': 1 uses, 4.62% density, first 100 words: no, H1: yes

Findings
1. [medium] meta-description (line 6)
   Quote: <META NAME="Description" CONTENT="Payout help.">
   Why:   12 characters; under 70 it rarely says enough to earn the click (heuristic); does not contain the keyword 'reconcile stripe payouts'
   Fix:   Replace with (148 chars): <meta name="description" content="Reconcile Stripe payouts: Finance teams lose days at month-end when Stripe deposits do not match invoices. Anything left over is usually in transit.">
2. [medium] title (line 5)
   Quote: Stripe payouts
   Why:   14 characters; under 30 wastes the most-read line (heuristic); does not contain the keyword 'reconcile stripe payouts'
   Fix:   Replace with (50 chars): <title>Reconcile Stripe payouts: Our reconciliation guide</title>
3. [medium] h1-duplicate (line 11)
   Quote: Our reconciliation guide
   Why:   2 H1 headings; keep one
   Fix:   Demote to H2: <h2>Our reconciliation guide</h2>
4. [medium] keyword-late
   Quote: "Finance teams lose days at month-end when Stripe deposits do not match invoices One deposit..."
   Why:   the keyword is not in the first 100 words
   Fix:   Put 'reconcile stripe payouts' in the first sentence of the opening paragraph
5. [medium] thin-content
   Quote: 65 words
   Why:   under 300 words of body text (heuristic for articles)
   Fix:   Add about 235 words: answer the next question a reader of 'Reconcile Stripe payouts' would ask
6. [medium] image-alt-missing (line 13)
   Quote: <img src="/img/payout-matching-dashboard.png">
   Why:   image has no alt text
   Fix:   <img alt="Payout matching dashboard" src="/img/payout-matching-dashboard.png">  (check the alt describes the image)

Paste-ready meta
  <title>Reconcile Stripe payouts: Our reconciliation guide</title>
  <meta name="description" content="Reconcile Stripe payouts: Finance teams lose days at month-end when Stripe deposits do not match invoices. Anything left over is usually in transit.">

Next actions
1. meta-description: Replace with (148 chars): <meta name="description" content="Reconcile Stripe payouts: Finance teams lose days at month-end when Stripe depos
2. title: Replace with (50 chars): <title>Reconcile Stripe payouts: Our reconciliation guide</title>
3. h1-duplicate: Demote to H2: <h2>Our reconciliation guide</h2>
```

Apply the paste-ready block, demote the second H1, add the alt text and about 235 words, then re-run until the verdict is `PASS`. The same run with `--format json` returns the findings, the read summary and `artifact.paste` for scripting.
