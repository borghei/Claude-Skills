#!/usr/bin/env python3
"""Cohort Analyzer - retention tables and decay checks by cohort.

Input: cohorts, each with a size and the number of users still active in each period
(period 0 = start). Compares cohorts at the SAME period, flags worsening cohorts,
retention that rises (reactivation or bad data) and cohorts too short to judge.

Usage:
    python3 cohort_analyzer.py cohorts.json
    python3 cohort_analyzer.py cohorts.json --format json
    python3 cohort_analyzer.py --demo

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import sys

# Internal heuristics, not external benchmarks.
WORSE_REL = 0.15   # a cohort retains >15% (relative) less than the oldest cohort at the same period
MIN_PERIODS = 3    # need period 0 plus at least 2 more to talk about a curve


class InputError(Exception):
    pass


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load(data):
    cohorts = data if isinstance(data, list) else (data.get("cohorts") if isinstance(data, dict) else None)
    if not isinstance(cohorts, list) or not cohorts:
        raise InputError("expected a non-empty list of cohorts (or {\"cohorts\": [...]})")
    out = []
    for i, c in enumerate(cohorts, 1):
        if not isinstance(c, dict):
            raise InputError(f"cohort #{i} is not an object")
        name = c.get("name") or c.get("cohort")
        if not name:
            raise InputError(f"cohort #{i} has no 'name'")
        ret = c.get("retention", c.get("active_users"))
        if not isinstance(ret, list) or not ret or not all(_num(v) and v >= 0 for v in ret):
            raise InputError(f"cohort '{name}': 'retention' must be a list of non-negative numbers")
        size = c.get("initial_users", c.get("users", ret[0]))
        if not _num(size) or size <= 0:
            raise InputError(f"cohort '{name}': initial_users must be a positive number")
        out.append({"name": str(name), "size": float(size), "active": [float(v) for v in ret]})
    return out


def analyze(cohorts):
    findings, rows = [], []
    for c in cohorts:
        rates = [a / c["size"] * 100 for a in c["active"]]
        rows.append({"cohort": c["name"], "initial_users": c["size"], "active": c["active"],
                     "retention_pct": [round(r, 1) for r in rates]})
        for i, a in enumerate(c["active"]):
            if a > c["size"]:
                findings.append({"cohort": c["name"], "rule": "active users exceed cohort size",
                                 "evidence": f"{c['name']}: period {i} has {a:,.0f} active of {c['size']:,.0f} ({rates[i]:.0f}%)",
                                 "threshold": "retention cannot exceed 100% of the cohort",
                                 "fix": f"Check the definition of '{c['name']}' initial_users; set it to the period-0 count or fix the period {i} count."})
                break
        for i in range(1, len(c["active"])):
            if c["active"][i] > c["active"][i - 1] * 1.0 and c["active"][i] <= c["size"]:
                findings.append({"cohort": c["name"], "rule": "retention rises between periods",
                                 "evidence": f"{c['name']}: period {i-1} {c['active'][i-1]:,.0f} -> period {i} {c['active'][i]:,.0f}",
                                 "threshold": "active users normally do not grow inside a cohort (unless reactivation is counted)",
                                 "fix": "Confirm whether this is reactivation. If you count only users active in the period, switch to 'ever active since' or document the definition."})
                break
        if len(c["active"]) < MIN_PERIODS:
            findings.append({"cohort": c["name"], "rule": "too few periods",
                             "evidence": f"{c['name']}: {len(c['active'])} period(s) of data",
                             "threshold": f"need >= {MIN_PERIODS} periods to read a curve (internal heuristic)",
                             "fix": f"Exclude '{c['name']}' from comparisons until it has {MIN_PERIODS} periods."})
    # compare at the same period against the first (oldest) cohort
    base = rows[0]
    for r in rows[1:]:
        k = min(len(base["retention_pct"]), len(r["retention_pct"])) - 1
        if k < 1:
            continue
        b, v = base["retention_pct"][k], r["retention_pct"][k]
        if b > 0 and v < b * (1 - WORSE_REL):
            findings.append({"cohort": r["cohort"], "rule": "retention worse than oldest cohort",
                             "evidence": f"{r['cohort']}: {v:.1f}% at period {k} vs {b:.1f}% for {base['cohort']}",
                             "threshold": f"more than {WORSE_REL:.0%} lower (relative) at the same period (internal heuristic)",
                             "fix": f"Diff what changed for {r['cohort']} (channel mix, onboarding, pricing) against {base['cohort']}; fix the earliest drop at period 1 first."})
    # per-period averages over cohorts that reached that period
    maxp = max(len(r["retention_pct"]) for r in rows)
    periods = []
    for i in range(maxp):
        vals = [r["retention_pct"][i] for r in rows if len(r["retention_pct"]) > i]
        periods.append({"period": i, "cohorts": len(vals), "avg_pct": round(sum(vals) / len(vals), 1),
                        "min_pct": min(vals), "max_pct": max(vals)})
    return {"cohorts": rows, "periods": periods, "findings": findings,
            "summary": {"cohorts_read": len(rows), "max_periods": maxp}}


def render(a, demo):
    out = []
    if demo:
        out.append("DEMO DATA (not your numbers)")
    verdict = "PASS: retention curves hold up" if not a["findings"] else f"FIX {len(a['findings'])} issue(s)"
    out.append(verdict)
    out.append(f"Read {a['summary']['cohorts_read']} cohorts, up to {a['summary']['max_periods']} periods")
    out.append("")
    n = min(a["summary"]["max_periods"], 8)
    out.append(f"{'Cohort':<12}{'Users':>8}" + "".join(f"{'P'+str(i):>8}" for i in range(n)))
    for r in a["cohorts"]:
        out.append(f"{r['cohort']:<12}{r['initial_users']:>8,.0f}" + "".join(f"{v:>7.1f}%" for v in r["retention_pct"][:n]))
    if a["findings"]:
        out.append("\nFindings")
        for i, f in enumerate(a["findings"], 1):
            out.append(f"{i}. [{f['rule']}] {f['evidence']}\n   Rule: {f['threshold']}\n   Fix: {f['fix']}")
    out.append("\n" + verdict)
    return "\n".join(out)


def demo_data():
    return {"cohorts": [
        {"name": "Jan W1", "initial_users": 1000, "retention": [1000, 450, 350, 280, 250]},
        {"name": "Jan W2", "initial_users": 1100, "retention": [1100, 528, 418, 352, 308]},
        {"name": "Feb W1", "initial_users": 1200, "retention": [1200, 540, 400, 300, 240]},
    ]}


def main():
    p = argparse.ArgumentParser(description="Retention by cohort with same-period comparison")
    p.add_argument("input", nargs="?", help="JSON file: {\"cohorts\": [{name, initial_users, retention: [..]}]}")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on labelled demo data")
    a = p.parse_args()
    fmt = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.demo:
            data = demo_data()
        elif path:
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except (IsADirectoryError, PermissionError):
                raise InputError(f"cannot read {path}: not a readable file")
            except FileNotFoundError:
                raise InputError(f"file not found: {path}")
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise InputError(f"{path} is not valid JSON ({e})")
        else:
            p.print_usage(sys.stderr)
            raise InputError("no input: pass a JSON file or --demo")
        res = analyze(load(data))
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)
    res["demo"] = a.demo
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issues"
    print(json.dumps(res, indent=2) if fmt == "json" else render(res, a.demo))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
