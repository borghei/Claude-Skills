# Paid Ads

Audience sizing, campaign metrics, ad copy checks and LinkedIn ad checks. Standard library only.

```bash
python3 scripts/audience_sizer.py assets/sample_audience.json
python3 scripts/cpc_calculator.py assets/sample_campaigns.json
python3 scripts/ad_copy_scorer.py assets/sample_ads.json
python3 scripts/linkedin_ads_checker.py assets/sample_linkedin_ads.json
python3 scripts/skill_contract_check.py --skill marketing/paid-ads   # from the repo root
```

LinkedIn limits are in `references/linkedin-ad-specs.json`; override with `--limits FILE`.
See SKILL.md for the workflows.
