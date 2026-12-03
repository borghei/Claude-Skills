#!/usr/bin/env python3
"""Resource Analyzer: find sustained load, CPU spikes, memory leaks and disk-fill trends in
time-series CPU/memory/disk samples.

Needs at least 3 samples of one metric. Input: JSON array or JSON Lines of snapshots with a timestamp (ISO 8601 or epoch seconds/ms) and
cpu / memory / disk as a number or {"percent": n} (aliases: cpu_percent, memory_percent, disk_percent,
...). Memory may be memory_mb (+ memory_total_mb for percent). Values outside 0-100 percent are
skipped and counted. Samples without a parseable timestamp are trended per sample, not per hour.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import math
import sys
from datetime import datetime, timezone

from perf_common import InputError, fail, load_records, next_actions, num, pick, verdict_line

TS_KEYS = ("timestamp", "ts", "time", "date")


def parse_ts(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v / 1000.0 if v > 1e12 else float(v)
    if isinstance(v, str):
        try:
            dt = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    return None


def regress(xs, ys):
    n = len(xs)
    sx, sy = sum(xs), sum(ys)
    sxy = sum(x * y for x, y in zip(xs, ys))
    sx2 = sum(x * x for x in xs)
    d = n * sx2 - sx * sx
    if n < 2 or d == 0:
        return 0.0, 0.0
    slope = (n * sxy - sx * sy) / d
    icpt = (sy - slope * sx) / n
    ss_tot = sum((y - sy / n) ** 2 for y in ys)
    ss_res = sum((y - (slope * x + icpt)) ** 2 for x, y in zip(xs, ys))
    return slope, (1 - ss_res / ss_tot) if ss_tot else 0.0


def get_series(records, name, pct_keys, used_keys=(), total_keys=()):
    """Return (samples, notes). sample = (index, timestamp_or_None, value). unit is 'percent' or 'MB'."""
    samples, notes, unit = [], [], "percent"
    for i, r in enumerate(records):
        v = pick(r, pct_keys)
        if isinstance(v, dict):
            v = pick(v, ("percent", "usage", "used_pct", "total"))
        val = num(v)
        if val is None and used_keys:
            used = num(pick(r, used_keys))
            tot = num(pick(r, total_keys)) if total_keys else None
            if used is not None and tot and tot > 0:
                val = used / tot * 100.0
            elif used is not None:
                val, unit = used, "MB"
        if val is None:
            continue
        if unit == "percent" and not 0 <= val <= 100:
            notes.append(f"{name}: sample {i + 1} value {val:g} is outside 0-100 percent, skipped")
            continue
        samples.append((i, parse_ts(pick(r, TS_KEYS)), val))
    return samples, notes, unit


def axis(samples):
    """Return (xs, unit_label, per_hour). Hours when every timestamp parses and increases."""
    ts = [t for _, t, _ in samples]
    if all(t is not None for t in ts) and ts[-1] > ts[0]:
        return [(t - ts[0]) / 3600.0 for t in ts], "hour", True
    return [float(i) for i in range(len(samples))], "sample", False


def when(sample):
    _, t, _ = sample
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if t is not None else f"sample {sample[0] + 1}"


def analyze(records, args):
    findings, notes, sections = [], [], {}
    for key, pk, uk, tk, thr in (
        ("cpu", ("cpu_percent", "cpu_usage", "cpu", "cpu_pct"), (), (), args.cpu_threshold),
        ("memory", ("memory_percent", "memory_usage", "memory", "mem_pct", "mem_percent"),
         ("memory_mb", "mem_mb", "rss_mb"), ("memory_total_mb", "total_memory_mb"), args.memory_threshold),
        ("disk", ("disk_percent", "disk_usage", "disk", "disk_pct"),
         ("disk_used_gb", "disk_used_mb"), ("disk_total_gb", "disk_total_mb"), args.disk_threshold),
    ):
        samples, nn, unit = get_series(records, key, pk, uk, tk)
        notes += nn
        if not samples:
            continue
        vals = [v for _, _, v in samples]
        n, mean = len(vals), sum(vals) / len(vals)
        xs, ulabel, per_hour = axis(samples)
        sec = {"samples": n, "unit": unit, "mean": round(mean, 2), "min": round(min(vals), 2),
               "max": round(max(vals), 2), "trend_axis": ulabel}
        if n < 3:
            notes.append(f"{key}: only {n} sample(s); trend and spike checks need at least 3")
            sections[key] = sec
            continue
        slope, r2 = regress(xs, vals)
        sec.update(slope_per_hour=round(slope, 3) if per_hour else None, r_squared=round(r2, 3))
        rise = slope * (xs[-1] - xs[0])
        rate = f"{slope:+.2f} {'MB' if unit == 'MB' else 'points'}/{ulabel}"
        sym = "%" if unit == "percent" else " MB"

        if unit == "percent" and key in ("cpu", "memory"):
            hi = [s for s in samples if s[2] > thr]
            pctv = 100.0 * len(hi) / n
            if pctv > 50:
                findings.append({
                    "type": f"sustained_high_{key}", "severity": "critical" if pctv > 80 else "warning",
                    "subject": key,
                    "evidence": f"{key} above {thr:g}% in {len(hi)} of {n} samples ({pctv:.0f}%), "
                                f"peak {max(vals):.1f}% at {when(max(samples, key=lambda s: s[2]))}",
                    "rule": f"more than 50% of samples above {thr:g}% (--{key}-threshold, heuristic default)",
                    "fix": ("Profile the process at peak (py-spy top, node --cpu-prof or perf top) and fix the top "
                            "function; if the load is legitimate, add capacity."
                            if key == "cpu" else
                            "Take two heap snapshots 30 minutes apart (node --heapsnapshot-signal, tracemalloc, "
                            "pprof heap) and diff them; raise the limit only if the diff is clean."),
                })
        if key == "cpu":
            var = sum((v - mean) ** 2 for v in vals) / n
            sd = math.sqrt(var)
            if sd > 0:
                lim = mean + 2 * sd
                spikes = [s for s in samples if s[2] > lim]
                if spikes:
                    top = max(spikes, key=lambda s: s[2])
                    findings.append({
                        "type": "cpu_spikes", "severity": "warning", "subject": "cpu",
                        "evidence": f"{len(spikes)} spike(s) above {lim:.1f}%; highest {top[2]:.1f}% at {when(top)} "
                                    f"(mean {mean:.1f}%)",
                        "rule": "value above mean + 2 standard deviations",
                        "fix": f"Look at what ran at {when(top)}: cron jobs, deploys, batch imports, GC. "
                               "Correlate with request logs and move or throttle the job.",
                    })
        if key in ("cpu", "memory") and ulabel and n >= 5:
            window = max(1, n // 5)
            wavg = [sum(vals[i:i + window]) / len(vals[i:i + window]) for i in range(0, n, window)]
            mono = all(wavg[i] <= wavg[i + 1] for i in range(len(wavg) - 1))
            sec["monotonic_increase"] = mono
            grow = rise > 0.10 * mean and r2 > 0.5
            if key == "memory" and grow:
                leak = mono and r2 > 0.7
                findings.append({
                    "type": "probable_memory_leak" if leak else "memory_trend_increasing",
                    "severity": "critical" if leak else "warning", "subject": "memory",
                    "evidence": f"memory {vals[0]:g}{sym} -> {vals[-1]:g}{sym} ({rate}, R2={r2:.2f}"
                                f"{', never decreasing across 5 windows' if mono else ''})",
                    "rule": "fitted rise over the period > 10% of the mean with R2 > 0.5 "
                            "(leak: also R2 > 0.7 and non-decreasing window averages); heuristic",
                    "fix": "Diff two heap snapshots (Node: --heapsnapshot-signal=SIGUSR2; Python: tracemalloc "
                           "snapshot compare; Go: go tool pprof -base heap1 heap2) and fix the type that grows. "
                           "Restart on a schedule only as a stopgap.",
                })
            if key == "cpu" and grow:
                findings.append({
                    "type": "cpu_trend_increasing", "severity": "warning", "subject": "cpu",
                    "evidence": f"cpu {vals[0]:g}% -> {vals[-1]:g}% ({rate}, R2={r2:.2f})",
                    "rule": "fitted rise over the period > 10% of the mean with R2 > 0.5; heuristic",
                    "fix": "Compare request volume over the same window; if flat, profile the process now "
                           "and against an older build.",
                })
        if key == "disk" and unit == "percent":
            cur = vals[-1]
            if cur > thr:
                findings.append({
                    "type": "disk_pressure", "severity": "critical" if cur > 95 else "warning", "subject": "disk",
                    "evidence": f"disk at {cur:.1f}% in the latest sample ({when(samples[-1])})",
                    "rule": f"latest value above {thr:g}% (--disk-threshold, heuristic default)",
                    "fix": "Find the biggest consumers with `du -xh / 2>/dev/null | sort -h | tail -20`, then "
                           "rotate or delete logs and temp files.",
                })
            if slope > 0 and r2 > 0.5 and per_hour:
                days = (100 - cur) / slope / 24
                sec["estimated_days_to_full"] = round(days, 1)
                if days < 7:
                    findings.append({
                        "type": "disk_capacity_warning", "severity": "critical" if days < 2 else "warning",
                        "subject": "disk",
                        "evidence": f"disk {vals[0]:g}% -> {cur:g}% ({slope:+.3f} points/hour, R2={r2:.2f}); "
                                    f"linear fit reaches 100% in {days:.1f} days",
                        "rule": "linear projection to 100% in under 7 days (R2 > 0.5); heuristic",
                        "fix": "Add log rotation (logrotate) or expand the volume before then; "
                               "find the growing directory with `du -xh --max-depth=2 /var | sort -h | tail`.",
                    })
        sections[key] = sec
    return findings, notes, sections


def render_text(rep):
    r = rep["read"]
    out = [f"Read {r['snapshots']} snapshots ({', '.join(f'{k} {v}' for k, v in r['series'].items()) or 'no usable series'})"]
    out += [f"  note: {n}" for n in r["notes"]]
    for k, s in rep["series"].items():
        out.append(f"  {k}: mean {s['mean']:g}, min {s['min']:g}, max {s['max']:g} ({s['unit']})")
    for f in rep["findings"]:
        out += ["", f"[{f['severity'].upper()}] {f['type']}: {f['subject']}",
                f"  Found: {f['evidence']}", f"  Rule:  {f['rule']}", f"  Fix:   {f['fix']}"]
    if rep["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    out += ["", rep["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Find sustained load, CPU spikes, memory leaks and disk-fill "
                                            "trends in CPU/memory/disk samples.",
                                epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", default="-", help="JSON array or JSON Lines file, or '-' for stdin")
    p.add_argument("--input", dest="input_opt", help="same as the positional input")
    p.add_argument("--cpu-threshold", type=float, default=80, help="CPU percent (default 80)")
    p.add_argument("--memory-threshold", type=float, default=85, help="memory percent (default 85)")
    p.add_argument("--disk-threshold", type=float, default=90, help="disk percent (default 90)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    try:
        records, non_obj = load_records(args.input_opt or args.input)
        findings, notes, sections = analyze(records, args)
        if not sections:
            raise InputError("no snapshot has a numeric cpu, memory or disk value")
        if max(x["samples"] for x in sections.values()) < 3:
            raise InputError("fewer than 3 usable samples; need a time series, not a single reading")
    except InputError as e:
        return fail(str(e))
    if non_obj:
        notes.append(f"{non_obj} entr{'y is' if non_obj == 1 else 'ies are'} not objects, skipped")
    rep = {
        "verdict": verdict_line(findings),
        "read": {"snapshots": len(records) + non_obj, "series": {k: s["samples"] for k, s in sections.items()},
                 "notes": notes},
        "series": sections, "findings": findings, "next_actions": next_actions(findings),
    }
    print(json.dumps(rep, indent=2) if fmt == "json" else render_text(rep))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
