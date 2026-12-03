# Newsletter

Check a newsletter issue before sending, and read the performance export after. Two command-line
tools, Python standard library only. The full guide is [SKILL.md](SKILL.md).

It does not send mail or connect to an email platform: you pass the issue file and a CSV export.
Missing data is reported as missing, never scored as zero.

## Quick start

From this folder, on the bundled samples:

```bash
python3 scripts/issue_checker.py assets/flawed_issue.html          # subject, links, CTA, unsubscribe
python3 scripts/issue_checker.py assets/sample_issue.md            # exit 0, PASS
python3 scripts/performance_analyzer.py assets/flawed_export.csv   # clicks, churn, complaints
```

Swap in your own files. Every tool takes `--format json` and `--help`. Exit 0 clean, 1 findings,
2 unusable input.
