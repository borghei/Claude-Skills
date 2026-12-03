---
name: observability-designer
description: >
  Generate SLI/SLO frameworks with error budgets and burn-rate alerts, audit alert rules for
  noise, duplicates, coverage gaps and missing runbooks, and generate Grafana dashboard JSON.
  Use when instrumenting a production service, tuning or reviewing an alerts.json, defining
  SLOs and error budgets, building a dashboard, or reducing alert fatigue.
license: MIT + Commons Clause
metadata:
  version: 1.2.0
  author: borghei
  category: engineering
  domain: observability
  tier: POWERFUL
  updated: 2026-11-08
  tags:
    - observability
    - slo
    - alerting
    - dashboards
    - monitoring
---
# Observability Designer

Design production-ready observability strategies that combine the three pillars (metrics, logs, traces) with SLI/SLO frameworks, golden-signals monitoring, multi-window burn-rate alerting, and alert-noise optimization.

## Core Capabilities

- **SLI/SLO frameworks** — select SLIs from the golden signals, map them to Prometheus expressions, set SLO targets by criticality tier, and compute error budgets.
- **Burn-rate alerting** — multi-window burn-rate rules with severity routing, hysteresis, suppression, and grouping to keep alert noise below 10%.
- **Dashboard design** — Grafana specs following the Overview > Service > Component > Instance hierarchy, role-based views (SRE/Dev/Exec/Ops).
- **Structured logging & tracing** — JSON log format with correlation IDs, log-level discipline, and head/tail/adaptive trace sampling strategies.
- **Runbooks & validation** — runbook template per critical alert; coverage validation that every T1 service has metrics, logs, traces, and a runbook.
- **Cost optimization** — metric/log/trace retention tiers and cardinality management.

## When to Use

- Instrumenting a new or existing production service.
- Defining SLOs and error budgets for a service tier.
- Tuning alert rules or reducing alert fatigue / alert storms.
- Designing Grafana dashboards or role-based views.
- Choosing a trace sampling strategy or structured log schema.

## Clarify First

Before designing the observability strategy, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Service type & criticality tier:** api / pipeline / storage / ML and T1–T3 (sets SLO targets, error-budget math, and `slo_designer` flags).
- **User-facing vs internal:** determines which golden signals become SLIs and how alert severity is routed.
- **Primary pain: alert noise vs coverage gaps:** decides whether to optimize existing alerts or design new burn-rate rules.
- **Dashboard audience:** SRE / Dev / Exec / Ops sets the role-based panel layout and hierarchy.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Tools Overview

All three read your file (or flags), write nothing unless you pass `--output`/`--report`/`--doc-output`, and support `--format text|json`.

| Tool | Purpose | Command |
|------|---------|---------|
| `slo_designer.py` | SLIs, SLOs, error budgets and multi-window burn-rate alert conditions from a service definition | `python3 scripts/slo_designer.py assets/sample_service_api.json` |
| `alert_optimizer.py` | Audit alert rules: noisy alerts, duplicates, missing golden signals, missing runbooks, fatigue | `python3 scripts/alert_optimizer.py assets/sample_alerts.json` |
| `dashboard_generator.py` | Dashboard spec (or Grafana JSON with `--grafana`) with golden signals and role views (`--role sre\|developer\|executive\|ops`) | `python3 scripts/dashboard_generator.py assets/sample_service_api.json` |

Service definition (SLO designer and dashboard generator) requires `name`, `type` (api, web, database, queue, batch, ml), `criticality` (critical, high, medium, low); the SLO designer also requires `user_facing` (true/false). Missing fields are rejected, never defaulted. Alert rules file: `{"alerts": [{"alert", "expr", "for", "labels", "annotations", "historical_data"}]}`; an optional `services` list enables per-service coverage checks. Without flags: `--service-type api --criticality high --user-facing true --service-name checkout`.

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | `slo_designer`/`dashboard_generator`: generated. `alert_optimizer`: no findings |
| 1 | `alert_optimizer` only: findings to act on (`FIX n issues`) |
| 2 | Unusable input: missing/unreadable file, invalid JSON, no alerts, missing or invalid service fields. One-line message on stderr |

## Example

```
$ python3 scripts/alert_optimizer.py assets/sample_alerts.json
Read 10 alerts; 0 have no historical_data (fire rate not measured, not guessed)

1. [service-without-alerts] user-service
   input:     service user-service: 0 alerts
   rule:      every listed service needs alerts (threshold: >= 1 alert)
   fix:       Add an availability alert, e.g. `up{service="user-service"} == 0` for 1m
...
FIX 9 issues
```

Each finding quotes your expression, names the rule and threshold, and gives the fix. Thresholds marked "internal heuristic" are not industry standards; golden signals and burn-rate windows cite the Google SRE book (2016) and SRE Workbook (2018). Without `historical_data` an alert's firing rate is reported as not measured, not guessed. `--output optimized.json` writes a corrected rule set; added alerts are templates whose metric names and thresholds you must replace.

## Reference Documentation

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/slo-and-alerting.md](references/slo-and-alerting.md)** — the 8-step workflow, SLI/SLO quick reference, error-budget math, burn-rate alert windows, alert classification, alert-fatigue prevention, and golden signals. Read when designing SLOs or alerts.
- **[references/dashboards-logs-traces.md](references/dashboards-logs-traces.md)** — dashboard design rules, structured log format, trace sampling strategies, the runbook template, a complete worked payment-service spec, and cost optimization. Read when building dashboards, logs, traces, or runbooks.
- **[references/tools-integration-and-troubleshooting.md](references/tools-integration-and-troubleshooting.md)** — full per-script flag/output reference, the systems integration table (Prometheus/Grafana/Jaeger/PagerDuty), the troubleshooting table, and success-criteria targets. Read when running the scripts or diagnosing failures.
- **[references/slo_cookbook.md](references/slo_cookbook.md)** — a practical, in-depth cookbook for defining and operating Service Level Objectives. Read when you need detailed SLO methodology beyond the quick reference.
- **[references/alert_design_patterns.md](references/alert_design_patterns.md)** — a deep guide to effective alerting patterns and anti-patterns. Read when designing a complete alerting strategy.
- **[references/dashboard_best_practices.md](references/dashboard_best_practices.md)** — comprehensive dashboard design-for-insight best practices. Read when building a dashboard system from scratch.

## Anti-Patterns

**Mistake:** Alerting on causes (CPU, memory, a single pod) instead of symptoms.
**Why it matters:** Cause alerts page people for things users never notice and stay quiet when users are hurting.
**Instead:** Page on SLO burn rate (multi-window), and keep cause metrics on dashboards for diagnosis.

**Mistake:** SLO targets copied from another service or set at 100%.
**Why it matters:** A target with no error budget blocks every release, and an unmeasured target is ignored.
**Instead:** Start from current measured performance, agree the target with the service owner, and review it after a quarter.

**Mistake:** Shipping generated dashboards and alerts without review.
**Why it matters:** Metric names, labels and thresholds are templates; a wrong label silently matches nothing.
**Instead:** Load them in staging, confirm every panel shows data, and fire each alert once on purpose.

## Files

| File | Purpose |
|------|---------|
| `scripts/slo_designer.py`, `scripts/alert_optimizer.py`, `scripts/dashboard_generator.py` | Stdlib CLIs; see Exit Codes |
| `assets/sample_service_api.json`, `assets/sample_service_web.json` | Service definitions for the SLO designer and dashboard generator |
| `assets/sample_alerts.json`, `assets/flawed_alerts.json` | Alert rules with noise, duplicates and gaps (exit 1) |
| `assets/sound_alerts.json` | Clean alert rules (exit 0) |
| `assets/malformed_alerts.json`, `assets/malformed_service.json` | Unusable input (exit 2) |
| `assets/contract.json` | Runs checked by `scripts/skill_contract_check.py` |

The dashboard generator emits Grafana JSON with `schemaVersion` 30; current Grafana versions migrate older schema versions on import, so check the result in your Grafana before committing it.

## Scope & Limitations

**Covers:**
- SLI/SLO framework design for request-driven, pipeline, storage, and ML services.
- Multi-window burn-rate alert generation and alert noise optimization.
- Grafana-compatible dashboard specification with role-based layouts (SRE, Developer, Executive, Ops).
- Structured logging format, trace sampling strategy selection, and cost-optimization guidance.

**Does NOT cover:**
- Infrastructure provisioning or Terraform/Helm configuration for Prometheus, Grafana, or Jaeger -- see `ci-cd-pipeline-builder` for deployment pipelines.
- Incident response workflow orchestration or post-mortem facilitation -- see `runbook-generator` for runbook authoring.
- Application Performance Management (APM) agent installation or vendor-specific SDK integration.
- Security monitoring, SIEM rule design, or compliance audit logging -- see `skill-security-auditor` for security-focused analysis.
