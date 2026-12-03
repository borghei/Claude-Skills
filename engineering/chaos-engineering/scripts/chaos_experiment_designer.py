#!/usr/bin/env python3
"""
chaos_experiment_designer.py — Scaffold a chaos experiment document.

Given a target service, a fault type, and a few parameters, emits a complete
experiment template covering steady state, hypothesis, blast radius, abort
criteria, observation checklist, and the run/analyze/document loop.

Designed to make "let's do a chaos experiment" turn into a real plan in 60 seconds.

Stdlib only. Text (markdown) or JSON output. Exit 0 clean, 1 findings, 2 unusable input.

Usage:
    python3 chaos_experiment_designer.py --target payment-svc --fault dependency-timeout
    python3 chaos_experiment_designer.py --target search --fault pod-kill --duration 5m --maturity-level L2
    python3 chaos_experiment_designer.py --target api --fault network-latency --inject-value 200ms --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path


# Fault catalog with default parameters and standard observation lists
FAULT_CATALOG: dict[str, dict[str, object]] = {
    "pod-kill": {
        "description": "Kill one or more instances/pods of the target service",
        "real_world_analog": "Spot interruption, hypervisor reboot, OOM-kill",
        "default_inject_value": "1 pod",
        "hypothesis_template": "Killing {inject_value} of {target}'s pods causes < 30 seconds of degraded latency (within 2× baseline), error rate stays under 0.5%, replacement instance is healthy within 60 seconds.",
        "watch": ["per-pod error rate", "total error rate", "replica count", "in-flight request count", "autoscaler decisions"],
        "tools": ["Chaos Mesh PodChaos pod-kill", "Litmus pod-delete", "kubectl delete pod"],
        "abort_thresholds": {
            "total_error_rate_pct": 5.0,
            "p99_latency_multiplier": 3.0,
            "duration_seconds": 300,
        },
        "blast_radius_default": "1 of N pods",
        "common_bugs": [
            "in-flight requests aborted (graceful drain not honored)",
            "long startup time for replacement",
            "connection pool stuck on dead pod",
            "client retries cascade to other pods",
        ],
    },
    "network-latency": {
        "description": "Inject network latency on the target's outbound or inbound traffic",
        "real_world_analog": "Cross-region routing, congested link, vendor latency spike",
        "default_inject_value": "200ms",
        "hypothesis_template": "Adding {inject_value} of latency to {target}'s downstream calls increases end-to-end p99 by ≤ {inject_value} + 50ms. No timeouts fire. Retry rate increases by < 10%.",
        "watch": ["latency p50/p95/p99", "timeout count", "retry count", "circuit breaker state", "queue depth"],
        "tools": ["Chaos Mesh NetworkChaos delay", "Litmus pod-network-latency", "tc qdisc netem delay"],
        "abort_thresholds": {
            "timeout_rate_pct": 1.0,
            "circuit_breaker_state": "any open",
            "duration_seconds": 600,
        },
        "blast_radius_default": "All traffic from/to target during experiment",
        "common_bugs": [
            "hard-coded timeouts shorter than expected latency",
            "retry storms when timeout fires",
            "client-side queue overflow",
            "metric pollution from per-call timers",
        ],
    },
    "network-partition": {
        "description": "Block all traffic between target and a specified peer/network",
        "real_world_analog": "AZ network failure, security group misconfiguration, BGP issue",
        "default_inject_value": "full partition for 60s",
        "hypothesis_template": "When traffic between {target} and dependency is blocked, {target} serves cached data for ≤ cache TTL, then returns clear errors with retry-after. No hung connections. Health check reflects degraded state within 30s.",
        "watch": ["connection establishment rate", "connection timeout rate", "open file descriptors", "cache hit rate", "downstream call rate"],
        "tools": ["Chaos Mesh NetworkChaos partition", "Litmus pod-network-partition", "iptables / security groups"],
        "abort_thresholds": {
            "open_fd_growth_rate": "no monotonic growth",
            "unrelated_feature_error_rate_pct": 0.5,
            "duration_seconds": 300,
        },
        "blast_radius_default": "All traffic to specified peer",
        "common_bugs": [
            "sockets leaked on partition (eventual OOM)",
            "cache returns stale data without indicating staleness",
            "health check still reports healthy",
            "cascade to upstream when downstream is partitioned",
        ],
    },
    "dependency-timeout": {
        "description": "Mock the target's downstream to return slowly (above timeout)",
        "real_world_analog": "Downstream overloaded, GC pause, cross-region call",
        "default_inject_value": "2000ms response time",
        "hypothesis_template": "When {target}'s downstream returns in {inject_value}, circuit breaker trips after N requests, fallback engages, no requests hang.",
        "watch": ["downstream p95/p99 latency", "downstream timeout count", "circuit breaker state", "fallback path metrics", "thread pool utilization"],
        "tools": ["Toxiproxy latency toxic", "Mountebank with delayed responses", "Chaos Mesh NetworkChaos delay between specific services"],
        "abort_thresholds": {
            "thread_pool_saturation_pct": 90,
            "fallback_unavailable": "abort if fallback doesn't engage",
            "duration_seconds": 300,
        },
        "blast_radius_default": "All calls to mocked downstream from target",
        "common_bugs": [
            "no caller-side timeout",
            "timeout too long",
            "in-flight call count grows unboundedly",
            "thread pool saturates and degrades other work",
        ],
    },
    "dependency-error": {
        "description": "Mock the target's downstream to return errors (5xx)",
        "real_world_analog": "Downstream outage, deploy hiccup, vendor incident",
        "default_inject_value": "100% 503 responses for 5min",
        "hypothesis_template": "When {target}'s downstream returns errors at {inject_value}, fallback path engages, error rate on parent feature stays < 0.5%, alerting fires within 2 minutes.",
        "watch": ["per-dependency error rate", "fallback path utilization", "retry count", "circuit breaker state", "end-user-visible metrics on dependent features"],
        "tools": ["Toxiproxy", "Mountebank", "custom controllable proxy"],
        "abort_thresholds": {
            "user_visible_error_rate_pct": 1.0,
            "retry_storm_threshold": "retry rate > 100× normal",
            "duration_seconds": 600,
        },
        "blast_radius_default": "Only calls to mocked downstream from target",
        "common_bugs": [
            "no fallback at all",
            "fallback itself broken",
            "retries amplify load on degraded downstream",
            "circuit breaker never opens or never closes",
        ],
    },
    "cpu-saturation": {
        "description": "Saturate CPU on the target instance(s)",
        "real_world_analog": "Runaway worker, GC death-spiral, noisy neighbor",
        "default_inject_value": "100% on all cores",
        "hypothesis_template": "Saturating {target}'s CPU at {inject_value} causes latency increase but no errors. Other co-located processes are throttled (cgroup limits) but functional.",
        "watch": ["CPU per pod", "CPU per host", "latency", "error rate", "throttle metrics", "GC time"],
        "tools": ["Chaos Mesh StressChaos", "Litmus pod-cpu-hog", "stress-ng"],
        "abort_thresholds": {
            "error_rate_pct": 5.0,
            "GC_pause_ms": 5000,
            "duration_seconds": 300,
        },
        "blast_radius_default": "1 instance",
        "common_bugs": [
            "no CPU limits (one runaway eats host)",
            "thread starvation in fixed pools",
            "long GC pauses misattributed",
        ],
    },
    "memory-pressure": {
        "description": "Consume memory on the target instance(s)",
        "real_world_analog": "Memory leak, large request, batch job, cache growth",
        "default_inject_value": "90% memory used",
        "hypothesis_template": "Under {inject_value} memory pressure on {target}, kernel pages out cleanly; app continues with slight latency increase; OOM-killer doesn't fire unless cgroup limit exceeded.",
        "watch": ["memory per pod", "swap usage", "OOM events", "latency", "error rate"],
        "tools": ["Chaos Mesh StressChaos", "Litmus pod-memory-hog", "stress-ng"],
        "abort_thresholds": {
            "OOM_kill_count": 0,
            "error_rate_pct": 2.0,
            "duration_seconds": 300,
        },
        "blast_radius_default": "1 instance",
        "common_bugs": [
            "process OOM-killed instead of throttled",
            "cache doesn't evict under pressure",
            "large allocations fail mid-request",
        ],
    },
    "disk-fill": {
        "description": "Fill the target's disk to high utilization",
        "real_world_analog": "Log rotation failure, runaway cache, large uploads",
        "default_inject_value": "95% disk used",
        "hypothesis_template": "At {inject_value} disk on {target}: alert fires within 1 min; app rejects writes with 4xx; no data corruption; recovery is automatic when space is freed.",
        "watch": ["disk usage percent", "write success rate", "log write rate", "application error rate"],
        "tools": ["dd if=/dev/zero", "Chaos Mesh IOChaos"],
        "abort_thresholds": {
            "process_crash": "abort on any crash",
            "data_corruption": "abort on any detected corruption",
            "duration_seconds": 600,
        },
        "blast_radius_default": "1 instance disk volume",
        "common_bugs": [
            "app crashes on write failure",
            "logger silently drops when /var/log full",
            "alert fires only at 100%",
        ],
    },
    "traffic-spike": {
        "description": "Generate synthetic traffic at multiplied rate",
        "real_world_analog": "Viral moment, bot attack, product launch",
        "default_inject_value": "5x normal RPS for 5min",
        "hypothesis_template": "At {inject_value} for 5min against {target}: autoscaler engages within 90s, latency stays under SLO, error rate stays < 1%, cost returns to baseline within 10min after spike ends.",
        "watch": ["RPS", "autoscaler decisions", "latency", "error rate", "queue depth at every layer", "cost per request"],
        "tools": ["k6", "Locust", "Vegeta", "JMeter"],
        "abort_thresholds": {
            "real_user_error_rate_pct": 1.0,
            "cost_multiplier": 5.0,
            "duration_seconds": 600,
        },
        "blast_radius_default": "Synthetic traffic only (do not replay real user data)",
        "common_bugs": [
            "autoscaler too slow",
            "cold cache amplifies origin load",
            "rate-limiter fires on legitimate spike",
            "downstream services overload before primary autoscales",
        ],
    },
}


class Bad(Exception):
    pass


def parse_duration(s: str) -> int:
    """Parse '5m', '300s', '1h', '500ms' into seconds. Raises Bad on anything else."""
    t = str(s).strip().lower()
    try:
        if t.endswith("ms"):
            v = max(1, int(float(t[:-2]) / 1000))
        elif t.endswith("s"):
            v = int(float(t[:-1]))
        elif t.endswith("m"):
            v = int(float(t[:-1]) * 60)
        elif t.endswith("h"):
            v = int(float(t[:-1]) * 3600)
        else:
            v = int(float(t))
    except ValueError:
        raise Bad(f"cannot read duration {s!r}; use forms like 90s, 5m, 1h")
    if v <= 0:
        raise Bad(f"duration must be positive, got {s!r}")
    return v


# Internal heuristics (same as blast_radius_calculator.py): max duration per maturity level.
MAX_DURATION_SEC = {"L1": 1800, "L2": 3600, "L3": 600, "L4": 1800}


@dataclass
class Experiment:
    name: str
    target: str
    fault_type: str
    fault_description: str
    real_world_analog: str
    inject_value: str
    duration_seconds: int
    maturity_level: str
    hypothesis: str
    steady_state_template: list[str]
    watch_metrics: list[str]
    tools: list[str]
    abort_thresholds: dict[str, object]
    blast_radius: str
    common_bugs: list[str]
    pre_run_checklist: list[str] = field(default_factory=list)
    post_run_actions: list[str] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    steady_state_values: dict[str, str] = field(default_factory=dict)
    findings: list[dict[str, str]] = field(default_factory=list)


def build_experiment(args: argparse.Namespace) -> Experiment:
    fault = str(args.fault).lower()
    if fault not in FAULT_CATALOG:
        raise Bad(f"unknown fault type {fault!r}. Available: {', '.join(FAULT_CATALOG)}")
    if not str(args.target).strip():
        raise Bad("target service name is empty")

    cat = FAULT_CATALOG[fault]
    inject_value = args.inject_value or str(cat["default_inject_value"])
    duration = parse_duration(args.duration)
    hyp = str(cat["hypothesis_template"]).format(target=args.target, inject_value=inject_value)
    findings: list[dict[str, str]] = []
    user_hyp = getattr(args, "hypothesis", None)
    if user_hyp is not None:
        if not any(ch.isdigit() for ch in user_hyp):
            findings.append({
                "rule": "hypothesis must be falsifiable (contains a number)",
                "found": user_hyp,
                "fix": f"state a threshold, for example: {hyp}",
            })
        hyp = user_hyp
    cap = MAX_DURATION_SEC[args.maturity_level]
    if duration > cap:
        findings.append({
            "rule": f"{args.maturity_level} duration cap (internal heuristic)",
            "found": f"duration {args.duration} = {duration}s",
            "fix": f"use --duration {cap}s or shorter at {args.maturity_level}",
        })
    ss = getattr(args, "steady_state", None) or {}
    for k, v in ss.items():
        if not str(v).strip():
            findings.append({"rule": "steady-state value is empty", "found": f"{k}: ''",
                             "fix": f"capture the current {k} from your dashboard before the run"})
    abort_over = getattr(args, "abort", None) or {}
    abort = dict(cat["abort_thresholds"])
    abort.update(abort_over)

    name = f"chaos-{args.target}-{fault}-{datetime.now(timezone.utc).strftime('%Y%m%d')}"

    return Experiment(
        name=name,
        target=args.target,
        fault_type=fault,
        fault_description=str(cat["description"]),
        real_world_analog=str(cat["real_world_analog"]),
        inject_value=inject_value,
        duration_seconds=duration,
        maturity_level=args.maturity_level,
        hypothesis=hyp,
        steady_state_template=[
            "Quantify the current baseline before injection. Capture as a screenshot or metric snapshot.",
            "Error rate (parent feature): <value> (e.g., 0.05%)",
            "p95 latency: <value> (e.g., 180ms)",
            "p99 latency: <value> (e.g., 380ms)",
            "Request rate (relevant endpoint): <value> rps",
            "Business KPI (if any): <value>",
            "Capacity headroom: <value> (e.g., CPU 35% avg)",
        ],
        watch_metrics=list(cat["watch"]),
        tools=list(cat["tools"]),
        abort_thresholds=abort,
        blast_radius=str(cat["blast_radius_default"]),
        common_bugs=list(cat["common_bugs"]),
        pre_run_checklist=[
            "Maturity prerequisite met (L1: staging only; L2: tooling automated; L3: prod approved)",
            "Observer assigned to watch dashboards",
            "Abort mechanism tested in last 7 days",
            "Customer support / oncall informed (for prod runs)",
            "Steady-state metrics captured (screenshot)",
            "Slack thread open for the experiment",
            "Hypothesis written before injection",
            "Duration cap agreed",
        ],
        post_run_actions=[
            "Within 1 hour: scribe writes raw observations",
            "Within 1 day: hypothesis status (confirmed / partial / disproven) recorded",
            "Within 3 days: action items filed with owners and due dates",
            "Within 1 week: experiment artifact added to team's chaos catalog",
            "Schedule re-run after fixes",
        ],
        metadata={
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "designer_version": "2.0",
        },
        steady_state_values={str(k): str(v) for k, v in ss.items()},
        findings=findings,
    )


def render_markdown(exp: Experiment) -> str:
    out: list[str] = []
    out.append(f"# Chaos experiment: `{exp.name}`")
    out.append("")
    out.append(f"_Generated: {exp.metadata['generated_at']}_")
    out.append("")
    out.append("## Overview")
    out.append("")
    out.append(f"- **Target service**: `{exp.target}`")
    out.append(f"- **Fault type**: `{exp.fault_type}`")
    out.append(f"- **Inject value**: {exp.inject_value}")
    out.append(f"- **Duration**: {exp.duration_seconds} seconds ({exp.duration_seconds // 60}m {exp.duration_seconds % 60}s)")
    out.append(f"- **Maturity level**: {exp.maturity_level}")
    out.append(f"- **Description**: {exp.fault_description}")
    out.append(f"- **Real-world analog**: {exp.real_world_analog}")
    out.append("")
    out.append("## Hypothesis (falsifiable)")
    out.append("")
    out.append(f"> {exp.hypothesis}")
    out.append("")
    out.append("Check these thresholds against your own SLOs before running (catalog defaults are heuristics).")
    out.append("")
    out.append("## Steady state (capture before injection)")
    out.append("")
    if exp.steady_state_values:
        for k, v in exp.steady_state_values.items():
            out.append(f"- {k}: {v if v.strip() else 'MISSING'}")
    else:
        out.append("- NOT PROVIDED: pass steady_state in --input and re-run, or capture these before injection:")
        for line in exp.steady_state_template:
            out.append(f"  - {line}")
    out.append("")
    out.append("## Blast radius")
    out.append("")
    out.append(f"- **Default scope**: {exp.blast_radius}")
    out.append("- **Caps by maturity**:")
    out.append("  - L1 (staging): full target service in staging")
    out.append("  - L2 (staging-auto): full target service in staging, scheduled")
    out.append("  - L3 (prod-canary): 1-5% of users / one canary cell / time-boxed")
    out.append("  - L4 (continuous): bounded by error-budget consumption")
    out.append("")
    out.append("Run `scripts/blast_radius_calculator.py` for quantitative estimates.")
    out.append("")
    out.append("## Watch metrics")
    out.append("")
    for m in exp.watch_metrics:
        out.append(f"- {m}")
    out.append("")
    out.append("## Tools (pick one)")
    out.append("")
    for t in exp.tools:
        out.append(f"- {t}")
    out.append("")
    out.append("## Abort criteria")
    out.append("")
    for k, v in exp.abort_thresholds.items():
        out.append(f"- **{k}**: {v}")
    out.append("- Operator or observer can call abort at any time")
    out.append("")
    out.append("## Pre-run checklist")
    out.append("")
    for c in exp.pre_run_checklist:
        out.append(f"- [ ] {c}")
    out.append("")
    out.append("## Post-run actions")
    out.append("")
    for a in exp.post_run_actions:
        out.append(f"- {a}")
    out.append("")
    out.append("## Common bugs surfaced by this fault")
    out.append("")
    for b in exp.common_bugs:
        out.append(f"- {b}")
    out.append("")
    out.append("---")
    out.append("")
    out.append("## Run log (fill in during/after the experiment)")
    out.append("")
    out.append("### Pre-injection baseline (captured at <time>)")
    out.append("- error rate: <>")
    out.append("- p95 latency: <>")
    out.append("- p99 latency: <>")
    out.append("- request rate: <>")
    out.append("")
    out.append("### Injection")
    out.append("- Tool used: <>")
    out.append("- Command: `<>`")
    out.append("- Started: <time>")
    out.append("- Ended: <time>")
    out.append("")
    out.append("### Observations (chronological)")
    out.append("- T+0:00 — <event>")
    out.append("- T+0:30 — <event>")
    out.append("- T+1:00 — <event>")
    out.append("")
    out.append("### Result")
    out.append("- [ ] Hypothesis confirmed")
    out.append("- [ ] Hypothesis partially confirmed")
    out.append("- [ ] Hypothesis disproven")
    out.append("")
    out.append("### Surprises")
    out.append("- ")
    out.append("")
    out.append("### Action items")
    out.append("| ID | Action | Owner | Due | Priority | Ticket |")
    out.append("|----|--------|-------|-----|----------|--------|")
    out.append("| AI-1 |  |  |  | P? |  |")
    if exp.findings:
        out.append("")
        out.append("## Findings")
        out.append("")
        for f in exp.findings:
            out.append(f"- {f['rule']}: found `{f['found']}`. Fix: {f['fix']}")
        out.append("")
        out.append(f"FIX {len(exp.findings)} issue{'s' if len(exp.findings) != 1 else ''}")
    else:
        out.append("")
        out.append("PASS")
    return "\n".join(out)


def load_spec(path: str) -> dict:
    try:
        text = Path(path).read_text()
    except (OSError, UnicodeDecodeError) as e:
        raise Bad(f"cannot read {path}: {e}")
    try:
        d = json.loads(text)
    except ValueError as e:
        raise Bad(f"{path} is not valid JSON: {e}")
    if not isinstance(d, dict) or not d:
        raise Bad(f"{path} must be a non-empty JSON object (target, fault, ...)")
    for k in ("steady_state", "abort"):
        if k in d and not isinstance(d[k], dict):
            raise Bad(f"{k} must be an object")
    return d


def main() -> int:
    p = argparse.ArgumentParser(description="Scaffold and sanity-check a chaos experiment document",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--input", help="JSON spec: target, fault, inject_value, duration, maturity_level, hypothesis, steady_state{}, abort{}")
    p.add_argument("--target", help="target service name (e.g. payment-svc)")
    p.add_argument("--fault", choices=sorted(FAULT_CATALOG), help="fault type; see --list-faults")
    p.add_argument("--inject-value", help="magnitude, e.g. '200ms' or '1 pod'")
    p.add_argument("--duration", help="e.g. 5m, 300s, 1h (default 5m)")
    p.add_argument("--maturity-level", choices=["L1", "L2", "L3", "L4"], help="default L2")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the document to this file")
    p.add_argument("--list-faults", action="store_true", help="list fault types")
    try:
        args = p.parse_args()
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    if args.list_faults:
        print("Available fault types:\n")
        for k, v in FAULT_CATALOG.items():
            print(f"  {k:<22} {v['description']}")
        return 0
    try:
        spec = load_spec(args.input) if args.input else {}
        for k in ("target", "fault", "inject_value", "duration", "maturity_level"):
            if getattr(args, k, None) is None and k in spec:
                setattr(args, k, spec[k])
        args.hypothesis = spec.get("hypothesis")
        args.steady_state = spec.get("steady_state")
        args.abort = spec.get("abort")
        args.duration = args.duration or "5m"
        args.maturity_level = args.maturity_level or "L2"
        if args.maturity_level not in MAX_DURATION_SEC:
            raise Bad(f"maturity_level must be L1-L4, got {args.maturity_level!r}")
        if not args.target or not args.fault:
            raise Bad("target and fault are required (flags or --input spec)")
        exp = build_experiment(args)
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(asdict(exp), indent=2, default=str) if (args.json or args.format == "json") else render_markdown(exp)
    if args.output:
        Path(args.output).write_text(out + "\n")
        print(f"wrote {args.output}")
    else:
        print(out)
    return 1 if exp.findings else 0


if __name__ == "__main__":
    sys.exit(main())
