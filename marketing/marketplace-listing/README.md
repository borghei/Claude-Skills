# Marketplace Listing

Check an Amazon, Etsy or Shopify product listing against field limits, keyword coverage, wasted
keywords, risky claims and title formula, then get a paste-ready revised title and keyword field.
One command-line tool, Python standard library only. Full guide: [SKILL.md](SKILL.md).

It does not fetch listings, rankings or search volumes. You supply the listing JSON and your target
keywords. Limits live in `references/platform-limits.json`; confirm them against the current
marketplace guidelines and override with `--limits`.

## Quick start

```bash
python3 scripts/listing_optimizer.py assets/flawed_listing.json          # Amazon, exit 1
python3 scripts/listing_optimizer.py assets/flawed_etsy_listing.json     # Etsy, exit 1
python3 scripts/listing_optimizer.py assets/sample_shopify_listing.json  # Shopify, PASS
python3 scripts/listing_optimizer.py assets/flawed_listing.json --format json
```

Exit codes: `0` clean, `1` findings, `2` unusable input (one line on stderr).
