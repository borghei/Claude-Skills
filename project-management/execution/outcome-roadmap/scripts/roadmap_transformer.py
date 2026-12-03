#!/usr/bin/env python3
"""Roadmap Transformer - bucket initiatives into Now/Next/Later and check that
each one is stated as an outcome, not an output.

Writing the outcome is the model's or PM's job; this tool does the parts a
script does reliably: horizon placement from the quarter, the Now-column cap,
and per-item checks that Now/Next items carry an outcome statement, a metric
with baseline and target, and (for Now) a counter-metric. Items with no outcome
get the "so what?" prompts for their type.

Usage:
    python roadmap_transformer.py ../assets/sample_roadmap_clean.json
    python roadmap_transformer.py --demo --format markdown
    python roadmap_transformer.py --input roadmap.json --as-of "Q4 2026" --format json

Input: {"initiatives": [{"title", "description", "quarter": "Q3 2026",
         "type": "feature|improvement|infrastructure", "outcome": "Enable ... so that ...",
         "metric": {"name", "baseline", "target"}, "counter_metric": "..."}]}
"As of" defaults to the earliest quarter in the data, so a sample reads the
same on any day; pass --as-of with the current quarter for a live roadmap.

Exit codes: 0 no errors, 1 at least one error finding, 2 bad input.
Standard library only.
"""

import argparse
import json
import re
import sys

NOW_CAP = 3  # more Now items than this means the commitment level is not real
OUTPUT_VERBS = ("build", "launch", "ship", "add", "migrate", "implement", "release",
                "create", "develop", "redesign", "integrate", "deliver")

SO_WHAT = {
    "feature": ["What customer problem does this solve?",
                "How does the customer's workflow change after it ships?",
                "Which number moves: adoption, time on task, or satisfaction?"],
    "improvement": ["Which friction point does it remove, and what does it cost users today?",
                    "Which number moves: speed, retention, or related support tickets?"],
    "infrastructure": ["What becomes possible for customers that is not possible today?",
                       "Which number moves: reliability, headroom, or shipping speed?"],
}

DEMO_DATA = {
    "initiatives": [
        {"title": "Build advanced search", "quarter": "Q2 2026", "type": "feature",
         "description": "Full-text search with filters, autocomplete and relevance ranking."},
        {"title": "Improve onboarding flow", "quarter": "Q2 2026", "type": "improvement",
         "description": "Redesign the first-run experience with fewer steps.",
         "outcome": "Redesign onboarding with a checklist",
         "metric": {"name": "Day-7 activation", "baseline": None, "target": "45%"}},
        {"title": "Migrate to new database", "quarter": "Q2 2026", "type": "infrastructure",
         "description": "PostgreSQL upgrade with pooling and read replicas."},
        {"title": "Launch mobile app", "quarter": "Q2 2026", "type": "feature",
         "description": "iOS and Android apps with core web functionality."},
        {"title": "Add team collaboration", "quarter": "Q4 2026", "type": "feature",
         "description": "Shared workspaces, comments and real-time editing."},
    ]
}


def parse_quarter(text):
    """'Q3 2026' -> (2026, 3), or None."""
    m = re.fullmatch(r"\s*Q([1-4])\s+(\d{4})\s*", str(text or ""), re.IGNORECASE)
    return (int(m.group(2)), int(m.group(1))) if m else None


def horizon(q, as_of):
    distance = (q[0] - as_of[0]) * 4 + (q[1] - as_of[1])
    return "Now" if distance <= 0 else "Next" if distance == 1 else "Later"


VAGUE = ("more productive", "succeed", "be successful", "have a better experience", "better experience",
         "be more efficient", "work better", "be happier")


def check_item(item, h):
    """Return a list of (severity, message) for one initiative. Each message quotes the
    offending value and ends with a fix."""
    out = []
    title = str(item.get("title") or "Untitled")
    outcome = str(item.get("outcome") or "").strip()
    raw_metric = item.get("metric")
    metric = raw_metric if isinstance(raw_metric, dict) else {}
    if raw_metric not in (None, "") and not isinstance(raw_metric, dict):
        out.append(("error", f"metric {raw_metric!r} is not an object; fix: "
                            '"metric": {"name": "...", "baseline": "...", "target": "..."}'))
    if h == "Later":
        if not outcome:
            out.append(("info", "no outcome yet; fine for Later, required before it moves to Next"))
        return out
    if not outcome:
        out.append(("error", f"no outcome statement for '{title}'; fix: write "
                             "'Enable [segment] to [outcome] so that [impact]' (prompts below)"))
    else:
        first = outcome.split()[0].lower().strip(",.:")
        if first in OUTPUT_VERBS:
            out.append(("error", f"outcome {outcome!r} starts with '{first}', which reads like an output; "
                                 "fix: start with 'Enable [segment] to ...' and say what changes for them"))
        elif not outcome.lower().startswith("enable"):
            out.append(("warn", f"outcome {outcome!r} does not follow 'Enable [segment] to [outcome] so that [impact]'"))
        if "so that" not in outcome.lower():
            out.append(("warn", f"outcome {outcome!r} has no 'so that ...' business impact; "
                                "fix: append 'so that [the number that moves]'"))
        hit = next((v for v in VAGUE if v in outcome.lower()), None)
        if hit:
            out.append(("warn", f"outcome says '{hit}', which fits any item; "
                                "fix: name the segment, the job and a number"))
    if not metric.get("name"):
        if isinstance(raw_metric, dict):
            out.append(("error", f"metric for '{title}' is empty; fix: give it a name, baseline and target"))
        elif raw_metric in (None, ""):
            out.append(("error", f"no success metric for '{title}'; fix: add "
                                 '"metric": {"name": ..., "baseline": ..., "target": ...}'))
    else:
        for key in ("baseline", "target"):
            if metric.get(key) in (None, ""):
                out.append(("error", f"metric '{metric['name']}' has no {key}; "
                                     f"fix: measure it today or set \"{key}\" to a number with a unit"))
    if h == "Now" and not item.get("counter_metric"):
        out.append(("warn", f"no counter-metric for '{title}'; fix: add one that would catch the outcome "
                            "being gamed (e.g. a quality or support-ticket measure)"))
    return out


def analyze(data, as_of_text):
    items = data["initiatives"]
    notes = []
    quarters = [parse_quarter(i.get("quarter")) for i in items]
    if as_of_text:
        as_of = parse_quarter(as_of_text)
        if not as_of:
            raise ValueError(f"--as-of must look like 'Q3 2026', got {as_of_text!r}")
    else:
        valid = [q for q in quarters if q]
        if not valid:
            raise ValueError("no initiative has a quarter like 'Q3 2026'; pass --as-of")
        as_of = min(valid)
    results = []
    for item, q in zip(items, quarters):
        h = horizon(q, as_of) if q else "Later"
        issues = check_item(item, h)
        if not q:
            issues.insert(0, ("error", f"quarter {item.get('quarter')!r} is not 'Q[1-4] YYYY'; fix: write it like 'Q3 2026'"))
        elif q < as_of:
            issues.insert(0, ("warn", f"{item.get('quarter')} is before {'Q%d %d' % (as_of[1], as_of[0])}: "
                                      "fix: mark it shipped, or move it to the current quarter"))
        entry = {"title": str(item.get("title") or "Untitled"), "quarter": item.get("quarter", ""),
                 "type": item.get("type", "feature"), "horizon": h,
                 "outcome": str(item["outcome"]) if item.get("outcome") else None,
                 "issues": [{"severity": s, "message": m} for s, m in issues]}
        if not item.get("outcome"):
            entry["so_what_prompts"] = SO_WHAT.get(entry["type"], SO_WHAT["feature"])
        results.append(entry)
    roadmap_issues = []
    now = [r["title"] for r in results if r["horizon"] == "Now"]
    if len(now) > NOW_CAP:
        roadmap_issues.append({"severity": "error", "message":
                               f"{len(now)} Now items {now} (cap {NOW_CAP}); fix: move the {len(now) - NOW_CAP} lowest-priority to Next"})
    seen = {}
    for r in results:
        if r["outcome"]:
            seen.setdefault(r["outcome"].strip().lower(), []).append(r["title"])
    for text, titles in seen.items():
        if len(titles) > 1:
            roadmap_issues.append({"severity": "error", "message":
                                   f"items {titles} share the outcome {text!r}; fix: give each its own segment and number"})
    errors = sum(1 for r in results for i in r["issues"] if i["severity"] == "error")
    errors += sum(1 for i in roadmap_issues if i["severity"] == "error")
    counts = {h: sum(1 for r in results if r["horizon"] == h) for h in ("Now", "Next", "Later")}
    parsed = len(items)
    warns = sum(1 for r in results for i in r["issues"] if i["severity"] == "warn")
    next_actions = []
    if len(now) > NOW_CAP:
        next_actions.append(f"Move {len(now) - NOW_CAP} Now item(s) to Next.")
    missing = [r["title"] for r in results if r["horizon"] != "Later"
               and any(i["severity"] == "error" for i in r["issues"])]
    if missing:
        next_actions.append("Write outcome and metric (baseline, target) for: " + ", ".join(missing[:5]) + ".")
    if warns:
        next_actions.append(f"Resolve {warns} warning(s), starting with Now items.")
    verdict = "PASS" if not errors else f"FIX {errors} issue{'s' if errors != 1 else ''}"
    return {"verdict": verdict, "initiatives_read": parsed, "as_of": f"Q{as_of[1]} {as_of[0]}",
            "horizon_counts": counts, "errors": errors, "warnings": warns,
            "next_actions": next_actions[:3],
            "roadmap_issues": roadmap_issues, "initiatives": results}


def format_text(report):
    lines = [f"Outcome roadmap check (as of {report['as_of']})",
             "  " + " | ".join(f"{k}: {v}" for k, v in report["horizon_counts"].items()),
             f"  Read {report['initiatives_read']} initiatives. Errors: {report['errors']}, warnings: {report['warnings']}",
             ""]
    if report.get("demo"):
        lines.insert(0, "DEMO DATA (built-in sample, not your roadmap)")
    for i in report["roadmap_issues"]:
        lines.append(f"  [{i['severity'].upper()}] roadmap: {i['message']}")
    for h in ("Now", "Next", "Later"):
        items = [r for r in report["initiatives"] if r["horizon"] == h]
        if not items:
            continue
        lines.append(f"\n{h}")
        for r in items:
            lines.append(f"  - {r['title']} ({r['quarter']})")
            if r["outcome"]:
                lines.append(f"      outcome: {r['outcome']}")
            for i in r["issues"]:
                lines.append(f"      [{i['severity'].upper()}] {i['message']}")
            for p in r.get("so_what_prompts", []) if h != "Later" else []:
                lines.append(f"      ? {p}")
    if report["next_actions"]:
        lines += ["", "Next actions:"] + [f"  {n}. {a}" for n, a in enumerate(report["next_actions"], 1)]
    lines += ["", report["verdict"]]
    return "\n".join(lines)


def format_markdown(report):
    lines = ["# Outcome Roadmap", "", f"**As of:** {report['as_of']}  |  **Errors:** {report['errors']}", ""]
    for i in report["roadmap_issues"]:
        lines.append(f"> **{i['severity']}:** {i['message']}")
    commitment = {"Now": "High: team assigned, scope defined", "Next": "Medium: direction set",
                  "Later": "Low: strategic intent only"}
    for h in ("Now", "Next", "Later"):
        items = [r for r in report["initiatives"] if r["horizon"] == h]
        if not items:
            continue
        lines += ["", f"## {h}", "", f"_Commitment: {commitment[h]}_", ""]
        for r in items:
            lines.append(f"### {r['title']} ({r['quarter']})")
            lines.append(f"**Outcome:** {r['outcome'] or '_to write_'}")
            for i in r["issues"]:
                lines.append(f"- {i['severity']}: {i['message']}")
            for p in r.get("so_what_prompts", []) if h != "Later" else []:
                lines.append(f"- [ ] {p}")
            lines.append("")
    if report["next_actions"]:
        lines += ["## Next actions", ""] + [f"{n}. {a}" for n, a in enumerate(report["next_actions"], 1)] + [""]
    lines.append(f"**{report['verdict']}**")
    return "\n".join(lines)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise SystemExit(_fail(f"cannot read {path}: {e.strerror or e}"))
    except ValueError as e:
        raise SystemExit(_fail(f"invalid JSON in {path}: {e}"))
    items = data.get("initiatives") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        raise SystemExit(_fail("input must be a JSON object with a non-empty 'initiatives' list of objects"))
    return data


def _fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    return 2


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Place roadmap initiatives in Now/Next/Later and check each is outcome-ready. "
                    "Exit 0 no errors, 1 errors found, 2 bad input.")
    src = parser.add_mutually_exclusive_group()
    src.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON file with an 'initiatives' list")
    src.add_argument("--input", help="JSON file with an 'initiatives' list (same as positional INPUT)")
    src.add_argument("--demo", action="store_true", help="Run on built-in output-style roadmap (exits 1)")
    parser.add_argument("--as-of", help="Current quarter, e.g. 'Q4 2026' (default: earliest quarter in the data)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    parser.add_argument("--output", help="Write to this file instead of stdout")
    args = parser.parse_args(argv)

    path = args.input or args.input_pos
    if not args.demo and not path:
        return _fail("give a roadmap JSON file (positional or --input), or --demo")
    if args.json:
        args.format = "json"
    data = DEMO_DATA if args.demo else load(path)
    try:
        report = analyze(data, args.as_of)
    except ValueError as e:
        return _fail(str(e))
    report["demo"] = bool(args.demo)
    render = {"json": lambda r: json.dumps(r, indent=2), "markdown": format_markdown, "text": format_text}
    if args.demo and args.format == "json":
        report["label"] = "DEMO DATA"
    out = render[args.format](report)
    if args.demo and args.format == "markdown":
        out = "> DEMO DATA (built-in sample, not your roadmap)\n\n" + out
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(out + "\n")
        except OSError as e:
            return _fail(f"cannot write {args.output}: {e.strerror or e}")
    else:
        print(out)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
