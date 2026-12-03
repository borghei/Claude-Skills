#!/usr/bin/env python3
"""Brand Health Dashboard - check brand tracking survey results for trouble.

Reads a JSON file of survey metrics (current wave, optional previous wave,
optional targets) and reports what was read, what is missing, which results
are impossible, which fell, and which miss their target. There is no composite
index or letter grade: external benchmarks differ by category, so the tool only
compares your numbers with your own previous wave and your own targets.

Input shape:
    {"current": {"unaided_awareness": 42, "nps": 45, ...},
     "previous": {...},                 # optional
     "targets": {"nps": 50, ...}}       # optional

Usage:
    python brand_health_dashboard.py survey.json [--format text|json]
    python brand_health_dashboard.py --demo

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

DIMENSIONS = {
    "awareness": ["unaided_awareness", "aided_awareness", "top_of_mind"],
    "perception": ["nps", "brand_sentiment", "attribute_association"],
    "consideration": ["purchase_intent", "preference_vs_competitors", "recommendation_likelihood"],
    "loyalty": ["repeat_purchase_rate", "share_of_wallet", "advocacy_rate"],
}
# Heuristic: a wave-over-wave fall of at least this many points is worth a look.
# Survey margin of error is typically 3-5 points at n=400-1000; this is an
# internal rule of thumb, not an external benchmark.
DECLINE_POINTS = 5
ALL_METRICS = [m for ms in DIMENSIONS.values() for m in ms]


class InputError(Exception):
    pass


def metric_range(name):
    return (-100, 100) if name == "nps" else (0, 100)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise InputError(f"invalid JSON in {path}: {e}")
    except OSError as e:
        raise InputError(f"cannot read {path}: {e}")


def read_wave(data, key, required):
    wave = data.get(key)
    if wave is None:
        if required:
            raise InputError(f'missing "{key}" object of metric values')
        return {}
    if not isinstance(wave, dict):
        raise InputError(f'"{key}" must be an object of metric: number')
    out = {}
    for k, v in wave.items():
        if k not in ALL_METRICS:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise InputError(f'{key}.{k} = {v!r} is not a number')
        lo, hi = metric_range(k)
        if not lo <= v <= hi:
            raise InputError(f"{key}.{k} = {v} is outside {lo}..{hi}")
        out[k] = v
    return out


def analyze(data):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object")
    cur = read_wave(data, "current", True)
    prev = read_wave(data, "previous", False)
    targets = read_wave(data, "targets", False)
    if not cur:
        raise InputError("current has none of the known metrics: " + ", ".join(ALL_METRICS))
    unknown = sorted(k for k in data["current"] if k not in ALL_METRICS)

    findings = []
    # 1. dimension coverage (the SKILL checkpoint needs awareness, perception, consideration)
    for dim in ("awareness", "perception", "consideration"):
        if not any(m in cur for m in DIMENSIONS[dim]):
            findings.append({
                "rule": "coverage", "quote": f"no {dim} metric in current",
                "threshold": f"at least one of {', '.join(DIMENSIONS[dim])}",
                "fix": f"Add {DIMENSIONS[dim][0]} to the next tracking wave and to this file."})
    # 2. impossible combinations
    if "aided_awareness" in cur and "unaided_awareness" in cur and cur["aided_awareness"] < cur["unaided_awareness"]:
        findings.append({
            "rule": "consistency",
            "quote": f"aided_awareness {cur['aided_awareness']} < unaided_awareness {cur['unaided_awareness']}",
            "threshold": "aided awareness includes everyone who recalls the brand unaided",
            "fix": "Recheck question order and coding: set aided_awareness to at least "
                   f"{cur['unaided_awareness']} or correct unaided_awareness."})
    if "top_of_mind" in cur and "unaided_awareness" in cur and cur["top_of_mind"] > cur["unaided_awareness"]:
        findings.append({
            "rule": "consistency",
            "quote": f"top_of_mind {cur['top_of_mind']} > unaided_awareness {cur['unaided_awareness']}",
            "threshold": "top-of-mind (first mention) is a subset of unaided awareness",
            "fix": f"Cap top_of_mind at {cur['unaided_awareness']} or recode the unaided question."})
    # 3. declines and 4. missed targets
    rows = []
    for dim, ms in DIMENSIONS.items():
        for m in ms:
            if m not in cur:
                continue
            row = {"dimension": dim, "metric": m, "value": cur[m],
                   "previous": prev.get(m), "change": None, "target": targets.get(m)}
            if m in prev:
                row["change"] = round(cur[m] - prev[m], 1)
                if row["change"] <= -DECLINE_POINTS:
                    findings.append({
                        "rule": "decline", "quote": f"{m}: {prev[m]} -> {cur[m]} ({row['change']})",
                        "threshold": f"fall of {DECLINE_POINTS}+ points (internal heuristic, about the survey margin of error)",
                        "fix": f"Confirm the {m} fall with the wave's sample size, then split it by segment "
                               "to find which audience moved."})
            if m in targets and cur[m] < targets[m]:
                findings.append({
                    "rule": "below_target", "quote": f"{m}: {cur[m]} vs target {targets[m]}",
                    "threshold": f"target set in input ({targets[m]})",
                    "fix": f"Close the {round(targets[m] - cur[m], 1)}-point gap on {m}: name one owner and one "
                           "campaign or product change aimed at it before the next wave."})
            rows.append(row)
    return {
        "read": {"metrics_read": len(cur), "metrics_possible": len(ALL_METRICS),
                 "previous_wave": bool(prev), "targets": len(targets),
                 "missing": [m for m in ALL_METRICS if m not in cur], "ignored_unknown_keys": unknown},
        "metrics": rows, "findings": findings,
    }


def next_actions(findings):
    order = {"consistency": 0, "coverage": 1, "decline": 2, "below_target": 3}
    acts = []
    for f in sorted(findings, key=lambda f: order[f["rule"]]):
        if f["fix"] not in acts:
            acts.append(f["fix"])
    return acts[:3]


def render_text(res):
    r = res["read"]
    lines = ["BRAND HEALTH CHECK",
             f"Read {r['metrics_read']} of {r['metrics_possible']} metrics; previous wave: "
             f"{'yes' if r['previous_wave'] else 'no (no trend possible)'}; targets: {r['targets']}"]
    if r["missing"]:
        lines.append("Not provided: " + ", ".join(r["missing"]))
    lines.append("")
    for row in res["metrics"]:
        ch = "" if row["change"] is None else f" ({row['change']:+g})"
        tg = "" if row["target"] is None else f" target {row['target']}"
        lines.append(f"  {row['dimension']:<14}{row['metric']:<28}{row['value']:>6g}{ch}{tg}")
    lines.append("")
    for i, f in enumerate(res["findings"], 1):
        lines += [f"{i}. [{f['rule']}] {f['quote']}", f"   rule: {f['threshold']}", f"   fix:  {f['fix']}"]
    acts = next_actions(res["findings"])
    if acts:
        lines.append("")
        lines.append("Next actions:")
        lines += [f"  {i}. {a}" for i, a in enumerate(acts, 1)]
    n = len(res["findings"])
    lines.append("")
    lines.append(f"FIX {n} issue{'s' if n != 1 else ''}" if n else "PASS: no findings")
    return "\n".join(lines)


def demo():
    return {"current": {"unaided_awareness": 42, "aided_awareness": 68, "top_of_mind": 18, "nps": 45,
                        "brand_sentiment": 78, "purchase_intent": 55, "recommendation_likelihood": 61},
            "previous": {"unaided_awareness": 38, "aided_awareness": 65, "top_of_mind": 15, "nps": 38,
                         "brand_sentiment": 74, "purchase_intent": 52, "recommendation_likelihood": 57},
            "targets": {"nps": 40}}


def main(argv=None):
    p = argparse.ArgumentParser(description="Check brand tracking survey metrics for gaps, impossible values, declines and missed targets.")
    p.add_argument("input", nargs="?", help="JSON file with current/previous/targets metric objects")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA (labelled)")
    a = p.parse_args(argv)
    fmt = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.demo:
            data = demo()
        elif path:
            data = load(path)
        else:
            raise InputError("no input file given (pass a JSON file or --demo)")
        res = analyze(data)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    code = 1 if res["findings"] else 0
    res["verdict"] = f"FIX {len(res['findings'])} issues" if code else "PASS"
    res["next_actions"] = next_actions(res["findings"])
    if a.demo:
        res["demo"] = True
    if fmt == "json":
        print(json.dumps(res, indent=2))
    else:
        if a.demo:
            print("DEMO DATA (not your brand)")
        print(render_text(res))
    return code


if __name__ == "__main__":
    sys.exit(main())
