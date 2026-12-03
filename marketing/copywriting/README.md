# Copywriting

Audit page copy, CTAs and headlines, and mine customer reviews for the words to write them with.
Python standard library only; nothing leaves your machine. Full guide: [SKILL.md](SKILL.md).

From this folder, on the bundled samples:

```bash
python3 scripts/page_copy_auditor.py assets/flawed_page.html
python3 scripts/cta_optimizer.py --file assets/flawed_ctas.txt --product "payout matching"
python3 scripts/headline_scorer.py --file assets/flawed_headlines.txt
python3 scripts/review_miner.py assets/sample_reviews.csv --brand ledgerline
python3 scripts/review_miner.py assets/flawed_reviews.csv      # thin data: exit 1
```

Swap a sample for your own file in the same shape. Every tool takes `--format json` and `--help`.
Exit 0 clean, 1 findings, 2 unusable input.
