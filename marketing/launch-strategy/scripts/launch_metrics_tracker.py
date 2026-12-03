#!/usr/bin/env python3
"""Launch Metrics Tracker - compare actual launch metrics with YOUR targets.

There are no built-in targets: a good target depends on your baseline traffic,
list size and category, so the tool refuses to invent one. Every metric needs a
target (in the file, or in a --targets file) and an actual. Metrics missing
either are listed as skipped, never scored as zero.

Input JSON (phase -> metric -> value). A metric is either a full object or, with
--targets, just the actual number:
    {"launch_day": {"signups": {"target": 400, "actual": 310, "unit": "signups"},
                    "product_hunt_rank": {"target": 5, "actual": 9, "direction": "lower"}}}
direction is "higher" (default) or "lower" (smaller is better, e.g. rank).

Status bands are an internal heuristic: exceeded > +10% past target, met = at or past
target, at_risk = up to 20% short, missed = more than 20% short.

Usage:
    python3 launch_metrics_tracker.py metrics.json [--targets targets.json] [--format text|json]

Exit codes: 0 every scored metric met its target, 1 at least one at_risk or missed, 2 unusable input.
"""

import argparse
import json
import sys

LEVERS = {  # keyword in metric name -> concrete next step (heuristic playbook)
    "waitlist": "Add a share-to-move-up referral link to the waitlist confirmation page and email the list once more this week.",
    "signup": "Check the landing page above the fold: the headline must say what it is in one sentence and the CTA must name the action (for example 'Start free trial'); then retarget launch-day visitors.",
    "visitor": "Send the Segment 2 email to the broader list and re-share the launch post in the communities where it got comments.",
    "rank": "Reply to every open comment on the listing and post the live link in the channels already engaged; do not ask for votes.",
    "mention": "Email the 10 people who engaged most on launch day and ask for a quote or a post.",
    "activation": "Look at the first-session drop-off in product analytics and shorten the path to the first successful action; email non-activated signups with that single step.",
    "press": "Send the launch metrics and one customer quote to five named reporters who cover the category.",
    "seo": "Publish the comparison and use-case pages targeting the launch keywords and submit them in Search Console.",
    "referral": "Add an invite prompt after first success and a referral incentive in the welcome email.",
    "growth": "Ask the list owner for one more send to the least-engaged segment with a new subject line.",
    "engagement": "Post a behind-the-scenes clip and ask one specific question in it.",
}


class Unusable(Exception):
    pass


def num(v):
    return None if isinstance(v, bool) or not isinstance(v, (int, float)) else float(v)


def fmt(x):
    return f"{x:g}"


def analyze(data, targets=None):
    if not isinstance(data, dict) or not data:
        raise Unusable("metrics must be a non-empty JSON object of phase -> metric -> value")
    if targets is not None and not isinstance(targets, dict):
        raise Unusable("--targets must be a JSON object of phase -> metric -> target")
    phases, skipped, findings = {}, [], []
    read = 0
    for phase, metrics in data.items():
        if not isinstance(metrics, dict):
            raise Unusable(f"phase {phase!r} must map metric names to values")
        rows = []
        for name, spec in metrics.items():
            read += 1
            if isinstance(spec, dict):
                actual, target = spec.get("actual"), spec.get("target")
                direction, unit = spec.get("direction", "higher"), spec.get("unit", "")
            else:
                actual, target, direction, unit = spec, None, "higher", ""
            t_src = (targets or {}).get(phase, {}).get(name)
            if isinstance(t_src, dict):
                target = t_src.get("target", target)
                direction = t_src.get("direction", direction)
                unit = t_src.get("unit", unit)
            elif t_src is not None:
                target = t_src
            if direction not in ("higher", "lower", "higher_better", "lower_better"):
                raise Unusable(f"{phase}.{name}: direction {direction!r} must be 'higher' or 'lower'")
            lower = direction.startswith("lower")
            a, t = num(actual), num(target)
            if a is None or t is None:
                why = ("no target" if t is None else "no actual") if (a is None) != (t is None) else "no target and no actual"
                if actual is not None and a is None:
                    why = f"actual {actual!r} is not a number"
                if target is not None and t is None:
                    why = f"target {target!r} is not a number"
                skipped.append({"phase": phase, "metric": name, "reason": why})
                continue
            if lower:
                gap, pct = t - a, ((t - a) / t * 100 if t else (0.0 if a == 0 else -100.0))
            else:
                gap, pct = a - t, ((a - t) / t * 100 if t else (0.0 if a == 0 else 100.0))
            met = gap >= 0
            status = "exceeded" if pct > 10 else ("met" if met else ("at_risk" if pct >= -20 else "missed"))
            row = {"phase": phase, "metric": name, "target": t, "actual": a, "unit": unit,
                   "direction": "lower" if lower else "higher", "variance_pct": round(pct, 1), "status": status}
            rows.append(row)
            if status in ("at_risk", "missed"):
                lever = next((v for k, v in LEVERS.items() if k in name.lower()), None)
                need = (f"Reduce {name} from {fmt(a)} to {fmt(t)}{unit and ' ' + unit}" if lower
                        else f"Close a gap of {fmt(t - a)}{unit and ' ' + unit} ({fmt(a)} vs target {fmt(t)})")
                row["fix"] = need + (f". {lever}" if lever else ". Find which channel under-delivered in your attribution report and move effort there.")
                findings.append(row)
        phases[phase] = rows
    scored = [r for rows in phases.values() for r in rows]
    if not scored:
        detail = "; ".join(f"{s['phase']}.{s['metric']}: {s['reason']}" for s in skipped[:5])
        raise Unusable(f"no metric has both a target and an actual ({detail}). Supply targets in the file or with --targets")
    met = sum(r["status"] in ("met", "exceeded") for r in scored)
    findings.sort(key=lambda r: r["variance_pct"])
    return {
        "verdict": "ON TARGET" if not findings else "OFF TARGET",
        "read": {"metrics_read": read, "metrics_scored": len(scored), "metrics_met": met, "skipped": skipped},
        "bands": "heuristic: exceeded >10% past target, at_risk up to 20% short, missed beyond 20% short",
        "phases": phases, "findings": findings,
        "next_actions": [f"{r['phase']}.{r['metric']}: {r['fix']}" for r in findings[:3]],
    }


def format_report(a):
    r = a["read"]
    lines = [f"{a['verdict']}: {r['metrics_met']}/{r['metrics_scored']} scored metrics met target "
             f"({r['metrics_read']} read, {len(r['skipped'])} skipped)", f"Bands: {a['bands']}", ""]
    for phase, rows in a["phases"].items():
        if not rows:
            continue
        lines += [phase, f"  {'metric':<30}{'target':>10}{'actual':>10}{'var%':>8}  status"]
        for m in rows:
            lines.append(f"  {m['metric']:<30}{fmt(m['target']):>10}{fmt(m['actual']):>10}{m['variance_pct']:>+8.0f}  {m['status']}")
        lines.append("")
    if r["skipped"]:
        lines.append("Skipped (not scored)")
        lines += [f"  {s['phase']}.{s['metric']}: {s['reason']}" for s in r["skipped"]]
        lines.append("")
    if a["findings"]:
        lines.append("Findings")
        for f in a["findings"]:
            lines.append(f"  {f['phase']}.{f['metric']}: actual {fmt(f['actual'])} vs target {fmt(f['target'])} ({f['variance_pct']:+.0f}%, {f['status']})")
            lines.append(f"      Fix: {f['fix']}")
        lines += ["", "Next actions"] + [f"  {i}. {x}" for i, x in enumerate(a["next_actions"], 1)]
    return "\n".join(lines).rstrip()


def load(path):
    try:
        return json.load(sys.stdin if path == "-" else open(path, encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        raise Unusable(f"cannot read {path}: {e.__class__.__name__}")
    except json.JSONDecodeError as e:
        raise Unusable(f"{path} is not valid JSON ({e.msg} at line {e.lineno})")


def main():
    p = argparse.ArgumentParser(description="Compare actual launch metrics with your own targets")
    p.add_argument("input", nargs="?", help="JSON file with actuals (and targets), or - for stdin")
    p.add_argument("--targets", help="JSON file of phase -> metric -> target (or {target, direction, unit})")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_output", help="Alias for --format json")
    args = p.parse_args()
    try:
        if not args.input:
            raise Unusable("give a metrics JSON file (or - for stdin)")
        result = analyze(load(args.input), load(args.targets) if args.targets else None)
    except Unusable as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if (args.format == "json" or args.json_output) else format_report(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
