#!/usr/bin/env python3
"""Bottleneck Detector: find slow endpoints, N+1 queries, slow spans and unstable endpoints
in request logs or traces.

Input: JSON array or JSON Lines. Each entry needs an endpoint (endpoint/path/url) and a latency
(duration_ms/latency_ms/response_time_ms); optional `queries` (template/sql) and `spans`
(name/type/duration_ms). Entries missing either required field are skipped and counted.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import math
import sys
from collections import defaultdict

from perf_common import (InputError, fail, load_records, next_actions, num, percentile,
                         pick, verdict_line)

EP_KEYS = ("endpoint", "path", "url")
DUR_KEYS = ("duration_ms", "latency_ms", "response_time_ms")


def stddev(values):
    if len(values) < 2:
        return 0.0
    m = sum(values) / len(values)
    return math.sqrt(sum((x - m) ** 2 for x in values) / (len(values) - 1))


def normalize(records):
    """Return (usable, skip_reasons). A usable entry has an endpoint and a numeric duration >= 0."""
    usable, skips = [], defaultdict(int)
    for r in records:
        ep = pick(r, EP_KEYS)
        dur = num(pick(r, DUR_KEYS))
        if not isinstance(ep, str) or not ep.strip():
            skips["no endpoint/path/url"] += 1
        elif dur is None or dur < 0:
            skips["no numeric duration_ms/latency_ms/response_time_ms"] += 1
        else:
            usable.append({"endpoint": ep.strip(), "duration": dur, "raw": r})
    return usable, dict(skips)


def slowest_span(reqs):
    stats = defaultdict(list)
    total = sum(r["duration"] for r in reqs) or 1.0
    for r in reqs:
        for s in (pick(r["raw"], ("spans", "traces")) or []):
            if not isinstance(s, dict):
                continue
            d = num(pick(s, ("duration_ms", "latency_ms")))
            if d is None:
                continue
            name = pick(s, ("name", "operation")) or "unknown"
            typ = pick(s, ("type", "service")) or "unknown"
            stats[f"{typ}:{name}"].append(d)
    if not stats:
        return None
    key, ds = max(stats.items(), key=lambda kv: sum(kv[1]))
    return key, sum(ds) / len(reqs), 100.0 * sum(ds) / total


def analyze(usable, args):
    by_ep = defaultdict(list)
    for u in usable:
        by_ep[u["endpoint"]].append(u)
    findings = []

    for ep, reqs in sorted(by_ep.items()):
        ds = [r["duration"] for r in reqs]
        p50, p95, p99 = percentile(ds, 50), percentile(ds, 95), percentile(ds, 99)
        avg = sum(ds) / len(ds)

        # Slow endpoint
        if p95 > args.latency_threshold:
            sev = "critical" if p95 > args.latency_threshold * 3 else "warning"
            sp = slowest_span(reqs)
            if sp:
                fix = (f"Optimize span {sp[0]}: it averages {sp[1]:.0f}ms per request "
                       f"({sp[2]:.0f}% of the endpoint's total time). Re-run after the change.")
            else:
                fix = (f"No spans in the log, so the slow part is unknown: add spans around DB/HTTP calls "
                       f"for {ep}, or capture a CPU profile (node --cpu-prof, py-spy record, go tool pprof).")
            findings.append({
                "type": "slow_endpoint", "severity": sev, "subject": ep,
                "evidence": f"{ep}: p95 {p95:.0f}ms, p99 {p99:.0f}ms, max {max(ds):.0f}ms over {len(ds)} requests",
                "rule": f"p95 > {args.latency_threshold:g}ms (--latency-threshold, heuristic default)",
                "fix": fix,
                "metrics": {"requests": len(reqs), "avg_ms": round(avg, 2), "p50_ms": round(p50, 2),
                            "p95_ms": round(p95, 2), "p99_ms": round(p99, 2), "max_ms": round(max(ds), 2)},
            })

        # Query volume / N+1
        counts, tpl_per_req = [], []
        have_counts = False
        for r in reqs:
            qs = pick(r["raw"], ("queries", "db_queries"))
            qs = qs if isinstance(qs, list) else []
            qc = num(r["raw"].get("query_count"))
            if qc is None and qs:
                qc = float(len(qs))
            if qc is not None:
                counts.append(qc)
                have_counts = True
            c = defaultdict(int)
            for q in qs:
                t = (q.get("template") or q.get("sql")) if isinstance(q, dict) else None
                if isinstance(t, str):
                    c[t] += 1
            tpl_per_req.append(c)
        if have_counts:
            avg_q = sum(counts) / len(counts)
            if avg_q > args.query_threshold:
                totals = defaultdict(int)
                for c in tpl_per_req:
                    for t, n in c.items():
                        totals[t] += n
                top = max(totals.items(), key=lambda kv: kv[1]) if totals else None
                per_req = top[1] / len(reqs) if top else 0
                n1 = bool(top) and per_req > 2
                sev = "critical" if avg_q > args.query_threshold * 3 else "warning"
                if n1:
                    fix = (f"Batch the repeated query ({per_req:.0f}x per request): `{top[0]}` -> "
                           f"one query with WHERE <key> IN (...) or a JOIN, or a loader that batches per request.")
                    ev = (f"{ep}: {avg_q:.1f} queries/request (max {max(counts):.0f}); "
                          f"`{top[0]}` runs {per_req:.1f}x per request")
                else:
                    fix = (f"Log the query templates for {ep} (the log has counts but no repeated template) "
                           f"and EXPLAIN ANALYZE the most frequent; add eager loading where a loop issues queries.")
                    ev = f"{ep}: {avg_q:.1f} queries/request (max {max(counts):.0f})"
                findings.append({
                    "type": "n_plus_one" if n1 else "high_query_count", "severity": sev, "subject": ep,
                    "evidence": ev,
                    "rule": f"average queries per request > {args.query_threshold} (--query-threshold, "
                            "heuristic default); N+1 when one template repeats > 2x per request",
                    "fix": fix,
                })

        # Variance
        if len(ds) >= 5 and avg > 0:
            cv = stddev(ds) / avg
            if cv > args.cv_threshold:
                findings.append({
                    "type": "high_variance", "severity": "warning", "subject": ep,
                    "evidence": f"{ep}: mean {avg:.0f}ms, stddev {stddev(ds):.0f}ms, "
                                f"range {min(ds):.0f}-{max(ds):.0f}ms (CV {cv:.2f})",
                    "rule": f"coefficient of variation > {args.cv_threshold:g} (--cv-threshold, "
                            "heuristic default), at least 5 requests",
                    "fix": f"Split {ep} by parameters and status code to find the slow subset "
                           f"(the slowest request took {max(ds):.0f}ms vs median {p50:.0f}ms); "
                           "check cold caches, lock waits and retries on those requests.",
                })

    # Slow spans across all requests
    spans = defaultdict(list)
    for u in usable:
        for s in (pick(u["raw"], ("spans", "traces")) or []):
            if not isinstance(s, dict):
                continue
            d = num(pick(s, ("duration_ms", "latency_ms")))
            if d is None:
                continue
            spans[(pick(s, ("type", "service")) or "unknown", pick(s, ("name", "operation")) or "unknown")].append(d)
    for (typ, name), ds in sorted(spans.items()):
        p95 = percentile(ds, 95)
        if p95 > args.span_threshold:
            sev = "critical" if p95 > args.span_threshold * 3 else "warning"
            findings.append({
                "type": "slow_span", "severity": sev, "subject": f"{typ}:{name}",
                "evidence": f"{typ}:{name}: p95 {p95:.0f}ms, max {max(ds):.0f}ms over {len(ds)} calls",
                "rule": f"span p95 > {args.span_threshold:g}ms (--span-threshold, heuristic default)",
                "fix": (f"EXPLAIN ANALYZE `{name}` and check for a missing index; cache it if the result is reusable."
                        if typ.lower() in ("db", "sql", "database", "query", "postgres", "mysql")
                        else f"Add a timeout to the {typ} call `{name}` and cache or parallelize it "
                             f"(p95 is {p95:.0f}ms)."),
            })
    return findings


def render_text(rep):
    r = rep["read"]
    out = [f"Read {r['entries']} entries: {r['usable']} usable across {r['endpoints']} endpoints"
           + (f"; skipped {r['skipped_total']} ({', '.join(f'{v} {k}' for k, v in r['skipped'].items())})"
              if r["skipped_total"] else "")]
    for f in rep["findings"]:
        out += ["", f"[{f['severity'].upper()}] {f['type']}: {f['subject']}",
                f"  Found: {f['evidence']}", f"  Rule:  {f['rule']}", f"  Fix:   {f['fix']}"]
    if rep["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    out += ["", rep["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Find slow endpoints, N+1 queries, slow spans and unstable "
                                            "endpoints in request logs.",
                                epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", default="-", help="JSON array or JSON Lines file, or '-' for stdin")
    p.add_argument("--input", dest="input_opt", help="same as the positional input")
    p.add_argument("--latency-threshold", type=float, default=200, help="p95 ms for slow endpoints (default 200)")
    p.add_argument("--query-threshold", type=int, default=10, help="avg queries/request (default 10)")
    p.add_argument("--span-threshold", type=float, default=100, help="p95 ms for spans (default 100)")
    p.add_argument("--cv-threshold", type=float, default=1.5, help="coefficient of variation (default 1.5)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    try:
        records, non_obj = load_records(args.input_opt or args.input)
        usable, skips = normalize(records)
        if non_obj:
            skips["entry is not an object"] = non_obj
        if not usable:
            raise InputError("no entry has both an endpoint (endpoint/path/url) and a numeric "
                             "duration (duration_ms/latency_ms/response_time_ms)")
    except InputError as e:
        return fail(str(e))
    findings = analyze(usable, args)
    rep = {
        "verdict": verdict_line(findings),
        "read": {"entries": len(records) + non_obj, "usable": len(usable),
                 "endpoints": len({u["endpoint"] for u in usable}),
                 "skipped": skips, "skipped_total": sum(skips.values())},
        "findings": findings,
        "next_actions": next_actions(findings),
    }
    print(json.dumps(rep, indent=2) if fmt == "json" else render_text(rep))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
