# Example: Flow analysis of the bundled sample

> Real output of `flow_metrics.py` on `assets/sample_issues.json` (10 made-up issues shipped with this skill, also what `--demo` uses). The data is synthetic; the numbers below are exactly what the tool prints, so you can reproduce them.

## Run it

```bash
python3 scripts/flow_metrics.py assets/sample_issues.json
```

Exit code is 1 because the run has one finding (see below). Output, first 30 lines:

```text
FIX 1 finding(s)

# Flow Metrics Report

Read 10 issues: 7 completed (7 with cycle time, 7 with lead time), 3 in flight.

_As of 2026-05-18; window 60 days._

## Findings

1. **aging-wip** (ENG-201): ENG-201 'OAuth migration' in In Progress for 17.25 days. Threshold: cycle-time p85 = 12.60 days (this team's own history). Fix: swarm on ENG-201 or split it before starting anything new; if it is blocked, say so on the card and move it out of In Progress.

## Next actions

1. swarm on ENG-201 or split it before starting anything new; if it is blocked, say so on the card and move it out of In Progress

## Summary

| Metric | Value |
|---|---:|
| Lead time (median) | 9.04 days |
| Lead time (85th percentile) | 16.74 days |
| Lead time (95th percentile) | 20.94 days |
| Cycle time (median) | 7.0 days |
| Cycle time (85th percentile) | 12.6 days |
| Cycle time (95th percentile) | 16.2 days |
| Throughput (items/week) | 0.82 |
| Completed in window | 7 |
| Current WIP | 3 |
| Aging WIP (above 85th %ile) | 1 |
```

## How to read it

1. **Cycle time is a distribution.** Median 7.0 days, p85 12.6, p95 16.2. Quote p85 for a commitment ("85% of items finish within 12.6 days"), not the average.
2. **Aging WIP is the finding.** ENG-201 has been in progress 17.25 days, beyond the team's own p85. The tool's fix: swarm on it or split it, or say it is blocked and move it out of In Progress.
3. **Sample size matters.** Seven completed items is enough for percentiles (the tool's floor is 5, a heuristic), but a real analysis needs a longer history.
4. **Throughput here is 0.82 items/week** over a 60-day window ending at the latest timestamp in the data (use `--as-of` for a live board).

## Try variations

```bash
python3 scripts/flow_metrics.py assets/sample_issues.json --type bug      # like-with-like
python3 scripts/flow_metrics.py assets/sample_issues.json --format json   # for dashboards
python3 scripts/flow_metrics.py assets/sample_issues.json --format mermaid
```

## What's next

- Pair with [../../sprint-retrospective/](../../sprint-retrospective/) to bring the aging-WIP item to the retro.
- Use [../dependency-map/](../dependency-map/) if blocked items trace to another team.
