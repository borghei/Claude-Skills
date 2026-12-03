#!/usr/bin/env python3
"""Benchmark Reporter: compare baseline and current benchmark results and flag regressions.

Input: JSON object {"baseline": [...], "current": [...]} (aliases: before/after/results). Each entry
needs a name and mean_ms; optional p95_ms, ops_per_sec, memory_mb, iterations. Entries without a
name or a numeric mean_ms are skipped and counted, never scored as 0.

Exit codes: 0 no regression, 1 at least one regression, 2 unusable input.
"""

import argparse
import json
import sys

from perf_common import InputError, fail, next_actions, num, parse_json, pick, read_text, verdict_line

# metric key, aliases, label, lower_is_better
METRICS = [
    ("mean_ms", ("mean_ms", "avg_ms", "mean"), "mean latency", True),
    ("p95_ms", ("p95_ms", "p95"), "p95 latency", True),
    ("ops_per_sec", ("ops_per_sec", "ops_s", "throughput"), "throughput", False),
    ("memory_mb", ("memory_mb", "mem_mb"), "memory", True),
]


def normalize(entries, label, skips):
    out = {}
    if not isinstance(entries, list):
        raise InputError(f"'{label}' must be an array of benchmark objects")
    for e in entries:
        if not isinstance(e, dict):
            skips.append(f"{label}: entry is not an object")
            continue
        name = pick(e, ("name", "benchmark", "test"))
        mean = num(pick(e, METRICS[0][1]))
        if not isinstance(name, str) or not name.strip():
            skips.append(f"{label}: entry without a name")
            continue
        if mean is None:
            skips.append(f"{label}: '{name}' has no numeric mean_ms")
            continue
        if name in out:
            skips.append(f"{label}: duplicate '{name}' ignored (first kept)")
            continue
        rec = {"name": name, "iterations": num(pick(e, ("iterations", "runs", "n")))}
        for key, aliases, _, _ in METRICS:
            rec[key] = num(pick(e, aliases))
        out[name] = rec
    return out


def pct(base, cur):
    return None if not base else (cur - base) / base * 100.0


def compare(base_map, cur_map, reg, imp):
    rows, findings = [], []
    for name in sorted(set(base_map) | set(cur_map)):
        b, c = base_map.get(name), cur_map.get(name)
        if b and c:
            row = {"name": name, "status": "compared", "metrics": {}}
            worst = "stable"
            for key, _, label, lower in METRICS:
                bv, cv = b[key], c[key]
                if bv is None or cv is None:
                    continue
                d = pct(bv, cv)
                if d is None:
                    row["metrics"][key] = {"baseline": bv, "current": cv, "delta_pct": None,
                                           "class": "unscored (baseline is 0)"}
                    continue
                worse = d if lower else -d
                cls = "regression" if worse > reg else "improvement" if worse < -imp else "stable"
                row["metrics"][key] = {"baseline": bv, "current": cv, "delta_pct": round(d, 2), "class": cls}
                if cls == "regression":
                    worst = "regression"
                    unit = {"mean_ms": "ms", "p95_ms": "ms", "ops_per_sec": " ops/s", "memory_mb": " MB"}[key]
                    findings.append({
                        "type": "regression", "severity": "critical" if worse > reg * 4 else "warning",
                        "subject": f"{name} {label}",
                        "evidence": f"{name}: {label} {bv:g}{unit} -> {cv:g}{unit} ({d:+.1f}%)",
                        "rule": f"{label} worse by more than {reg:g}% (--regression-threshold, heuristic default)",
                        "fix": f"Find the commit that caused it: run `git bisect` between the baseline and "
                               f"current revisions with this benchmark as the test, then profile '{name}' "
                               "at the culprit commit.",
                    })
                elif cls == "improvement" and worst != "regression":
                    worst = "improvement"
            row["class"] = worst
            rows.append(row)
        elif c:
            rows.append({"name": name, "status": "new", "class": "new", "current_mean_ms": c["mean_ms"]})
        else:
            rows.append({"name": name, "status": "removed", "class": "removed", "baseline_mean_ms": b["mean_ms"]})
    return rows, findings


def render_text(rep):
    r = rep["read"]
    out = [f"Read baseline {r['baseline_entries']} entries, current {r['current_entries']} entries; "
           f"{r['compared']} compared, {r['new']} new, {r['removed']} removed"]
    for s in r["skipped"]:
        out.append(f"  skipped: {s}")
    out.append("")
    for row in rep["rows"]:
        if row["status"] != "compared":
            v = row.get("current_mean_ms", row.get("baseline_mean_ms"))
            out.append(f"  [{row['class'].upper():11}] {row['name']} (mean {v:g}ms; no counterpart to compare)")
            continue
        m = row["metrics"].get("mean_ms")
        d = f"{m['delta_pct']:+.1f}%" if m and m["delta_pct"] is not None else "n/a"
        out.append(f"  [{row['class'].upper():11}] {row['name']}: mean {m['baseline']:g}ms -> {m['current']:g}ms ({d})")
    for f in rep["findings"]:
        out += ["", f"[{f['severity'].upper()}] {f['subject']}",
                f"  Found: {f['evidence']}", f"  Rule:  {f['rule']}", f"  Fix:   {f['fix']}"]
    if rep["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    out += ["", rep["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Compare baseline vs current benchmark results and flag regressions.",
                                epilog="Exit codes: 0 no regression, 1 regression, 2 unusable input.")
    p.add_argument("input", nargs="?", default="-", help='JSON file with "baseline" and "current", or "-" for stdin')
    p.add_argument("--input", dest="input_opt", help="same as the positional input")
    p.add_argument("--regression-threshold", type=float, default=5.0, help="%% worse to flag (default 5)")
    p.add_argument("--improvement-threshold", type=float, default=5.0, help="%% better to call an improvement (default 5)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    try:
        data = parse_json(read_text(args.input_opt or args.input))
        if not isinstance(data, dict):
            raise InputError('expected an object with "baseline" and "current" arrays')
        braw = pick(data, ("baseline", "before"))
        craw = pick(data, ("current", "after", "results"))
        if braw is None:
            raise InputError("missing 'baseline' (or 'before') array")
        if craw is None:
            raise InputError("missing 'current' (or 'after') array")
        skips = []
        bmap = normalize(braw, "baseline", skips)
        cmap = normalize(craw, "current", skips)
        if not bmap or not cmap:
            raise InputError("baseline and current each need at least one entry with a name and numeric mean_ms")
        if not set(bmap) & set(cmap):
            raise InputError("no benchmark name appears in both baseline and current; nothing to compare")
    except InputError as e:
        return fail(str(e))
    rows, findings = compare(bmap, cmap, args.regression_threshold, args.improvement_threshold)
    if not any(m.get("delta_pct") is not None for r in rows if r["status"] == "compared"
               for m in r["metrics"].values()):
        return fail("no scorable benchmark: every compared metric has a zero baseline, "
                    "so no percentage change can be computed; re-run the baseline with real timings")
    rep = {
        "verdict": verdict_line(findings),
        "read": {"baseline_entries": len(bmap), "current_entries": len(cmap),
                 "compared": sum(r["status"] == "compared" for r in rows),
                 "new": sum(r["status"] == "new" for r in rows),
                 "removed": sum(r["status"] == "removed" for r in rows), "skipped": skips},
        "rows": rows, "findings": findings, "next_actions": next_actions(findings),
    }
    print(json.dumps(rep, indent=2) if fmt == "json" else render_text(rep))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
