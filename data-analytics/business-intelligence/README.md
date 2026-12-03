# Business Intelligence

Score KPIs against targets, validate metric definitions, lay out a new dashboard, and review an
existing one. Four command-line tools, Python standard library only. Full guide: [SKILL.md](SKILL.md).

```bash
python3 scripts/kpi_tracker.py --definitions assets/flawed_kpis.json --data assets/sales.csv
python3 scripts/metric_validator.py --definitions assets/flawed_metrics.json --strict
python3 scripts/dashboard_spec_generator.py --definitions assets/sample_dashboard_kpis.json
python3 scripts/dashboard_reviewer.py assets/flawed_dashboard_review.json
```

Every tool takes `--help`. Exit 0 clean, 1 findings, 2 unusable input. Nothing is fetched from a BI platform; you supply the files.
