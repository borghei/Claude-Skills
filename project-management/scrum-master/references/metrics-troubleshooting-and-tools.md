# Key Metrics, Troubleshooting, Success Criteria & Tool Reference

Read this when setting team targets, diagnosing a sprint-analytics problem, checking whether coaching met its bar, or looking up the exact flags for any of the four Python tools.

## Key Metrics & Targets

| Metric | Target | Measurement |
|--------|--------|-------------|
| Health Score | >80/100 | Sprint-level, 6 dimensions |
| Velocity Predictability (CV) | <20% | Rolling 6-sprint window |
| Commitment Reliability | >85% | Sprint goals achieved / attempted |
| Scope Stability | <15% change | Mid-sprint scope changes |
| Blocker Resolution | <3 days avg | Time from raised to resolved |
| Action Item Completion | >70% | Retro items done by next retro |
| Ceremony Engagement | >90% | Attendance + participation quality |
| Psychological Safety | >4.0/5.0 | Monthly pulse survey |

## Troubleshooting

| Symptom | Likely Cause | Resolution |
|---------|-------------|------------|
| Velocity drops for 2+ sprints without team change | Hidden scope creep, unclear definition of done, or tech debt accumulation | Run `sprint_health_scorer.py` to check scope stability score; tighten DoD and refinement process |
| CV exceeds 30% despite stable team | Inconsistent story sizing, mid-sprint scope injection, or unplanned absences | Analyze anomalies via `velocity_analyzer.py`; introduce reference stories for estimation calibration |
| Action item completion rate below 50% | Too many action items per retro, no owners assigned, or unrealistic scope | Cap new items at 2-3 per retro based on `retrospective_analyzer.py` historical completion data |
| Health score below 60 but team feels productive | Dimension weights may not match team context, or ceremony data is incomplete | Review dimension weights in HEALTH_DIMENSIONS config; ensure ceremony attendance data is populated |
| Monte Carlo forecast has wide confidence intervals | Insufficient historical data or high velocity volatility | Accumulate 6+ sprints of data; address root causes of volatility before relying on forecasts |
| Sprint capacity calculator overestimates | Focus factor set too high or ceremony overhead not calibrated | Adjust focus factor from 0.85 to 0.80; verify ceremony durations match actual team practices |
| Retrospective themes keep recurring across sprints | Systemic issues not addressed at root cause, or action items too superficial | Use `retrospective_analyzer.py` persistent issue detection; escalate recurring themes to management |

## Success Criteria

- Sprint health score consistently above 80/100 across 6-dimension assessment
- Velocity coefficient of variation (CV) maintained below 20% over rolling 6-sprint window
- Sprint commitment reliability exceeds 85% (completed vs. planned points)
- Action item completion rate from retrospectives exceeds 70% by next retro
- Blocker average resolution time under 3 working days
- Team maturity advances at least one Tuckman stage within 3-6 months of coaching
- Psychological safety score on Edmondson scale exceeds 4.0/5.0

## Tool Reference

All four tools exit `0` (no findings), `1` (findings; each quotes the input, names the threshold and gives a fix) or `2` (unusable input, one-line message). Every tool takes `--format text|json` (`--json` is an alias). Thresholds are internal heuristics unless a source is named.

### velocity_analyzer.py

Trend, volatility, outliers, delivered-vs-planned and a seeded Monte Carlo forecast. A forecast key such as `85%` is the total reached or beaten in 85% of runs, so higher confidence gives a lower total. Prints a paste-ready next-sprint commitment.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| `data_file` | positional | (required) | JSON with `sprints[]` (`sprint_number`, `planned_points`, `completed_points` required) |
| `--format` | choice | `text` | `text` or `json` |
| `--sprints-ahead` | int | `6` | Sprints in the total forecast |
| `--seed` | int | `42` | Monte Carlo seed, so output is repeatable |

### sprint_health_scorer.py

Six weighted dimensions (heuristic weights and thresholds). A dimension without data is reported as not scored and left out of the overall score; if under 50% of the weight has data the result is "insufficient data". One finding per dimension below 70.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| `data_file` | positional | (required) | JSON with `sprints[]`, optionally `stories`, `blockers` (with `resolution_days`), `ceremonies`, `added_points`/`removed_points` |
| `--format` | choice | `text` | `text` or `json` |

### retrospective_analyzer.py

Action-item follow-through (items from the latest retro are not yet due), overdue items, missing owners or dates, and problems that recur in `to_improve`. No maturity score: it could not tell a good team from a bad one.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| `data_file` | positional | (required) | JSON with `retrospectives[]`; `team_info.size` enables attendance |
| `--format` | choice | `text` | `text` or `json` |
| `--as-of` | date | latest retro date | `YYYY-MM-DD` reference date for overdue items |

### sprint_capacity_calculator.py

Net hours from days, PTO, allocation and ceremony time; story points only when `historical_velocity` and `historical_net_hours` are both given.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| `data_file` | positional | (optional) | JSON with `sprint_length_days` and `team_members[]` (all four numeric fields required) |
| `--format` | choice | `text` | `text` or `json` |
| `--demo` | flag | off | Built-in roster, output labelled DEMO DATA |
